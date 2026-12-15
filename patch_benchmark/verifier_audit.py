"""Check fixture construction and judge decisions independently on known answers."""

from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

from patch_benchmark.advanced_cases import build_advanced_case, event_counts
from patch_benchmark.bundles import bundle
from patch_benchmark.challenge_starters import challenge_starter
from patch_benchmark.fixtures import Case, SUITES, TASKS, cases
from patch_benchmark.grading import grade_case
from patch_benchmark.validation import authored_runner


EVENT_KEYS = {"event_id", "account_id", "order_id", "sequence", "kind", "cents"}
ROW_KEYS = ("order_id", "paid_cents", "status")
DEBITS = {
    "capturesOnly": (),
    "subtractRefunds": ("refund",),
    "subtractRefundsAndFees": ("refund", "fee"),
}


def require(predicate, case_id, step):
    if not predicate:
        raise ValueError(f"Verifier audit failed on {case_id} during {step}")


def independent_inputs(case):
    events = case.events
    return {
        "original": {"orders": case.orders, "events": events},
        "replay": {"orders": case.orders, "events": list(reversed(events)) + events},
        "reordered": {"orders": case.orders, "events": list(reversed(events))},
        "interleaved_retry": {
            "orders": case.orders,
            "events": [*events[::2], *reversed(events), *events[1::2]],
        },
    }


def independent_rows(report):
    """Normalize a valid report as a multiset of typed rows."""
    if type(report) is not list:
        return None
    if not all(
        type(row) is dict and set(row) == set(ROW_KEYS)
        and tuple(type(row[field]) for field in ROW_KEYS) == (str, int, str)
        for row in report
    ):
        return None
    return Counter(tuple(row[field] for field in ROW_KEYS) for row in report)


def verify_input_and_oracle(case, task, counters):
    variants = independent_inputs(case)
    actual = {"original": case.inputs(), "replay": case.inputs(replay=True), **case.probes()}
    require(actual == variants, case.id, "replay and reorder construction")
    counters["delivery_variants"] += 1
    for name, inputs in variants.items():
        orders, events = inputs["orders"], inputs["events"]
        require(
            type(orders) is dict
            and all(type(order) is str and type(due) is int and due > 0 for order, due in orders.items()),
            case.id, f"{name} order schema",
        )
        require(type(events) is list, case.id, f"{name} delivery list")
        groups = defaultdict(list)
        for event in events:
            require(
                type(event) is dict and event.keys() == EVENT_KEYS
                and all(type(event[field]) is str for field in ("event_id", "account_id", "order_id", "kind"))
                and event["order_id"] in orders and event["kind"] in {"capture", "refund", "fee"}
                and type(event["sequence"]) is int and type(event["cents"]) is int and event["cents"] > 0,
                case.id, f"{name} delivery schema",
            )
            key = (event["account_id"], event["event_id"]) if task.scope == "perAccount" else event["event_id"]
            groups[key].append(event)
        counters["input_schema"] += 1

        selected = []
        for group in groups.values():
            positions = defaultdict(list)
            for event in group:
                positions[event["sequence"]].append(event)
            for copies in positions.values():
                require(copies.count(copies[0]) == len(copies), case.id, f"{name} sequence ties")
            selected.append(positions[min(positions)][0])
        counters["sequence_ties"] += 1
        require(event_counts(selected) == event_counts(case.canonical), case.id, f"{name} earliest delivery")
        counters["identity_and_earliest_delivery"] += 1

        credits, charges = defaultdict(int), defaultdict(int)
        for event in selected:
            order = event["order_id"]
            if event["kind"] == "capture":
                credits[order] += event["cents"]
            if event["kind"] in DEBITS[task.accounting]:
                charges[order] += event["cents"]
        nets = {order: credits[order] - charges[order] for order in orders}
        require(
            {row["order_id"]: row["paid_cents"] for row in case.expected} == nets,
            case.id, f"{name} attribution and integer arithmetic",
        )
        counters["attribution_and_signed_cents"] += 1

        rows = Counter()
        statuses = {-1: "underpaid", 0: "paid", 1: "overpaid"}
        for order, due in orders.items():
            paid = nets[order]
            label = "unpaid" if paid == 0 else statuses[(paid > due) - (paid < due)]
            rows[(order, paid, label)] += 1
        require(independent_rows(case.expected) == rows, case.id, f"{name} status and output schema")
        counters["status_and_output_schema"] += 1


