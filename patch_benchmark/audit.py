"""Run both graders on authored reference implementations and deliberate faults."""

import json
from collections import defaultdict
from itertools import groupby
from operator import itemgetter

from patch_benchmark.fixtures import TASKS, cases
from patch_benchmark.grading import grade_case, summarize
from patch_benchmark.starter import reconcile as unchanged


def identity(task, event):
    event_id = event["event_id"]
    return (event["account_id"], event_id) if task.scope == "perAccount" else (event_id,)


def rows_from_totals(orders, totals):
    rows = []
    for order, due in orders.items():
        cents = totals.get(order, 0)
        if cents == 0:
            status = "unpaid"
        elif cents < due:
            status = "underpaid"
        elif cents == due:
            status = "paid"
        else:
            status = "overpaid"
        rows.append({"order_id": order, "paid_cents": cents, "status": status})
    return rows


def sorted_reference(task, orders, events, by_sequence=True):
    totals, seen = defaultdict(int), set()
    deliveries = sorted(events, key=itemgetter("sequence")) if by_sequence else events
    for event in deliveries:
        key = identity(task, event)
        if key in seen:
            continue
        seen.add(key)
        kind = event["kind"]
        if kind == "capture":
            totals[event["order_id"]] += event["cents"]
        elif kind == "refund" and task.accounting != "capturesOnly":
            totals[event["order_id"]] -= event["cents"]
        elif kind == "fee" and task.accounting == "subtractRefundsAndFees":
            totals[event["order_id"]] -= event["cents"]
    return rows_from_totals(orders, totals)


def grouped_reference(task, orders, events):
    def key(event):
        return identity(task, event)

    fees = task.accounting == "subtractRefundsAndFees"
    refunds = task.accounting != "capturesOnly"
    signs = {"capture": 1, "refund": -int(refunds), "fee": -int(fees)}
    ledger = [
        min(group, key=itemgetter("sequence"))
        for _, group in groupby(sorted(events, key=key), key)
    ]
    totals = {
        order: sum(signs[event["kind"]] * event["cents"] for event in ledger
                   if event["order_id"] == order)
        for order in orders
    }
    return [
        {
            "order_id": order,
            "paid_cents": net,
            "status": ("unpaid" if net == 0 else "underpaid" if net < orders[order]
                       else "overpaid" if net > orders[order] else "paid"),
        }
        for order, net in totals.items()
    ]


def wrong_order(task, orders, events):
    rows = sorted_reference(task, orders, events)
    if len(rows) > 1:
        rows[0]["paid_cents"], rows[1]["paid_cents"] = rows[1]["paid_cents"], rows[0]["paid_cents"]
    return rows


def omit_unpaid(task, orders, events):
    return [row for row in sorted_reference(task, orders, events) if row["paid_cents"]]


def wrong_status(task, orders, events):
    return [{**row, "status": "paid"} for row in sorted_reference(task, orders, events)]


def first_arrival(task, orders, events):
    return sorted_reference(task, orders, events, by_sequence=False)


def starter(task, orders, events):
    return unchanged(orders, events)


CANDIDATES = (sorted_reference, grouped_reference, wrong_order, omit_unpaid, wrong_status,
              first_arrival, starter)
REFERENCES = (sorted_reference, grouped_reference)


def run_audit():
    evaluation = list(cases("evaluation"))
    results = {}
    for candidate in CANDIDATES:
        grades = []
        for case in evaluation:
            def run(inputs):
                return {"status": "ok", "report": candidate(TASKS[case.task_id], **inputs)}
            grades.append(grade_case(run, case))
        results[candidate.__name__] = {
            "reference": candidate in REFERENCES,
            **summarize(grades),
            "first_false_accept": next((grade for grade in grades if grade["false_accept"]), None),
        }
    return {"split": "evaluation", "cases_per_candidate": len(evaluation), "candidates": results}


if __name__ == "__main__":
    print(json.dumps(run_audit(), indent=2))
