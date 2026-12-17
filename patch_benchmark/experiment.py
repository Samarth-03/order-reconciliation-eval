"""Collect model patches once and rescore the saved artifacts offline."""

from datetime import datetime, timezone
from difflib import unified_diff
import hashlib
from io import StringIO
import json
import re
import shutil
import subprocess
import tempfile

from patch_benchmark.artifacts import (
    load_manifest, manifest_suite, read_attempt, run_lock, text_digest, verify_bundle, write_json, write_text,
)
from patch_benchmark.bundles import PACKAGE, bundle, task_digest
from patch_benchmark.execution import MAX_PATCH_BYTES, PATCH_POLICIES, InvalidPatch, apply_patch
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.grading import grade_case, summarize


MODEL_TIMEOUT = 180
SUBMISSION_FORMATS = ("diff", "source")
PATCH_FENCE = re.compile(r"```(?:diff|patch)?\s*\n(.*?)\n```", re.DOTALL)
SOURCE_FENCE = re.compile(r"```(?:python|py)?[^\S\n]*\n(.*?)\n```", re.DOTALL)


def score_patch(task_id, patch, split, sandbox, model_status="ok", *, patch_policy="strict"):
    source, patch_error = None, None
    patch_status = model_status
    if model_status == "ok":
        try:
            source = apply_patch(patch, bundle(task_id)["starter.py"], patch_policy=patch_policy)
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


def initial_prompt(files, submission_format="diff"):
    sections = "\n\n".join(f"<file name=\"{name}\">\n{content}</file>" for name, content in files.items())
    if submission_format == "source":
        return (
            "Repair this Python payment ledger. Use only the files in this message. "
            "Do not call tools or access other files. For this run, return only the complete "
            "replacement Python source for starter.py. The runner creates the diff from your "
            "source, which fulfills the submission instruction in TASK.md.\n\n" + sections
        )
    return (
        "Repair this Python payment ledger. Use only the files in this message. "
        "Do not call tools or access other files. Return only a unified diff against the "
        "original starter.py, with paths a/starter.py and b/starter.py.\n\n" + sections
    )


