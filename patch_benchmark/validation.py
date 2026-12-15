"""Verify suite integrity against two independent authored reconcilers."""

from collections import Counter
from copy import deepcopy
import hashlib
import json

from patch_benchmark.audit import REFERENCES, identity
from patch_benchmark.bundles import bundle, case_data, task_digest
from patch_benchmark.challenge_starters import challenge_starter
from patch_benchmark.challenges import FOCUS_CASES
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


def authored_runner(source):
    # All callers provide checked-in starter templates, never model patches.
    namespace = {}
    exec(compile(source, "starter.py", "exec"), namespace)
    reconcile = namespace["reconcile"]

    def run(inputs):
        original = deepcopy(inputs)
        report = reconcile(**inputs)
        return {"status": "ok", "report": report, "mutated_inputs": inputs != original}

    return run


def verify_focused_faults(task, evaluation):
    repaired = authored_runner(challenge_starter(task, ()))
    if any(not grade_case(repaired, case)["strict_pass"] for case in evaluation):
        raise ValueError(f"Authored repair disagrees with the oracle for {task.id}")

    witnesses = {}
    focus = dict(task.advanced_focus)
    required = 3 if focus else 2
    for fault in task.faults:
        faulty = authored_runner(challenge_starter(task, (fault,)))
        names = focus.get(fault, FOCUS_CASES[fault])
        targeted = [case for case in evaluation if case.id.rsplit("/", 1)[-1] in names]
        failures = [case.id for case in targeted if not grade_case(faulty, case)["strict_pass"]]
        if len(failures) < required:
            raise ValueError(f"{task.id} has fewer than {required} held-out witnesses for {fault}")
        witnesses[fault] = failures
    return witnesses


def validate_suite(suite):
    split_counts, starter_results, fingerprints = {}, {}, {}
    fault_witnesses = {}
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
        task = TASKS[task_id]
        evaluation = list(cases("evaluation", task_id))
        starter = authored_runner(bundle(task_id)["starter.py"])
        grades = [grade_case(starter, case) for case in evaluation]
        if task.faults:
            fault_witnesses[task_id] = verify_focused_faults(task, evaluation)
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
        **({"fault_witnesses": fault_witnesses} if fault_witnesses else {}),
    }
