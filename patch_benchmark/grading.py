"""Score one batch and its replay with the same outputs for both graders."""

from collections import Counter
from copy import deepcopy


ROW_FIELDS = {"order_id", "paid_cents", "status"}


def total(report):
    if type(report) is not list or any(
        type(row) is not dict or type(row.get("paid_cents")) is not int for row in report
    ):
        return None
    return sum(row["paid_cents"] for row in report)


def strict_issues(report, expected):
    if type(report) is not list:
        return ["report must be a list"]
    actual, issues = {}, []
    for row in report:
        if (
            type(row) is not dict or row.keys() != ROW_FIELDS
            or type(row["order_id"]) is not str or type(row["paid_cents"]) is not int
            or type(row["status"]) is not str
        ):
            issues.append("each row must have exactly a string order ID, integer cents, and a string status")
            continue
        order = row["order_id"]
        if order in actual:
            issues.append(f"duplicate order {order!r}")
        actual[order] = row

    expected_by_id = {row["order_id"]: row for row in expected}
    for order in sorted(actual.keys() - expected_by_id.keys()):
        issues.append(f"unexpected order {order!r}")
    for order, row in expected_by_id.items():
        if order not in actual:
            issues.append(f"missing order {order!r}")
        elif actual[order] != row:
            issues.append(f"{order!r}: expected {row!r}, got {actual[order]!r}")
    return issues


def grade_case(run, case):
    # Runner errors are separate from a completed but incorrect reconciliation.
    base = run(deepcopy(case.inputs()))
    replay = run(deepcopy(case.inputs(replay=True)))
    base_issues = strict_issues(base["report"], case.expected) if base["status"] == "ok" else []
    replay_issues = strict_issues(replay["report"], case.expected) if replay["status"] == "ok" else []
    aggregate_pass = base["status"] == "ok" and total(base["report"]) == total(case.expected)
    strict_pass = (
        base["status"] == replay["status"] == "ok" and not base_issues and not replay_issues
        and not base.get("mutated_inputs", False) and not replay.get("mutated_inputs", False)
    )
    probes = {}
    for name, inputs in case.probes().items():
        output = run(deepcopy(inputs))
        issues = strict_issues(output["report"], case.expected) if output["status"] == "ok" else []
        probes[name] = {
            "status": output["status"], "issues": issues,
            "input_mutation": output.get("mutated_inputs", False),
        }
    strict_pass = strict_pass and all(
        probe["status"] == "ok" and not probe["issues"] and not probe["input_mutation"]
        for probe in probes.values()
    )
    return {
        "case_id": case.id,
        "aggregate_pass": aggregate_pass,
        "strict_pass": strict_pass,
        "false_accept": aggregate_pass and not strict_pass,
        "base_status": base["status"],
        "replay_status": replay["status"],
        "expected_total": total(case.expected),
        "base_total": total(base["report"]) if base["status"] == "ok" else None,
        "strict_issues": base_issues,
        "replay_issues": replay_issues,
        "input_mutation": (
            base.get("mutated_inputs", False) or replay.get("mutated_inputs", False)
            or any(probe["input_mutation"] for probe in probes.values())
        ),
        **({"probes": probes} if probes else {}),
    }


def summarize(results):
    counts = Counter(result[key] for result in results for key in ("base_status", "replay_status"))
    counts.update(probe["status"] for result in results for probe in result.get("probes", {}).values())
    return {
        "cases": len(results),
        **{key: sum(result[key] for result in results) for key in (
            "aggregate_pass", "strict_pass", "false_accept"
        )},
        "batch_status_counts": dict(sorted(counts.items())),
    }
