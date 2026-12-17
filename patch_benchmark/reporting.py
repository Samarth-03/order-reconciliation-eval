"""Render a paired experiment summary from saved grading output."""

from collections import Counter
from html import escape

from patch_benchmark.score_records import validate_report
from patch_benchmark.study import FEEDBACK, INITIAL, NO_FEEDBACK


ARM_LABELS = {INITIAL: "One shot", FEEDBACK: "After public feedback", NO_FEEDBACK: "Revision without feedback"}


def code(value):
    return f"<code>{escape(str(value)).replace('|', '&#124;')}</code>"


def strict_task_pass(task):
    return all(case["strict_pass"] for case in task["results"])


def transitions(pairs):
    counts = Counter(pairs)
    return counts[False, True], counts[True, False], counts[True, True], counts[False, False]


def feedback_comparison(arms):
    with_feedback = arms[FEEDBACK]["tasks"]
    without_feedback = arms[NO_FEEDBACK]["tasks"]
    lines = [
        "", "## Matched comparison of revisions", "",
        "| Cohort | Task pairs | Feedback scheduled first | Only feedback passed | Only no feedback passed |"
        " Both passed | Both failed | Strict pass difference |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cohort in ("all", "familiar", "shifted"):
        results = [
            (without_feedback[task_id], task) for task_id, task in with_feedback.items()
            if cohort == "all" or task["cohort"] == cohort
        ]
        if results:
            wins, losses, both, neither = transitions(
                (strict_task_pass(control), strict_task_pass(treatment)) for control, treatment in results
            )
            total = len(results)
            feedback_first = sum(treatment["call_index"] == 2 for _, treatment in results)
            difference = 100 * (wins - losses) / total
            lines.append(f"| {cohort} | {total} | {feedback_first} | {wins} | {losses} |"
                         f" {both} | {neither} | {difference:+.1f} pp |")
    lines.extend([
        "", "Both revisions start from the same initial reply. The difference is the strict task pass rate"
        " with feedback minus the rate without feedback. Missing and invalid submissions count as failures.",
    ])
    return lines


def failure_examples(arms):
    examples = {}
    used_cases = set()
    for arm_name, arm in arms.items():
        for task_id, task in arm["tasks"].items():
            for case in task["results"]:
                case_key = (arm_name, case["case_id"])
                if case["strict_pass"] or case_key in used_cases:
                    continue
                probes = case.get("probes", {})
                statuses = [("original", case["base_status"]), ("replay", case["replay_status"])]
                statuses.extend((name, probe["status"]) for name, probe in probes.items())
                failed_batches = [f"{name} {status}" for name, status in statuses if status != "ok"]
                replay_issues = case["replay_issues"] + [
                    f"{name}: {issue}" for name, probe in probes.items() for issue in probe["issues"]
                ]
                if task["patch_status"] == "invalid_patch":
                    category = "Invalid patch before execution"
                    detail = task.get("patch_error") or "Patch validation failed."
                elif failed_batches:
                    category = "Batch or submission failure"
                    detail = ", ".join(failed_batches)
                elif case["false_accept"] and not case["strict_issues"] and replay_issues:
                    category = "Replay failure after a correct original report"
                    detail = replay_issues[0]
                elif case["false_accept"]:
                    category = "Grand-total false accept"
                    detail = (case["strict_issues"] + replay_issues or ["Input mutation"])[0]
                else:
                    category = "Grand-total rejection"
                    detail = f"Expected total {case['expected_total']}, reported total {case['base_total']}."
                bucket = (category, arm_name if category == "Invalid patch before execution" else None)
                if bucket not in examples:
                    subject = task_id if category == "Invalid patch before execution" else case["case_id"]
                    examples[bucket] = (arm_name, subject, detail)
                    used_cases.add(case_key)
    preferred = (
        "Grand-total false accept",
        "Replay failure after a correct original report",
        "Invalid patch before execution",
        "Batch or submission failure",
        "Grand-total rejection",
    )
    return [
        (category, *example)
        for category in preferred for (kind, _), example in examples.items() if kind == category
    ][:3]


def markdown(report):
    validate_report(report)
    arms = report["arms"]
    tasks = len(arms["one_shot"]["tasks"])
    suite_size = report.get("suite_task_count", tasks)
    lines = [
        "# Payment ledger model evaluation",
        "",
        f"Requested model {code(report['model'])} via {code(report['model_provider'])}.",
        f"Task suite {code(report.get('suite', 'core'))}. This report covers {tasks} of {suite_size} tasks.",
        "",
        "| Arm | Cohort | Strict tasks | Strict cases | Grand-total cases |"
        " False accepts / all cases | False accepts / grand-total passes | Invalid patches |"
        " Model or missing-attempt failures | Cases with a batch timeout |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    policy = report.get("patch_policy") or "strict"
    feedback_policy = report.get("public_feedback_patch_policy")
    requests = []
    for arm_name, arm in arms.items():
        requests.extend(task["model_request"] for task in arm["tasks"].values())
        for cohort, counts in arm["cohorts"].items():
            if not counts["tasks"]:
                continue
            group = [task for task in arm["tasks"].values() if task["cohort"] == cohort]
            invalid = sum(task["patch_status"] == "invalid_patch" for task in group)
            collection_failures = sum(task["model_request"]["status"] != "ok" for task in group)
            timeouts = sum(
                "timeout" in (case["base_status"], case["replay_status"])
                or any(probe["status"] == "timeout" for probe in case.get("probes", {}).values())
                for task in group for case in task["results"]
            )
            false_accepts, aggregate = counts["false_accept"], counts["aggregate_pass"]
            lines.append(
                f"| {ARM_LABELS[arm_name]} | {cohort} | {counts['tasks_strict_pass']}/{counts['tasks']}"
                f" | {counts['strict_pass']}/{counts['cases']} | {aggregate}/{counts['cases']}"
                f" | {false_accepts}/{counts['cases']} | {f'{false_accepts}/{aggregate}' if aggregate else '—'}"
                f" | {invalid} | {collection_failures} | {timeouts} |"
            )
    usages = [request["usage"] for request in requests if request.get("usage")]
    served_models = sorted({request["served_model"] for request in requests if request.get("served_model")})
    status = Counter(request["status"] for request in requests)
    attempted = len(requests) - status["missing_attempt"]
    lines.append("")
    if report["model_settings"].get("authentication") == "chatgpt":
        lines.append("Authentication used the local ChatGPT sign-in.")
    if "submission_format" in report:
        lines.append(f"Model submission format {code(report['submission_format'])}.")
    if "experiment_protocol" in report:
        lines.append(f"Experiment protocol {code(report['experiment_protocol'])}.")
    lines.append(f"Evaluation patch policy {code(policy)}.")
    if feedback_policy or "after_public_feedback" in arms:
        lines.append(f"Public feedback patch policy {code(feedback_policy or 'strict')}.")
    lines.append(f"Recorded calls or call failures for {attempted} of {len(requests)} planned slots.")
    max_tokens = report["model_settings"].get("max_output_tokens")
    if max_tokens:
        lines.append(f"The configured output budget was {max_tokens:,} tokens per call.")
    if usages:
        inputs = sum(usage.get("input_tokens", 0) for usage in usages)
        outputs = sum(usage.get("output_tokens", 0) for usage in usages)
        lines.append(f"Token usage was available for {len(usages)} calls ({inputs:,} input, {outputs:,} output).")
    if served_models:
        lines.append("Model IDs returned by the provider were " + ", ".join(map(code, served_models)) + ".")
    if not status["ok"]:
        lines.extend(["", "No model response was eligible for scoring. The table records collection failures."])

    families = {task.get("family", "reconciliation")
                for arm in arms.values() for task in arm["tasks"].values()}
    if len(families) > 1:
        lines.extend([
            "", "## Outcomes by repair family", "",
            "| Arm | Family | Strict tasks | Strict cases | False accepts |",
            "| --- | --- | ---: | ---: | ---: |",
        ])
        for arm_name, arm in arms.items():
            for family in sorted(families):
                group = [task for task in arm["tasks"].values() if task.get("family", "reconciliation") == family]
                results = [case for task in group for case in task["results"]]
                if group:
                    lines.append(
                        f"| {ARM_LABELS[arm_name]} | {family} | {sum(map(strict_task_pass, group))}/{len(group)}"
                        f" | {sum(case['strict_pass'] for case in results)}/{len(results)}"
                        f" | {sum(case['false_accept'] for case in results)} |"
                    )

    if "after_public_feedback" in arms:
        before = arms["one_shot"]["tasks"]
        after = arms["after_public_feedback"]["tasks"]
        lines.extend([
            "", "## Paired strict task outcomes", "",
            "| Cohort | Task pairs | Both replies eligible | Fail → pass | Pass → fail | Passed both | Failed both |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for cohort in ("familiar", "shifted"):
            paired_tasks = [
                (task, after[task_id])
                for task_id, task in before.items() if task["cohort"] == cohort
            ]
            if paired_tasks:
                improved, regressed, passed, failed = transitions(
                    (strict_task_pass(initial), strict_task_pass(final))
                    for initial, final in paired_tasks
                )
                eligible = sum(
                    initial["model_request"]["status"] == final["model_request"]["status"] == "ok"
                    for initial, final in paired_tasks
                )
                lines.append(
                    f"| {cohort} | {len(paired_tasks)} | {eligible} | {improved}"
                    f" | {regressed} | {passed} | {failed} |"
                )
        lines.extend([
            "", "Each task is paired with its own initial submission. A task passes only if all its"
            " evaluation cases pass. Missing and invalid submissions count as failed tasks.",
        ])

    if NO_FEEDBACK in arms:
        lines.extend(feedback_comparison(arms))

    examples = failure_examples(arms)
    if examples:
        lines.extend(["", "## Observed failures", ""])
        for category, arm_name, case_id, detail in examples:
            lines.append(f"- {category} on {code(case_id)} ({ARM_LABELS[arm_name]}). {code(detail[:500])}")
    return "\n".join(lines) + "\n"
