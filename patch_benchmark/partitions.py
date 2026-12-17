"""Partition model collection and combine compatible, disjoint scoring reports."""

from patch_benchmark.bundles import task_digest
from patch_benchmark.fixtures import SUITES
from patch_benchmark.score_records import group_scores, validate_report


def parse_shard(value):
    try:
        index, count = map(int, value.split("/"))
    except ValueError as error:
        raise ValueError("shard must be specified as INDEX/COUNT") from error
    if not 1 <= index <= count:
        raise ValueError("shards are numbered from 1 through COUNT")
    return {"index": index, "count": count}


def partition(task_ids, shard):
    if shard is None:
        return task_ids
    count = shard["count"]
    if count > len(task_ids):
        raise ValueError("shard count exceeds the number of selected tasks")
    return task_ids[shard["index"] - 1::count]


COMPATIBILITY_FIELDS = (
    "model", "suite", "suite_task_count", "model_provider", "model_settings", "model_cli",
    "model_command", "model_timeout_seconds", "patch_policy",
    "public_feedback_patch_policy", "public_feedback_image_id",
    "public_feedback_timeout_seconds", "public_feedback_scorer_sha256", "scorer_sha256",
    "scoring_image_id", "scoring_timeout_seconds",
)


def merge_reports(reports):
    if len(reports) < 2:
        raise ValueError("at least two scored runs are needed")
    first = reports[0]
    signature = {key: first.get(key) for key in COMPATIBILITY_FIELDS}
    submission_format = first.get("submission_format", "diff")
    protocol = first.get("experiment_protocol")
    suite_order = SUITES[first["suite"]]
    arms = {name: {} for name in first["arms"]}
    digests, shards = {}, []
    for report in reports:
        changed = [key for key, expected in signature.items() if report.get(key) != expected]
        if report.get("submission_format", "diff") != submission_format:
            changed.append("submission_format")
        if report.get("experiment_protocol") != protocol:
            changed.append("experiment_protocol")
        if changed:
            raise ValueError("Cannot merge reports with different settings: " + ", ".join(changed))
        if report["arms"].keys() != arms.keys():
            raise ValueError("Cannot merge reports with different experiment arms")
        current = report.get("task_digests", {})
        if not current or any(arm["tasks"].keys() != current.keys() for arm in report["arms"].values()):
            raise ValueError("Scored tasks do not match the run's task digest records")
        if current.keys() & digests.keys():
            raise ValueError("Scored runs overlap on tasks: " + ", ".join(sorted(current.keys() & digests.keys())))
        for task_id, digest in current.items():
            if task_id not in suite_order or task_digest(task_id) != digest:
                raise ValueError(f"Task bundle or evaluation cases changed for {task_id}")
        validate_report(report)
        digests.update(current)
        if report.get("shard"):
            shards.append(report["shard"])
        for name, arm in report["arms"].items():
            arms[name].update(arm["tasks"])

    ordered = [task_id for task_id in suite_order if task_id in digests]
    return {
        **signature,
        **({"submission_format": submission_format} if any("submission_format" in report for report in reports) else {}),
        **({"experiment_protocol": protocol} if protocol else {}),
        "shards": shards,
        "task_digests": {task_id: digests[task_id] for task_id in ordered},
        "arms": {
            name: group_scores({task_id: tasks[task_id] for task_id in ordered})
            for name, tasks in arms.items()
        },
    }
