"""Apply submitted diffs and evaluate candidate code in restricted containers."""

import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4

from patch_benchmark.bundles import PACKAGE


IMAGE = "python:3.12-slim"
BATCH_TIMEOUT = 5
MAX_PATCH_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
PATCH_POLICIES = ("strict", "recount")


class InvalidPatch(ValueError):
    pass


class SandboxError(RuntimeError):
    pass


def apply_patch(patch, starter, *, patch_policy="strict"):
    if patch_policy not in PATCH_POLICIES:
        raise ValueError(f"Unknown patch policy {patch_policy}")
    if not patch.strip() or len(patch.encode("utf-8")) > MAX_PATCH_BYTES:
        raise InvalidPatch("patch is empty or exceeds the 64 KiB limit")
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    with tempfile.TemporaryDirectory(prefix="ledger-patch-") as directory:
        root = Path(directory)
        env["GIT_CEILING_DIRECTORIES"] = str(root.parent)
        path = root / "starter.py"
        path.write_text(starter, encoding="utf-8")
        command = ["git", "apply"]
        if patch_policy == "recount":
            command.append("--recount")
        stats = subprocess.run(
            [*command, "--numstat", "-z", "-"], cwd=root, env=env,
            input=patch.encode("utf-8"), capture_output=True, timeout=5,
        )
        if stats.returncode:
            detail = stats.stderr.decode("utf-8", errors="replace").strip()
            raise InvalidPatch(f"Git could not parse the unified diff. {detail}")
        fields = stats.stdout.rstrip(b"\0").split(b"\t")
        if (
            stats.stdout.count(b"\0") != 1 or len(fields) != 3
            or not fields[0].isdigit() or not fields[1].isdigit() or fields[2] != b"starter.py"
        ):
            raise InvalidPatch("submit one text diff for starter.py")
        applied = subprocess.run(
            [*command, "-"], cwd=root, env=env, input=patch.encode("utf-8"),
            capture_output=True, timeout=5,
        )
        if applied.returncode:
            detail = applied.stderr.decode("utf-8", errors="replace").strip()
            raise InvalidPatch(f"Diff does not apply to the original starter.py. {detail}")
        if path.is_symlink() or not path.is_file():
            raise InvalidPatch("diff does not apply as an edit to starter.py")
        try:
            source = path.read_text(encoding="utf-8")
            compile(source, "starter.py", "exec")
        except (UnicodeError, SyntaxError) as error:
            raise InvalidPatch("patched starter.py does not compile") from error
        return source


def read_limited(command, data, timeout):
    """Read one bounded stdout stream and stop the client if time or bytes run out."""
    with tempfile.TemporaryFile() as input_file:
        input_file.write(data)
        input_file.seek(0)
        with subprocess.Popen(
            command, stdin=input_file, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        ) as process, selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            deadline = time.monotonic() + timeout
            output = bytearray()
            try:
                while selector.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(process.stdout.fileno(), 8192)
                    if not chunk:
                        code = process.wait(timeout=max(0, deadline - time.monotonic()))
                        return ("ok" if code == 0 else "execution_error"), bytes(output)
                    output.extend(chunk)
                    if len(output) > MAX_OUTPUT_BYTES:
                        return "output_limit", b""
                    if time.monotonic() >= deadline:
                        break
            except subprocess.TimeoutExpired:
                pass
            finally:
                if process.poll() is None:
                    process.kill()
            return "timeout", b""


class DockerSandbox:
    def __init__(self, image=IMAGE, timeout=BATCH_TIMEOUT):
        if timeout <= 0:
            raise ValueError("batch timeout must be positive")
        if shutil.which("docker") is None:
            raise SandboxError("Docker CLI and a running Docker engine are required for candidate execution")
        self.worker = (PACKAGE / "worker.py").read_text(encoding="utf-8")
        try:
            result = subprocess.run(
                ["docker", "image", "inspect", "--format", "{{.Id}}", image],
                capture_output=True, text=True, timeout=10,
            )
        except subprocess.TimeoutExpired as error:
            raise SandboxError("Docker image inspection timed out") from error
        if result.returncode != 0 or not result.stdout.strip():
            detail = result.stderr.strip() or "Docker returned no image ID."
            raise SandboxError(f"Docker could not inspect {image}. {detail}")
        self.image_id = result.stdout.strip()
        self.timeout = timeout

    def run(self, source, inputs):
        name = "ledger-benchmark-" + uuid4().hex
        command = [
            "docker", "create", "--pull=never", "--interactive", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=65534:65534",
            "--memory=128m", "--memory-swap=128m", "--pids-limit=16", "--cpus=1",
            "--log-driver=none", "--entrypoint=python", self.image_id,
            "-I", "-B", "-u", "-c", self.worker,
        ]
        data = json.dumps({"source": source, "inputs": inputs}).encode("utf-8")
        try:
            try:
                created = subprocess.run(command, capture_output=True, text=True, timeout=10)
            except subprocess.TimeoutExpired as error:
                raise SandboxError("Docker container creation timed out") from error
            if created.returncode:
                raise SandboxError(f"Docker container creation failed: {created.stderr.strip()}")
            status, output = read_limited(
                ["docker", "start", "--attach", "--interactive", name], data, self.timeout
            )
            if status != "ok":
                return {"status": status}
            try:
                result = json.loads(output)
                if (
                    type(result) is not dict or result.keys() != {"report", "mutated_inputs"}
                    or type(result["mutated_inputs"]) is not bool
                ):
                    return {"status": "invalid_output"}
            except (ValueError, RecursionError):
                return {"status": "invalid_output"}
            return {"status": "ok", **result}
        finally:
            try:
                cleanup = subprocess.run(
                    ["docker", "rm", "--force", name], capture_output=True, text=True, timeout=10
                )
            except subprocess.TimeoutExpired as error:
                raise SandboxError(f"Docker cleanup timed out for {name}") from error
            if cleanup.returncode and "No such container" not in cleanup.stderr:
                raise SandboxError(f"Docker cleanup failed for {name}: {cleanup.stderr.strip()}")
