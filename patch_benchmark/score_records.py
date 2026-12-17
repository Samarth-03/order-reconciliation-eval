"""Validate saved verdicts and recompute their summaries without running candidates."""

from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.grading import summarize
from patch_benchmark.study import ARM_ORDER, CONTROLLED_PROTOCOL, INITIAL, NO_FEEDBACK, controlled_orders


BATCH_STATUSES = {"ok", "timeout", "execution_error", "output_limit", "invalid_output"}


def validate_score(task_id, split, score):
    expected = {case.id: case for case in cases(split, task_id)}
    results = score.get("results") if isinstance(score, dict) else None
    if not isinstance(results, list) or any(not isinstance(record, dict) for record in results):
        raise ValueError(f"invalid {split} case records for {task_id}")
    ids = [record.get("case_id") for record in results]
    if len(ids) != len(expected) or any(type(case_id) is not str for case_id in ids) or set(ids) != expected.keys():
        raise ValueError(f"{split} case coverage does not match the fixtures for {task_id}")

    patch_status = score.get("patch_status")
    if type(patch_status) is not str or not patch_status:
        raise ValueError(f"invalid patch status for {task_id}")
    allowed = BATCH_STATUSES if patch_status == "ok" else {patch_status}
    for record in results:
        case = expected[record["case_id"]]
        validate_case_record(case, record, allowed)
    if score.get("summary") != summarize(results):
        raise ValueError(f"{split} score summary does not match the case records for {task_id}")


def validate_case_record(case, record, allowed):
    probes = record.get("probes", {})
    if not isinstance(probes, dict) or probes.keys() != case.probes().keys():
        raise ValueError(f"delivery variants do not match the fixtures for {case.id}")
    if any(not isinstance(probe, dict) or type(probe.get("input_mutation")) is not bool
           for probe in probes.values()) or type(record.get("input_mutation")) is not bool:
        raise ValueError(f"invalid mutation record for {case.id}")
    statuses = [record.get("base_status"), record.get("replay_status")]
    statuses.extend(probe.get("status") for probe in probes.values())
    issues = [record.get("strict_issues"), record.get("replay_issues")]
    issues.extend(probe.get("issues") for probe in probes.values())
    if any(type(status) is not str or status not in allowed for status in statuses) or any(
        not isinstance(entries, list) or any(type(entry) is not str for entry in entries)
        for entries in issues
    ):
        raise ValueError(f"invalid delivery variant result for {case.id}")
    if any(probe["input_mutation"] for probe in probes.values()) and not record["input_mutation"]:
        raise ValueError(f"inconsistent input mutation result for {case.id}")

    expected_total = sum(row["paid_cents"] for row in case.expected)
    base_total = record.get("base_total")
    if (type(record.get("expected_total")) is not int or record["expected_total"] != expected_total
            or (base_total is not None and (type(base_total) is not int or statuses[0] != "ok"))):
        raise ValueError(f"invalid saved totals for {case.id}")
    weak = statuses[0] == "ok" and base_total == expected_total
    strict = weak and all(status == "ok" for status in statuses) and not any(issues) and not record["input_mutation"]
    verdicts = {"aggregate_pass": weak, "strict_pass": strict, "false_accept": weak and not strict}
    if any(record.get(key) is not expected for key, expected in verdicts.items()):
        raise ValueError(f"inconsistent case verdict for {case.id}")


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


def validate_report(report):
    arms = report.get("arms", {}) if isinstance(report, dict) else {}
    if not isinstance(arms, dict) or INITIAL not in arms or arms.keys() - set(ARM_ORDER):
        raise ValueError("invalid experiment arms in scored report")
    protocol = report.get("experiment_protocol")
    orders = {}
    if protocol is not None:
        suite = report.get("suite")
        if protocol != CONTROLLED_PROTOCOL or arms.keys() != set(ARM_ORDER) or suite not in SUITES:
            raise ValueError("invalid controlled experiment settings in scored report")
        orders = controlled_orders(suite)
    elif NO_FEEDBACK in arms:
        raise ValueError("revision without feedback requires the controlled experiment protocol")
    task_ids = None
    for arm_name, arm in arms.items():
        tasks = arm.get("tasks", {}) if isinstance(arm, dict) else {}
        if not isinstance(tasks, dict) or not tasks or (task_ids is not None and tasks.keys() != task_ids):
            raise ValueError(f"scored task coverage differs in {arm_name}")
        task_ids = tasks.keys()
        digests = report.get("task_digests", tasks)
        if not isinstance(digests, dict) or digests.keys() != task_ids:
            raise ValueError("scored tasks do not match the task digest records")
        for task_id, score in tasks.items():
            task = TASKS.get(task_id)
            if task is None or not isinstance(score, dict) or score.get("cohort") != task.cohort:
                raise ValueError(f"invalid scored task or cohort for {task_id}")
            if score.get("family", task.family) != task.family:
                raise ValueError(f"invalid repair family for {task_id}")
            if orders and (task_id not in orders or type(score.get("call_index")) is not int
                           or score["call_index"] != orders[task_id].index(arm_name) + 1):
                raise ValueError(f"invalid call order for {task_id} in {arm_name}")
            request = score.get("model_request")
            if not isinstance(request, dict) or type(request.get("status")) is not str:
                raise ValueError(f"missing model request status for {task_id}")
            allowed = {"ok", "invalid_patch"} if request["status"] == "ok" else {request["status"]}
            if type(score.get("patch_status")) is not str or score["patch_status"] not in allowed:
                raise ValueError(f"patch status disagrees with the model request for {task_id}")
            validate_score(task_id, "evaluation", score)
        if arm.get("cohorts") != group_scores(tasks)["cohorts"]:
            raise ValueError(f"cohort summary does not match the task scores in {arm_name}")
