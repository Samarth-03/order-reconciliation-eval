"""Render a paired experiment summary from saved grading output."""

from collections import Counter
from html import escape


ARM_LABELS = {"one_shot": "One shot", "after_public_feedback": "After public feedback"}


def code(value):
    return f"<code>{escape(str(value)).replace('|', '&#124;')}</code>"


def strict_task_pass(task):
    return all(case["strict_pass"] for case in task["results"])


def transitions(pairs):
    counts = Counter(pairs)
    return counts[False, True], counts[True, False], counts[True, True], counts[False, False]


def failure_examples(arms):
    examples = {}
    used_cases = set()
    for arm_name, arm in arms.items():
        for task in arm["tasks"].values():
            for case in task["results"]:
                if case["strict_pass"] or case["case_id"] in used_cases:
                    continue
                probes = case.get("probes", {})
                statuses = [("original", case["base_status"]), ("replay", case["replay_status"])]
                statuses.extend((name, probe["status"]) for name, probe in probes.items())
                failed_batches = [f"{name} {status}" for name, status in statuses if status != "ok"]
                replay_issues = case["replay_issues"] + [
                    f"{name}: {issue}" for name, probe in probes.items() for issue in probe["issues"]
                ]
                if failed_batches:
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
                if category not in examples:
                    examples[category] = (arm_name, case["case_id"], detail)
                    used_cases.add(case["case_id"])
    preferred = (
        "Grand-total false accept",
        "Replay failure after a correct original report",
        "Batch or submission failure",
        "Grand-total rejection",
    )
    return [(category, *examples[category]) for category in preferred if category in examples][:3]


def markdown(report):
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
    lines.extend(["", f"Recorded calls or call failures for {attempted} of {len(requests)} planned slots."])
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

    examples = failure_examples(arms)
    if examples:
        lines.extend(["", "## Observed failures", ""])
        for category, arm_name, case_id, detail in examples:
            lines.append(f"- {category} on {code(case_id)} ({ARM_LABELS[arm_name]}). {code(detail[:500])}")
    return "\n".join(lines) + "\n"