def revision_prompt(prompt, reply, feedback, submission_format="diff"):
    instructions = (
        "Return one complete final diff against the original starter.py. If the first diff "
        "is already correct, return it again."
    )
    if submission_format == "source":
        instructions = (
            "Return the complete replacement Python source for starter.py. Include every "
            "function and import needed by the file. If the first source is correct, return it again."
        )
    return (
        f"{prompt}\n\nYour first response follows. Public test feedback follows it. "
        f"{instructions}\n\n"
        f"<first_response>\n{reply}\n</first_response>\n\n"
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


def diff_from_source(reply, starter):
    source = reply.replace("\r\n", "\n").replace("\r", "\n")
    match = SOURCE_FENCE.fullmatch(source.strip())
    if match:
        source = match.group(1) + "\n"
    if not source.strip() or len(source.encode("utf-8")) > MAX_PATCH_BYTES:
        return ""
    if not source.endswith("\n"):
        source += "\n"
    return "".join(unified_diff(
        list(StringIO(starter)), list(StringIO(source)), fromfile="a/starter.py", tofile="b/starter.py",
    ))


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


def scorer_digest():
    scorer = hashlib.sha256()
    for name in ("execution.py", "grading.py", "worker.py"):
        scorer.update((PACKAGE / name).read_bytes())
    return scorer.hexdigest()


def collect(
    model, root, task_ids, attempts, sandbox, *, suite="core", resume=False, shard=None,
    patch_policy="strict", submission_format="diff",
):
    if patch_policy not in PATCH_POLICIES:
        raise ValueError(f"Unknown patch policy {patch_policy}")
    if submission_format not in SUBMISSION_FORMATS:
        raise ValueError(f"Unknown submission format {submission_format}")
    task_ids = tuple(dict.fromkeys(task_ids))
    if not task_ids or set(task_ids) - set(SUITES[suite]):
        raise ValueError("Select tasks in the chosen suite")
    if attempts not in {1, 2} or (attempts == 2 and sandbox is None):
        raise ValueError("A paired run needs two attempts and a sandbox for public feedback")
    if resume:
        if not root.is_dir():
            raise ValueError(f"No run directory to resume: {root}")
    else:
        root.mkdir(parents=True, exist_ok=False)

    configuration = {
        "schema_version": 2,
        "suite": suite,
        "suite_task_count": len(SUITES[suite]),
        "shard": shard,
        "model": model.model,
        "model_provider": model.provider,
        "model_settings": model.settings,
        "model_cli": model.version,
        "model_command": model.command,
        "model_timeout_seconds": MODEL_TIMEOUT,
        "attempts_per_task": attempts,
        "patch_policy": patch_policy,
        "submission_format": submission_format,
        "public_feedback_image_id": sandbox.image_id if sandbox else None,
        "public_feedback_timeout_seconds": sandbox.timeout if sandbox else None,
        "public_feedback_scorer_sha256": scorer_digest() if sandbox else None,
        "tasks": {task_id: {"cohort": TASKS[task_id].cohort, "digest": task_digest(task_id)}
                  for task_id in task_ids},
    }
    with run_lock(root, exclusive=True):
        if resume:
            manifest = load_manifest(root)
            previous_suite = manifest_suite(manifest)
            previous = {
                "suite_task_count": len(SUITES[previous_suite]),
                "patch_policy": "strict",
                "submission_format": "diff",
                **manifest,
                "suite": previous_suite,
            }
            differences = [key for key, value in configuration.items() if previous.get(key) != value]
            if differences:
                raise ValueError("Cannot resume with changed settings: " + ", ".join(differences))
        else:
            manifest = {"started_at": datetime.now(timezone.utc).isoformat(), **configuration}
            write_json(root / "manifest.json", manifest)
        for task_id in manifest["tasks"]:
            collect_task(model, root, task_id, attempts, sandbox, patch_policy, submission_format)
    return manifest


def collect_task(model, root, task_id, attempts, sandbox, patch_policy, submission_format):
    directory = root / task_id
    bundle_dir = directory / "bundle"
    files = bundle(task_id)
    verify_bundle(bundle_dir, task_id, required=False)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        if not (bundle_dir / name).exists():
            write_text(bundle_dir / name, content)
    prompt = initial_prompt(files, submission_format)
    for attempt in range(1, attempts + 1):
        prefix = directory / f"attempt-{attempt}"
        metadata, patch, reply = read_attempt(root, task_id, attempt, schema=2)
        prompt_hash = text_digest(prompt)
        if metadata["status"] == "missing_attempt":
            prefix.mkdir(exist_ok=True)
            write_text(prefix / "prompt.txt", prompt)
            write_json(prefix / "request.json", {"status": "in_progress", "prompt_sha256": prompt_hash})
            metadata, reply = model.request(prompt)
            patch = diff_from_source(reply, files["starter.py"]) if submission_format == "source" else extract_patch(reply)
            write_text(prefix / "response.txt", reply)
            write_text(prefix / "patch.diff", patch)
            write_json(prefix / "request.json", {
                **metadata, "prompt_sha256": prompt_hash, "response_sha256": text_digest(reply),
                "patch_sha256": text_digest(patch),
            })
            if metadata["status"] == "model_http_error" and metadata.get("http_status") in {401, 403, 404}:
                raise RuntimeError(f"Model endpoint returned HTTP {metadata['http_status']}. See {prefix / 'request.json'}.")
        elif metadata.get("prompt_sha256") != prompt_hash:
            raise ValueError(f"stored prompt does not match the collection protocol for {task_id}, attempt {attempt}")
        elif metadata["status"] == "interrupted_attempt":
            # A request might have reached the model before collection stopped.
            write_json(prefix / "request.json", metadata)

        if attempt < attempts:
            feedback_path = prefix / "public-feedback.json"
            if feedback_path.is_file():
                feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
            else:
                feedback = score_patch(
                    task_id, patch, "public", sandbox, metadata["status"], patch_policy=patch_policy,
                )
                write_json(feedback_path, feedback)
            prompt = revision_prompt(prompt, reply, feedback, submission_format)


def rescore(root, sandbox, *, patch_policy=None):
    with run_lock(root, exclusive=False):
        return score_run(root, load_manifest(root), sandbox, patch_policy=patch_policy)


def score_run(root, manifest, sandbox, *, patch_policy=None):
    suite = manifest_suite(manifest)
    collection_policy = manifest.get("patch_policy", "strict")
    grading_policy = patch_policy if patch_policy is not None else collection_policy
    if grading_policy not in PATCH_POLICIES:
        raise ValueError(f"Unknown patch policy {grading_policy}")
    report = {
        "model": manifest["model"],
        "suite": suite,
        "suite_task_count": len(SUITES[suite]),
        "shard": manifest.get("shard"),
        "task_digests": {task_id: item["digest"] for task_id, item in manifest["tasks"].items()},
        "patch_policy": grading_policy,
        **({"submission_format": manifest["submission_format"]} if "submission_format" in manifest else {}),
        "public_feedback_patch_policy": collection_policy if manifest["attempts_per_task"] > 1 else None,
        "model_provider": manifest.get("model_provider", "codex-cli"),
        "model_settings": manifest.get("model_settings", {}),
        "model_cli": manifest.get("model_cli"),
        "model_command": manifest.get("model_command"),
        "model_timeout_seconds": manifest["model_timeout_seconds"],
        "public_feedback_image_id": manifest["public_feedback_image_id"],
        "public_feedback_timeout_seconds": manifest["public_feedback_timeout_seconds"],
        "public_feedback_scorer_sha256": manifest.get("public_feedback_scorer_sha256"),
        "scorer_sha256": scorer_digest(),
        "scoring_image_id": sandbox.image_id,
        "scoring_timeout_seconds": sandbox.timeout,
        "arms": {},
    }
    for attempt in range(1, manifest["attempts_per_task"] + 1):
        tasks = {}
        for task_id in manifest["tasks"]:
            request, patch, _ = read_attempt(root, task_id, attempt, manifest["schema_version"])
            if request["status"] not in {"missing_attempt", "interrupted_attempt"}:
                verify_bundle(root / task_id / "bundle", task_id, required=True)
            tasks[task_id] = {
                "cohort": TASKS[task_id].cohort,
                "family": TASKS[task_id].family,
                "model_request": request,
                **score_patch(
                    task_id, patch, "evaluation", sandbox, request["status"], patch_policy=grading_policy,
                ),
            }
        arm = "one_shot" if attempt == 1 else "after_public_feedback"
        report["arms"][arm] = group_scores(tasks)
    return report


def group_scores(tasks):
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
    return {"cohorts": cohorts, "tasks": tasks}
