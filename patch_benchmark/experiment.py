"""Collect model patches once and rescore the saved artifacts offline."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from patch_benchmark.bundles import PACKAGE, bundle, task_digest, write_bundle
from patch_benchmark.execution import InvalidPatch, apply_patch
from patch_benchmark.fixtures import TASKS, cases
from patch_benchmark.grading import grade_case, summarize


MODEL_TIMEOUT = 180
PATCH_FENCE = re.compile(r"```(?:diff|patch)?\s*\n(.*?)\n```", re.DOTALL)


def write_json(path, data):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def score_patch(task_id, patch, split, sandbox, model_status="ok"):
    source, patch_error = None, None
    patch_status = model_status
    if model_status == "ok":
        try:
            source = apply_patch(patch, bundle(task_id)["starter.py"])
        except InvalidPatch as error:
            patch_status = "invalid_patch"
            patch_error = str(error)

    def run(inputs):
        if patch_status != "ok":
            return {"status": patch_status}
        return sandbox.run(source, inputs)

    results = [grade_case(run, case) for case in cases(split, task_id)]
    return {
        "patch_status": patch_status, "patch_error": patch_error,
        "summary": summarize(results), "results": results,
    }


def initial_prompt(files):
    sections = "\n\n".join(f"<file name=\"{name}\">\n{content}</file>" for name, content in files.items())
    return (
        "Repair this Python payment ledger. Use only the files in this message. "
        "Do not call tools or access other files. Return only a unified diff against the "
        "original starter.py, with paths a/starter.py and b/starter.py.\n\n" + sections
    )


def revision_prompt(prompt, patch, feedback):
    return (
        f"{prompt}\n\nYour first response follows. Public test feedback follows it. "
        "Return one complete final diff against the original starter.py. If the first diff "
        "is already correct, return it again.\n\n"
        f"<first_response>\n{patch}\n</first_response>\n\n"
        f"<public_feedback>\n{json.dumps(feedback, indent=2)}\n</public_feedback>"
    )


def extract_patch(reply):
    if not reply.strip():
        return ""
    text = reply.strip("\r\n")
    match = PATCH_FENCE.fullmatch(text.strip())
    if match:
        text = match.group(1)
    return text + "\n"


class CodexModel:
    provider = "codex-cli"
    settings = {}

    def __init__(self, model):
        if shutil.which("codex") is None:
            raise RuntimeError("Codex CLI is required for collect")
        self.model = model
        self.command = [
            "codex", "-a", "never", "exec", "--json", "--ephemeral",
            "--ignore-user-config", "--skip-git-repo-check",
            "--sandbox", "read-only", "--model", model, "-",
        ]
        result = subprocess.run(["codex", "--version"], capture_output=True, text=True, timeout=10, check=True)
        self.version = result.stdout.strip()

    def request(self, prompt):
        with tempfile.TemporaryDirectory(prefix="ledger-model-") as directory:
            try:
                result = subprocess.run(
                    self.command, cwd=directory, input=prompt, capture_output=True,
                    encoding="utf-8", errors="replace", timeout=MODEL_TIMEOUT,
                )
            except subprocess.TimeoutExpired:
                return {"status": "model_timeout"}, ""
        messages, usage, seen_items = [], None, set()
        try:
            for line in result.stdout.splitlines():
                event = json.loads(line)
                if event["type"] in {"item.started", "item.updated", "item.completed"}:
                    item = event["item"]
                    seen_items.add(item["type"])
                    if event["type"] == "item.completed" and item["type"] == "agent_message":
                        messages.append(item["text"])
                if event["type"] == "turn.completed":
                    usage = event.get("usage")
        except (TypeError, KeyError, ValueError):
            return {"status": "model_protocol_error"}, ""
        reply = messages[-1] if messages else ""
        metadata = {"usage": usage, "item_types": sorted(seen_items)}
        if result.returncode != 0:
            return {"status": "model_error", "exit_code": result.returncode, **metadata}, reply
        if not seen_items <= {"agent_message", "reasoning"}:
            return {"status": "model_used_tools", **metadata}, reply
        if not reply:
            return {"status": "model_empty", **metadata}, ""
        return {"status": "ok", **metadata}, reply


def collect(model, root, task_ids, attempts, sandbox):
    root.mkdir(parents=True, exist_ok=False)
    manifest = {
        "schema_version": 1,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "model": model.model,
        "model_provider": model.provider,
        "model_settings": model.settings,
        "model_cli": model.version,
        "model_command": model.command,
        "model_timeout_seconds": MODEL_TIMEOUT,
        "attempts_per_task": attempts,
        "public_feedback_image_id": sandbox.image_id if sandbox else None,
        "public_feedback_timeout_seconds": sandbox.timeout if sandbox else None,
        "tasks": {task_id: {"cohort": TASKS[task_id].cohort, "digest": task_digest(task_id)}
                  for task_id in task_ids},
    }
    write_json(root / "manifest.json", manifest)
    for task_id in task_ids:
        directory = root / task_id
        write_bundle(task_id, directory / "bundle")
        prompt = initial_prompt(bundle(task_id))
        for attempt in range(1, attempts + 1):
            prefix = directory / f"attempt-{attempt}"
            prefix.mkdir()
            (prefix / "prompt.txt").write_text(prompt, encoding="utf-8")
            metadata, reply = model.request(prompt)
            patch = extract_patch(reply)
            (prefix / "response.txt").write_text(reply, encoding="utf-8")
            (prefix / "patch.diff").write_text(patch, encoding="utf-8")
            write_json(prefix / "request.json", {
                **metadata, "patch_sha256": hashlib.sha256(patch.encode("utf-8")).hexdigest(),
            })
            if metadata["status"] == "model_http_error" and metadata.get("http_status") in {401, 403, 404}:
                raise RuntimeError(f"Model endpoint returned HTTP {metadata['http_status']}. See {prefix / 'request.json'}.")
            if attempt < attempts:
                feedback = score_patch(task_id, patch, "public", sandbox, metadata["status"])
                write_json(prefix / "public-feedback.json", feedback)
                prompt = revision_prompt(prompt, reply, feedback)
    return manifest


def rescore(root, sandbox):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported run schema")
    for task_id, metadata in manifest["tasks"].items():
        if task_id not in TASKS or metadata["digest"] != task_digest(task_id):
            raise ValueError(f"task bundle or evaluation cases changed for {task_id}")
    scorer = hashlib.sha256()
    for name in ("execution.py", "grading.py", "worker.py"):
        scorer.update((PACKAGE / name).read_bytes())
    report = {
        "model": manifest["model"],
        "model_provider": manifest.get("model_provider", "codex-cli"),
        "model_settings": manifest.get("model_settings", {}),
        "model_timeout_seconds": manifest["model_timeout_seconds"],
        "public_feedback_image_id": manifest["public_feedback_image_id"],
        "public_feedback_timeout_seconds": manifest["public_feedback_timeout_seconds"],
        "scorer_sha256": scorer.hexdigest(),
        "scoring_image_id": sandbox.image_id,
        "scoring_timeout_seconds": sandbox.timeout,
        "arms": {},
    }
    for attempt in range(1, manifest["attempts_per_task"] + 1):
        tasks = {}
        for task_id in manifest["tasks"]:
            prefix = root / task_id / f"attempt-{attempt}"
            metadata_path = prefix / "request.json"
            if metadata_path.is_file():
                request = json.loads(metadata_path.read_text(encoding="utf-8"))
                patch = (prefix / "patch.diff").read_text(encoding="utf-8")
                digest = hashlib.sha256(patch.encode("utf-8")).hexdigest()
                if request.get("patch_sha256", digest) != digest:
                    raise ValueError(f"stored patch changed for {task_id}, attempt {attempt}")
            else:
                request, patch = {"status": "missing_attempt"}, ""
            tasks[task_id] = {
                "cohort": TASKS[task_id].cohort,
                "model_request": request,
                **score_patch(task_id, patch, "evaluation", sandbox, request["status"]),
            }
        cohorts = {}
        for cohort in ("familiar", "shifted"):
            group = [task for task in tasks.values() if task["cohort"] == cohort]
            counts = summarize([case for task in group for case in task["results"]])
            strict_tasks = sum(all(case["strict_pass"] for case in task["results"]) for task in group)
            aggregate_tasks = sum(all(case["aggregate_pass"] for case in task["results"]) for task in group)
            counts.update(
                tasks=len(group), tasks_strict_pass=strict_tasks, tasks_aggregate_pass=aggregate_tasks,
                tasks_false_accept=aggregate_tasks - strict_tasks,
            )
            cohorts[cohort] = counts
        arm = "one_shot" if attempt == 1 else "after_public_feedback"
        report["arms"][arm] = {"cohorts": cohorts, "tasks": tasks}
    return report
