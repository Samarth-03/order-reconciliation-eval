"""Collect model patches once and rescore the saved artifacts offline."""

from datetime import datetime, timezone
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

from patch_benchmark.artifacts import (
    load_manifest, manifest_suite, read_attempt, read_public_feedback, run_lock, text_digest,
    verify_attempts, verify_bundle, write_json, write_text,
)
from patch_benchmark.bundles import PACKAGE, bundle, task_digest
from patch_benchmark.execution import PATCH_POLICIES, InvalidPatch, apply_patch
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.grading import grade_case, summarize
from patch_benchmark.reporting import markdown
from patch_benchmark.score_records import group_scores
from patch_benchmark.study import ARM_ORDER, CONTROLLED_PROTOCOL, FEEDBACK, INITIAL, attempt_order, controlled_orders
from patch_benchmark.submission import (
    SUBMISSION_FORMATS, diff_from_source, extract_patch, initial_prompt, prompt_for_arm,
)


MODEL_TIMEOUT = 180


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


class CodexModel:
    provider = "codex-cli"
    settings = {}

    def __init__(self, model, *, require_chatgpt=False):
        if shutil.which("codex") is None:
            raise RuntimeError("Codex CLI is required for collect")
        self.model = model
        self.env = None
        if require_chatgpt:
            auth_overrides = {"OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"}
            self.env = {name: value for name, value in os.environ.items() if name not in auth_overrides}
            status = subprocess.run(
                ["codex", "login", "status"], env=self.env, capture_output=True, text=True, timeout=10,
            )
            lines = (status.stdout + "\n" + status.stderr).splitlines()
            if status.returncode or not any(line.strip().lower().startswith("logged in using chatgpt") for line in lines):
                raise RuntimeError("A ChatGPT sign-in is required for run-codex. Run codex login in your terminal.")
            self.settings = {"authentication": "chatgpt"}
        self.command = [
            "codex", "-a", "never", "exec", "--json", "--ephemeral",
            "--ignore-user-config", "--skip-git-repo-check",
            "--sandbox", "read-only", "--model", model, "-",
        ]
        result = subprocess.run(
            ["codex", "--version"], env=self.env, capture_output=True, text=True, timeout=10, check=True,
        )
        self.version = result.stdout.strip()

    def request(self, prompt):
        with tempfile.TemporaryDirectory(prefix="ledger-model-") as directory:
            try:
                result = subprocess.run(
                    self.command, cwd=directory, input=prompt, capture_output=True,
                    encoding="utf-8", errors="replace", timeout=MODEL_TIMEOUT, env=self.env,
                )
            except subprocess.TimeoutExpired:
                return {"status": "model_timeout"}, ""
        reply, usage, seen_items, completed = "", None, set(), False
        try:
            for line in result.stdout.splitlines():
                event = json.loads(line)
                if event["type"] in {"item.started", "item.updated", "item.completed"}:
                    item = event["item"]
                    seen_items.add(item["type"])
                    if event["type"] == "item.completed" and item["type"] == "agent_message":
                        reply = item["text"]
                        if not isinstance(reply, str):
                            raise ValueError("invalid message text")
                if event["type"] == "turn.completed":
                    completed = True
                    usage = event.get("usage")
            if any(not isinstance(kind, str) for kind in seen_items):
                raise ValueError("invalid event item type")
            if usage is not None and (not isinstance(usage, dict) or any(
                type(value) is not int or value < 0 for value in usage.values()
            )):
                raise ValueError("invalid token counts")
        except (TypeError, KeyError, ValueError, RecursionError):
            return {"status": "model_protocol_error"}, ""
        metadata = {"usage": usage, "item_types": sorted(seen_items)}
        if result.returncode != 0:
            return {"status": "model_error", "exit_code": result.returncode, **metadata}, reply
        if not seen_items <= {"agent_message", "reasoning"}:
            return {"status": "model_used_tools", **metadata}, reply
        if not completed:
            return {"status": "model_incomplete", **metadata}, reply
        if not reply.strip():
            return {"status": "model_empty", **metadata}, reply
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
    if attempts not in {1, 2, 3} or (attempts > 1 and sandbox is None):
        raise ValueError("Use one, two, or three attempts. Revisions require a sandbox for public feedback.")
    if resume:
        if not root.is_dir():
            raise ValueError(f"No run directory to resume: {root}")
    else:
        root.mkdir(parents=True, exist_ok=False)

    orders = controlled_orders(suite) if attempts == 3 else {}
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
        **({"experiment_protocol": CONTROLLED_PROTOCOL} if orders else {}),
        "public_feedback_image_id": sandbox.image_id if sandbox else None,
        "public_feedback_timeout_seconds": sandbox.timeout if sandbox else None,
        "public_feedback_scorer_sha256": scorer_digest() if sandbox else None,
        "tasks": {
            task_id: {
                "cohort": TASKS[task_id].cohort,
                "digest": task_digest(task_id),
                **({"attempt_order": orders[task_id]} if orders else {}),
            }
            for task_id in task_ids
        },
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
            verify_attempts(root, manifest)
        else:
            manifest = {"started_at": datetime.now(timezone.utc).isoformat(), **configuration}
            write_json(root / "manifest.json", manifest)
        for task_id in manifest["tasks"]:
            order = attempt_order(manifest, task_id)
            collect_task(model, root, task_id, order, sandbox, patch_policy, submission_format)
    return manifest