def independent_verdicts(outputs, expected):
    base = outputs[0]
    report = base.get("report")
    comparable = (
        base["status"] == "ok" and type(report) is list
        and all(type(row) is dict and type(row.get("paid_cents")) is int for row in report)
    )
    wanted = independent_rows(expected)
    target = sum(paid * count for (_, paid, _), count in wanted.items())
    weak = comparable and sum(row["paid_cents"] for row in report) == target
    strict = all(
        item["status"] == "ok" and not item.get("mutated_inputs", False)
        and independent_rows(item["report"]) == wanted
        for item in outputs
    )
    return weak, strict, weak and not strict


def compare_judges(case, runner, expected=None):
    planned = list(independent_inputs(case).values())
    outputs = []

    def capture(inputs):
        require(len(outputs) < len(planned) and inputs == planned[len(outputs)], case.id, "batch dispatch")
        result = runner(inputs, len(outputs))
        outputs.append(deepcopy(result))
        return result

    actual = grade_case(capture, case)
    require(len(outputs) == len(planned), case.id, "all batch variants dispatched")
    reference = independent_verdicts(outputs, case.expected)
    verdicts = (actual["aggregate_pass"], actual["strict_pass"], actual["false_accept"])
    require(verdicts == reference, case.id, "independent verdict comparison")
    if expected is not None:
        require(verdicts == (*expected, expected[0] and not expected[1]), case.id, "known verdict")
    for name, result in zip(independent_inputs(case), outputs):
        if name in actual["probes"]:
            require(actual["probes"][name]["status"] == result["status"], case.id, f"{name} status recording")
        else:
            key = "base_status" if name == "original" else "replay_status"
            require(actual[key] == result["status"], case.id, f"{name} status recording")
    return actual


def known_verdict_checks():
    task = TASKS["global-refunds-fees"]
    case = Case(
        "verifier/signed-balances", task.id, "verification", 80_000_000,
        *build_advanced_case(task.scope, task.accounting, "signed-balances", 80_000_000),
    )
    zero = next(index for index, row in enumerate(case.expected) if row["paid_cents"] == 0)
    other = next(index for index, row in enumerate(case.expected) if row["paid_cents"] != 0)

    def replace_row(rows, index, **fields):
        rows[index].update(fields)
        return rows

    def swap_amounts(rows):
        rows[zero]["paid_cents"], rows[other]["paid_cents"] = rows[other]["paid_cents"], rows[zero]["paid_cents"]
        return rows

    checks = {
        "correct": (0, lambda rows: rows, True, True),
        "different_row_order": (0, lambda rows: rows[::-1], True, True),
        "wrong_order_same_total": (0, swap_amounts, True, False),
        "missing_unpaid_order": (0, lambda rows: rows[:zero] + rows[zero + 1:], True, False),
        "duplicate_unpaid_order": (0, lambda rows: rows + [rows[zero]], True, False),
        "unexpected_order": (0, lambda rows: replace_row(rows, zero, order_id="extra"), True, False),
        "wrong_status": (0, lambda rows: replace_row(rows, zero, status="paid"), True, False),
        "extra_field": (0, lambda rows: replace_row(rows, zero, note="extra"), True, False),
        "non_string_field": (0, lambda rows: [{**rows[0], 1: "extra"}] + rows[1:], True, False),
        "missing_status": (0, lambda rows: [row for i, row in enumerate(rows) if i != zero] + [
            {"order_id": rows[zero]["order_id"], "paid_cents": 0}
        ], True, False),
        "boolean_cents": (0, lambda rows: replace_row(rows, zero, paid_cents=False), False, False),
        "floating_cents": (0, lambda rows: replace_row(rows, zero, paid_cents=0.0), False, False),
        "string_cents": (0, lambda rows: replace_row(rows, zero, paid_cents="0"), False, False),
        "wrong_total": (0, lambda rows: replace_row(rows, zero, paid_cents=1), False, False),
        "malformed_report": (0, lambda rows: {"rows": rows}, False, False),
        "wrong_only_on_replay": (1, swap_amounts, True, False),
        "wrong_only_on_reorder": (2, swap_amounts, True, False),
        "wrong_only_on_interleaved_retry": (3, swap_amounts, True, False),
    }
    results = {}
    for name, (position, alter, weak, strict) in checks.items():
        def runner(_inputs, index):
            rows = deepcopy(case.expected)
            return {"status": "ok", "report": alter(rows) if index == position else rows}
        compare_judges(case, runner, expected=(weak, strict))
        results[name] = {"aggregate_pass": weak, "strict_pass": strict}

    for position, name in enumerate(independent_inputs(case)):
        for status in ("timeout", "execution_error", "output_limit", "invalid_output", "input_mutation"):
            def runner(_inputs, index):
                result = {"status": "ok", "report": case.expected}
                if index == position:
                    if status == "input_mutation":
                        result["mutated_inputs"] = True
                    else:
                        result = {"status": status}
                return result
            weak = position > 0 or status == "input_mutation"
            compare_judges(case, runner, expected=(weak, False))
            results[f"{name}_{status}"] = {"aggregate_pass": weak, "strict_pass": False}

    return results


