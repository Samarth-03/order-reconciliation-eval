"""Verify suite integrity against two independent authored reconcilers."""

from collections import Counter
import hashlib
import json

from patch_benchmark.audit import REFERENCES, identity
from patch_benchmark.bundles import bundle, case_data, task_digest
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.grading import grade_case, summarize


def check_case(case, task):
    if case.split == "development" and task.cohort != "familiar":
        raise ValueError(f"{case.id} leaks a held-out combination into development")
    if any(type(due) is not int or due <= 0 for due in case.orders.values()):
        raise ValueError(f"{case.id} contains an invalid amount due")
    deliveries = {}
    for event in case.events:
        if (
            event["order_id"] not in case.orders or type(event["cents"]) is not int
            or event["cents"] <= 0 or type(event["sequence"]) is not int
            or event["kind"] not in {"capture", "refund", "fee"}
        ):
            raise ValueError(f"{case.id} contains an invalid delivery")
        key = (identity(task, event), event["sequence"])
        if deliveries.setdefault(key, event) != event:
            raise ValueError(f"{case.id} contains conflicting deliveries tied on sequence")
    for reference in REFERENCES:
        def run(inputs):
            return {"status": "ok", "report": reference(task, **inputs)}
        if not grade_case(run, case)["strict_pass"]:
            raise ValueError(f"{reference.__name__} disagrees with the oracle on {case.id}")


def validate_suite(suite):
    split_counts, starter_results, fingerprints = {}, {}, {}
    ids, seeds = set(), set()
    fingerprint = hashlib.sha256()
    for split in ("public", "development", "evaluation"):
        counts = Counter()
        for case in cases(split, suite=suite):
            task = TASKS[case.task_id]
            if case.id in ids or case.seed in seeds:
                raise ValueError(f"{case.id} repeats a case ID or seed")
            ids.add(case.id)
            seeds.add(case.seed)
            check_case(case, task)
            counts[task.cohort] += 1
            fingerprint.update(json.dumps(case_data(case), sort_keys=True).encode("utf-8"))
        split_counts[split] = dict(sorted(counts.items()))

    for task_id in SUITES[suite]:
        # This code comes from the checked-in authored bundle, never a model submission.
        namespace = {}
        exec(compile(bundle(task_id)["starter.py"], "starter.py", "exec"), namespace)

        def run_starter(inputs):
            return {"status": "ok", "report": namespace["reconcile"](**inputs)}

        grades = [grade_case(run_starter, case) for case in cases("evaluation", task_id)]
        summary = summarize(grades)
        if summary["strict_pass"] == summary["cases"]:
            raise ValueError(f"{task_id} has no evaluation case that rejects its unchanged starter")
        starter_results[task_id] = {
            key: summary[key] for key in ("cases", "aggregate_pass", "strict_pass", "false_accept")
        }
        fingerprints[task_id] = task_digest(task_id)

    return {
        "suite": suite, "tasks": len(SUITES[suite]), "splits": split_counts,
        "references": [reference.__name__ for reference in REFERENCES],
        "fixture_sha256": fingerprint.hexdigest(), "task_sha256": fingerprints,
        "unchanged_starters": starter_results,
    }