def collect_task(model, root, task_id, order, sandbox, patch_policy, submission_format):
    directory = root / task_id
    bundle_dir = directory / "bundle"
    files = bundle(task_id)
    verify_bundle(bundle_dir, task_id, required=False)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        if not (bundle_dir / name).exists():
            write_text(bundle_dir / name, content)
    first_prompt = initial_prompt(files, submission_format)
    first_reply, feedback = "", None
    for attempt, arm in enumerate(order, 1):
        prefix = directory / f"attempt-{attempt}"
        metadata, patch, reply = read_attempt(root, task_id, attempt, schema=2)
        prompt = prompt_for_arm(first_prompt, first_reply, feedback, submission_format, arm, controlled=len(order) == 3)
        prompt_hash = text_digest(prompt)
        if metadata["status"] == "missing_attempt":
            prefix.mkdir(exist_ok=True)
            write_text(prefix / "prompt.txt", prompt)
            write_json(prefix / "request.json", {"status": "in_progress", "prompt_sha256": prompt_hash})
            metadata, reply = model.request(prompt)
            patch = diff_from_source(reply, files["starter.py"]) if submission_format == "source" else extract_patch(reply)
            write_text(prefix / "response.txt", reply)
            write_text(prefix / "patch.diff", patch)
            metadata = {
                **metadata, "prompt_sha256": prompt_hash, "response_sha256": text_digest(reply),
                "patch_sha256": text_digest(patch),
            }
            write_json(prefix / "request.json", metadata)
            if metadata["status"] == "model_http_error" and metadata.get("http_status") in {401, 403, 404}:
                raise RuntimeError(f"Model endpoint returned HTTP {metadata['http_status']}. See {prefix / 'request.json'}.")
        elif metadata.get("prompt_sha256") != prompt_hash:
            raise ValueError(f"stored prompt does not match the collection protocol for {task_id}, attempt {attempt}")
        elif metadata["status"] == "interrupted_attempt":
            # A request might have reached the model before collection stopped.
            write_json(prefix / "request.json", metadata)

        if arm == INITIAL and FEEDBACK in order:
            first_reply = reply
            feedback_path = prefix / "public-feedback.json"
            feedback = read_public_feedback(prefix, task_id, metadata)
            if feedback is None:
                feedback = score_patch(
                    task_id, patch, "public", sandbox, metadata["status"], patch_policy=patch_policy,
                )
                write_json(feedback_path, feedback)
            feedback_index = order.index(FEEDBACK) + 1
            revision_started = (directory / f"attempt-{feedback_index}" / "request.json").is_file()
            if "public_feedback_sha256" not in metadata and not revision_started:
                content = feedback_path.read_bytes().decode("utf-8")
                write_json(prefix / "request.json", {**metadata, "public_feedback_sha256": text_digest(content)})


def rescore(root, sandbox, *, patch_policy=None, output=None, summary=None):
    with run_lock(root, exclusive=output is not None or summary is not None):
        manifest = load_manifest(root)
        verify_attempts(root, manifest)
        report = score_run(root, manifest, sandbox, patch_policy=patch_policy)
        rendered = markdown(report) if summary is not None else None
        if output is not None:
            write_json(output, report)
        if summary is not None:
            write_text(summary, rendered)
        return report


def score_run(root, manifest, sandbox, *, patch_policy=None):
    suite = manifest_suite(manifest)
    collection_policy = manifest.get("patch_policy", "strict")
    grading_policy = patch_policy if patch_policy is not None else collection_policy
    if grading_policy not in PATCH_POLICIES:
        raise ValueError(f"Unknown patch policy {grading_policy}")
    attempts = manifest["attempts_per_task"]
    controlled = attempts == 3
    report = {
        "model": manifest["model"],
        "suite": suite,
        "suite_task_count": len(SUITES[suite]),
        "shard": manifest.get("shard"),
        "task_digests": {task_id: item["digest"] for task_id, item in manifest["tasks"].items()},
        "patch_policy": grading_policy,
        **({"submission_format": manifest["submission_format"]} if "submission_format" in manifest else {}),
        **({"experiment_protocol": manifest["experiment_protocol"]} if controlled else {}),
        "public_feedback_patch_policy": collection_policy if attempts > 1 else None,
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
    for arm in ARM_ORDER[:attempts]:
        tasks = {}
        for task_id in manifest["tasks"]:
            attempt = attempt_order(manifest, task_id).index(arm) + 1
            request, patch, _ = read_attempt(root, task_id, attempt, manifest["schema_version"])
            if request["status"] not in {"missing_attempt", "interrupted_attempt"}:
                verify_bundle(root / task_id / "bundle", task_id, required=True)
            tasks[task_id] = {
                "cohort": TASKS[task_id].cohort,
                "family": TASKS[task_id].family,
                **({"call_index": attempt} if controlled else {}),
                "model_request": request,
                **score_patch(
                    task_id, patch, "evaluation", sandbox, request["status"], patch_policy=grading_policy,
                ),
            }
        report["arms"][arm] = group_scores(tasks)
    return report
