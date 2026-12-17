"""Verify the source records and analyze a completed controlled feedback study."""

import argparse
from collections import Counter
import json
from pathlib import Path

from patch_benchmark.artifacts import load_manifest, read_attempt, verify_run, write_text
from patch_benchmark.partitions import merge_reports
from patch_benchmark.reporting import ARM_LABELS, feedback_comparison, strict_task_pass, transitions
from patch_benchmark.score_records import validate_report
from patch_benchmark.study import ARM_ORDER, CONTROLLED_PROTOCOL, FEEDBACK, INITIAL, NO_FEEDBACK, attempt_order


def verify_scored_run(directory):
    manifest = load_manifest(directory)
    counts = verify_run(directory)["attempt_status_counts"]
    if manifest.get("experiment_protocol") != CONTROLLED_PROTOCOL or counts.get("missing_attempt"):
        raise ValueError(f"Expected a complete controlled run in {directory}")
    report = json.loads((directory / "report.json").read_bytes())
    validate_report(report)
    metadata = (
        "experiment_protocol", "model", "model_provider", "model_settings", "model_cli",
        "model_command", "suite", "shard", "submission_format", "patch_policy",
    )
    if any(report.get(key) != manifest.get(key) for key in metadata):
        raise ValueError(f"Scored run metadata differs from the manifest in {directory}")
    digests = {task_id: item["digest"] for task_id, item in manifest["tasks"].items()}
    if report["task_digests"] != digests:
        raise ValueError(f"Scored tasks differ from the manifest in {directory}")
    if (report["scoring_image_id"], report["scoring_timeout_seconds"], report["scorer_sha256"]) != (
        manifest["public_feedback_image_id"], manifest["public_feedback_timeout_seconds"],
        manifest["public_feedback_scorer_sha256"],
    ) or report["public_feedback_patch_policy"] != manifest["patch_policy"]:
        raise ValueError(f"Evaluation and public feedback used different grading settings in {directory}")
    for task_id in digests:
        for index, arm in enumerate(attempt_order(manifest, task_id), 1):
            request, _, _ = read_attempt(directory, task_id, index, manifest["schema_version"])
            if report["arms"][arm]["tasks"][task_id]["model_request"] != request:
                raise ValueError(f"Scored request does not match the saved request for {task_id} in {arm}")
    return report


def load_study(directory):
    if (directory / "manifest.json").is_file():
        return verify_scored_run(directory)
    shards = sorted(path for path in directory.glob("shard-*") if path.is_dir())
    reports = [verify_scored_run(path) for path in shards]
    merged = merge_reports(reports)
    if merged != json.loads((directory / "report.json").read_bytes()):
        raise ValueError("Combined report differs from the verified shard reports")
    return merged


def outcome(task):
    if strict_task_pass(task):
        return "strict pass"
    if task["model_request"]["status"] != "ok":
        return "call failure"
    if task["patch_status"] == "invalid_patch":
        return "invalid patch"
    return "other strict failure"


def markdown_analysis(report):
    arms = report["arms"]
    initial = arms[INITIAL]["tasks"]
    feedback = arms[FEEDBACK]["tasks"]
    control = arms[NO_FEEDBACK]["tasks"]
    total = len(initial)
    lines = [
        "# Controlled feedback analysis", "",
        f"Requested model `{report['model']}` via `{report['model_provider']}`. "
        f"Coverage was {total}/{report['suite_task_count']} tasks and {total * 3} planned model calls.",
        *feedback_comparison(arms),
        "", "## Submission outcomes and token use", "",
        "| Arm | Strict task passes | Other strict failures | Invalid patches | Call failures |"
        " Tasks with a false accept | Calls with usage | Input tokens | Output tokens |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in ARM_ORDER:
        tasks = list(arms[arm]["tasks"].values())
        counts = Counter(outcome(task) for task in tasks)
        usages = [task["model_request"]["usage"] for task in tasks if task["model_request"].get("usage")]
        inputs = sum(usage.get("input_tokens", 0) for usage in usages)
        outputs = sum(usage.get("output_tokens", 0) for usage in usages)
        false_accept_tasks = sum(task["summary"]["false_accept"] > 0 for task in tasks)
        lines.append(
            f"| {ARM_LABELS[arm]} | {counts['strict pass']} | {counts['other strict failure']} |"
            f" {counts['invalid patch']} | {counts['call failure']} | {false_accept_tasks} |"
            f" {len(usages)}/{total} | {inputs:,} | {outputs:,} |"
        )
    lines.extend([
        "", "## Matched outcomes by initial result and call order", "",
        "| Group | Tasks | Only feedback passed | Only no feedback passed | Both passed | Both failed |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    groups = (
        ("Initial submission passed", [tid for tid, task in initial.items() if strict_task_pass(task)]),
        ("Initial submission failed", [tid for tid, task in initial.items() if not strict_task_pass(task)]),
        ("Feedback scheduled first", [tid for tid, task in feedback.items() if task["call_index"] == 2]),
        ("Feedback scheduled second", [tid for tid, task in feedback.items() if task["call_index"] == 3]),
    )
    for name, task_ids in groups:
        wins, losses, both, neither = transitions(
            (strict_task_pass(control[tid]), strict_task_pass(feedback[tid])) for tid in task_ids
        )
        lines.append(f"| {name} | {len(task_ids)} | {wins} | {losses} | {both} | {neither} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="a saved pilot or merged controlled study")
    parser.add_argument("--output", type=Path, help="write the verified analysis to a Markdown file")
    args = parser.parse_args()
    try:
        summary = markdown_analysis(load_study(args.directory))
        if args.output:
            write_text(args.output, summary)
        else:
            print(summary, end="")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