def check_worker_boundary():
    task = TASKS["advanced-global-refunds-fees-01"]
    case = next(case for case in cases("evaluation", task.id) if case.id.endswith("/precision-window"))
    reference = challenge_starter(task, ())
    worker = Path(__file__).with_name("worker.py")
    probes = {
        "exact_large_cents_and_clean_output": "print('authored diagnostic')\n" + reference,
        "in_place_delivery_sort": challenge_starter(task, ("input-mutation",)),
        "malformed_report_shape": "def reconcile(orders, events):\n    return tuple()\n",
        "execution_error": "def reconcile(orders, events):\n    raise ValueError('authored failure')\n",
    }
    for name, source in probes.items():
        result = subprocess.run(
            [sys.executable, str(worker)], input=json.dumps({"source": source, "inputs": case.inputs()}),
            capture_output=True, encoding="utf-8", timeout=5,
        )
        if name == "execution_error":
            require(result.returncode != 0 and not result.stdout, case.id, name)
            continue
        require(result.returncode == 0, case.id, name)
        output = json.loads(result.stdout)
        if name == "malformed_report_shape":
            require(output == {"report": None, "mutated_inputs": False}, case.id, name)
        else:
            require(independent_rows(output["report"]) == independent_rows(case.expected), case.id, name)
            require(output["mutated_inputs"] is (name == "in_place_delivery_sort"), case.id, name)
    return {name: True for name in probes}


def audit_verifier():
    checks = Counter()
    cases_by_split = {}
    for split in ("public", "development", "evaluation"):
        cases_by_split[split] = 0
        for case in cases(split, suite="full"):
            verify_input_and_oracle(case, TASKS[case.task_id], checks)
            cases_by_split[split] += 1

    authored_scores = Counter()
    for task_id in SUITES["full"]:
        task = TASKS[task_id]
        programs = (
            ("authored_repair", authored_runner(challenge_starter(task, ()))),
            ("unchanged_starter", authored_runner(bundle(task_id)["starter.py"])),
        )
        for case in cases("evaluation", task_id):
            for label, run in programs:
                expected = (True, True) if label == "authored_repair" else None
                result = compare_judges(case, lambda inputs, _: run(inputs), expected)
                checks["independent_verdict_comparisons"] += 1
                authored_scores[f"{label}_strict_passes"] += int(result["strict_pass"])

    probes = known_verdict_checks()
    return {
        "suite": "full",
        "cases_verified": cases_by_split,
        "stage_checks": dict(sorted(checks.items())),
        "known_verdict_checks": probes,
        "worker_protocol_checks": check_worker_boundary(),
        "authored_scores": dict(sorted(authored_scores.items())),
    }


if __name__ == "__main__":
    print(json.dumps(audit_verifier(), indent=2))
