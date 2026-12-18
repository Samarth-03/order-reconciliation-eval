"""Read and verify the on-disk model run protocol."""

from collections import Counter
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import tempfile

from patch_benchmark.bundles import bundle, task_digest
from patch_benchmark.fixtures import SUITES, TASKS
from patch_benchmark.score_records import validate_report, validate_score
from patch_benchmark.study import ARM_ORDER, CONTROLLED_PROTOCOL, FEEDBACK, INITIAL, attempt_order, controlled_orders
from patch_benchmark.submission import diff_from_source, extract_patch, initial_prompt, prompt_for_arm


@contextmanager
def run_lock(root, exclusive):
    lock_path = root / ".lock"
    if not exclusive and not lock_path.is_file():
        yield
        return
    with lock_path.open("a+b" if exclusive else "rb") as lock:
        try:
            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(lock, mode | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"Run directory is in use: {root}") from error
        yield


def write_text(path, text):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path, data):
    write_text(path, json.dumps(data, indent=2) + "\n")


def text_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_manifest(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    schema = manifest.get("schema_version") if isinstance(manifest, dict) else None
    if type(schema) is not int or schema not in {1, 2}:
        raise ValueError("unsupported run schema")
    attempts = manifest.get("attempts_per_task")
    tasks = manifest.get("tasks")
    if type(attempts) is not int or attempts not in {1, 2, 3} or not isinstance(tasks, dict) or not tasks:
        raise ValueError("run manifest must have tasks and one, two, or three attempts per task")
    suite = manifest_suite(manifest)
    if type(suite) is not str or suite not in SUITES or tasks.keys() - set(SUITES[suite]):
        raise ValueError("run manifest contains tasks outside its suite")
    protocol = manifest.get("experiment_protocol")
    if (attempts == 3 and (protocol != CONTROLLED_PROTOCOL or manifest.get("suite") not in SUITES
                           or manifest["schema_version"] < 2)) or (
        attempts != 3 and protocol is not None
    ):
        raise ValueError("invalid controlled experiment settings in run manifest")
    orders = controlled_orders(manifest["suite"]) if attempts == 3 else {}
    for task_id, metadata in tasks.items():
        if not isinstance(metadata, dict) or metadata.get("digest") != task_digest(task_id):
            raise ValueError(f"task bundle or evaluation cases changed for {task_id}")
        if metadata.get("cohort", TASKS[task_id].cohort) != TASKS[task_id].cohort:
            raise ValueError(f"invalid task cohort for {task_id}")
        if (attempts == 3 and task_id not in orders) or metadata.get("attempt_order") != orders.get(task_id):
            raise ValueError(f"invalid attempt order for {task_id}")
    return manifest


def manifest_suite(manifest):
    suite = manifest.get("suite", "core")
    if suite == "full" and set(manifest["tasks"]) <= set(SUITES["v2"]):
        if "suite_task_count" not in manifest and set(manifest["tasks"]) <= set(SUITES["v1"]):
            return "v1"
        return "v2"
    return suite


def verify_bundle(path, task_id, required):
    for name, content in bundle(task_id).items():
        file = path / name
        if not file.exists() and not required:
            continue
        if not file.is_file() or file.read_text(encoding="utf-8") != content:
            raise ValueError(f"stored bundle changed for {task_id}: {name}")


def read_attempt(root, task_id, attempt, schema):
    prefix = root / task_id / f"attempt-{attempt}"
    metadata_path = prefix / "request.json"
    if not metadata_path.is_file():
        return {"status": "missing_attempt"}, "", ""
    request = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(request, dict) or type(request.get("status")) is not str or not request["status"]:
        raise ValueError(f"invalid request status for {task_id}, attempt {attempt}")
    if request["status"] in {"in_progress", "interrupted_attempt"}:
        prompt = (prefix / "prompt.txt").read_bytes().decode("utf-8")
        if request.get("prompt_sha256") != text_digest(prompt):
            raise ValueError(f"stored prompt changed for {task_id}, attempt {attempt}")
        return {**request, "status": "interrupted_attempt"}, "", ""

    patch = (prefix / "patch.diff").read_bytes().decode("utf-8")
    if (schema >= 2 or "patch_sha256" in request) and request.get("patch_sha256") != text_digest(patch):
        raise ValueError(f"stored patch changed for {task_id}, attempt {attempt}")
    reply = ""
    if schema >= 2:
        prompt = (prefix / "prompt.txt").read_bytes().decode("utf-8")
        reply = (prefix / "response.txt").read_bytes().decode("utf-8")
        if request.get("prompt_sha256") != text_digest(prompt):
            raise ValueError(f"stored prompt changed for {task_id}, attempt {attempt}")
        if request.get("response_sha256") != text_digest(reply):
            raise ValueError(f"stored response changed for {task_id}, attempt {attempt}")
    return request, patch, reply


def read_public_feedback(prefix, task_id, request, *, required=False):
    path = prefix / "public-feedback.json"
    checksum = request.get("public_feedback_sha256")
    if not path.is_file():
        if required or checksum is not None:
            raise ValueError(f"missing public feedback for {task_id}")
        return None
    content = path.read_bytes().decode("utf-8")
    if checksum is not None and checksum != text_digest(content):
        raise ValueError(f"stored public feedback changed for {task_id}")
    feedback = json.loads(content)
    validate_score(task_id, "public", feedback)
    status = request["status"]
    allowed = {"ok", "invalid_patch"} if status == "ok" else {status}
    if feedback["patch_status"] not in allowed:
        raise ValueError(f"public feedback disagrees with the first request for {task_id}")
    return feedback


def verify_attempts(root, manifest):
    schema = manifest["schema_version"]
    controlled = manifest["attempts_per_task"] == 3
    submission_format = manifest.get("submission_format", "diff")
    counts = Counter()
    for task_id in manifest["tasks"]:
        task_dir = root / task_id
        files = bundle(task_id)
        first_prompt = initial_prompt(files, submission_format)
        first_reply, feedback = "", None
        order = attempt_order(manifest, task_id)
        for attempt, arm in enumerate(order, 1):
            request, patch, reply = read_attempt(root, task_id, attempt, schema)
            status = request["status"]
            counts[status] += 1
            if arm == INITIAL and status == "missing_attempt" and any(
                (task_dir / f"attempt-{index}" / "request.json").is_file() for index in range(2, len(order) + 1)
            ):
                raise ValueError(f"stored revision has no initial attempt record for {task_id}")
            prompt = prompt_for_arm(first_prompt, first_reply, feedback, submission_format, arm, controlled=controlled)
            if schema >= 2 and status != "missing_attempt" and request.get("prompt_sha256") != text_digest(prompt):
                part = "initial prompt" if arm == INITIAL else "public feedback or revision prompt"
                raise ValueError(f"stored {part} differs from the collection protocol for {task_id}")
            if status not in {"missing_attempt", "interrupted_attempt"}:
                verify_bundle(task_dir / "bundle", task_id, required=True)
                if schema >= 2:
                    expected_patch = (
                        diff_from_source(reply, files["starter.py"]) if submission_format == "source" else extract_patch(reply)
                    )
                    if patch != expected_patch:
                        raise ValueError(f"stored patch does not match the model response for {task_id}, attempt {attempt}")
            if arm == INITIAL and FEEDBACK in order:
                first_reply = reply
                feedback_index = order.index(FEEDBACK) + 1
                revision_saved = (task_dir / f"attempt-{feedback_index}" / "request.json").is_file()
                feedback = read_public_feedback(task_dir / "attempt-1", task_id, request,
                                                required=schema >= 2 and revision_saved)
    return counts


def verify_saved_report(root, manifest, report):
    validate_report(report)
    suite = manifest_suite(manifest)
    attempts = manifest["attempts_per_task"]
    patch_policy = manifest.get("patch_policy", "strict")
    expected = {
        key: manifest.get(key) for key in (
            "model", "model_cli", "model_command", "model_timeout_seconds", "shard", "experiment_protocol",
            "submission_format", "public_feedback_image_id", "public_feedback_timeout_seconds",
            "public_feedback_scorer_sha256",
        )
    }
    expected.update(
        suite=suite, suite_task_count=len(SUITES[suite]), patch_policy=patch_policy,
        public_feedback_patch_policy=patch_policy if attempts > 1 else None,
        model_provider=manifest.get("model_provider", "codex-cli"),
        model_settings=manifest.get("model_settings", {}),
        task_digests={task_id: item["digest"] for task_id, item in manifest["tasks"].items()},
    )
    for field, value in expected.items():
        if report.get(field) != value:
            raise ValueError(f"saved report {field} differs from the run manifest in {root}")
    if report["arms"].keys() != set(ARM_ORDER[:attempts]):
        raise ValueError(f"saved report has the wrong attempt arms in {root}")
    for task_id in expected["task_digests"]:
        for index, arm in enumerate(attempt_order(manifest, task_id), 1):
            request, _, _ = read_attempt(root, task_id, index, manifest["schema_version"])
            if report["arms"][arm]["tasks"][task_id]["model_request"] != request:
                raise ValueError(f"scored request differs from the saved request for {task_id} in {arm}")


def verify_run(root):
    with run_lock(root, exclusive=False):
        manifest = load_manifest(root)
        counts = verify_attempts(root, manifest)
        report_path = root / "report.json"
        if report_path.is_file():
            verify_saved_report(root, manifest, json.loads(report_path.read_bytes()))
        return {
            "model": manifest["model"],
            "suite": manifest_suite(manifest),
            **({"shard": manifest["shard"]} if manifest.get("shard") else {}),
            "planned_attempts": sum(counts.values()),
            "attempt_status_counts": dict(sorted(counts.items())),
        }
