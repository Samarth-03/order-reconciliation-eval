import argparse
import json
import random

from benchmark import grade_response
from repair_eval.starter import reconcile, payment_status


def make_case(seed):
    rng = random.Random(seed)
    orders = {}
    events = []
    expected = []
    for status in ("paid", "underpaid", "overpaid", "unpaid"):
        order_id = f"order-{rng.randrange(100_000, 999_999)}-{len(orders)}"
        due = rng.randrange(100, 10_000)
        paid = {"paid": due, "underpaid": due - 1, "overpaid": due + 1, "unpaid": 0}[status]
        orders[order_id] = due
        expected.append({"order_id": order_id, "paid_cents": paid, "status": status})
        if paid:
            # Each paid order has two separate events, one of which is redelivered.
            first = paid // 2
            event = {"event_id": f"{order_id}-1", "order_id": order_id, "paid_cents": first}
            events.append(event)
            events.append({**event, "event_id": f"{order_id}-2", "paid_cents": paid - first})
            events.append(event.copy())
    rng.shuffle(events)
    return orders, events, expected


def deduplicate(orders, events):
    unique = {event["event_id"]: event for event in events}
    return reconcile(orders, unique.values())


def track_seen(orders, events):
    seen = set()
    totals = dict.fromkeys(orders, 0)
    for event in events:
        if event["event_id"] in seen:
            continue
        seen.add(event["event_id"])
        totals[event["order_id"]] += event["paid_cents"]
    return [
        {"order_id": order_id, "paid_cents": cents, "status": payment_status(cents, orders[order_id])}
        for order_id, cents in totals.items()
    ]


def put_total_on_one_order(orders, events):
    rows = deduplicate(orders, events)
    if rows:
        rows[0]["paid_cents"] = sum(row["paid_cents"] for row in rows)
        for row in rows[1:]:
            row["paid_cents"] = 0
    return rows


def drop_unpaid_orders(orders, events):
    return [row for row in deduplicate(orders, events) if row["paid_cents"]]


def mark_every_order_paid(orders, events):
    return [{**row, "status": "paid"} for row in deduplicate(orders, events)]


def submit_empty_report(orders, events):
    return []


CANDIDATES = {
    "deduplicate": (deduplicate, True),
    "track_seen": (track_seen, True),
    "unchanged_starter": (reconcile, False),
    "put_total_on_one_order": (put_total_on_one_order, False),
    "drop_unpaid_orders": (drop_unpaid_orders, False),
    "mark_every_order_paid": (mark_every_order_paid, False),
    "empty_report": (submit_empty_report, False),
}


def run_audit(seeds):
    cases = [make_case(seed) for seed in seeds]
    results = {}
    for name, (candidate, correct) in CANDIDATES.items():
        total_only_passes = 0
        strict_passes = 0
        for orders, events, expected in cases:
            report = candidate(orders, events)
            if sum(row["paid_cents"] for row in report) == sum(row["paid_cents"] for row in expected):
                total_only_passes += 1
            replayed_report = candidate(orders, events + list(reversed(events)))
            if not grade_response(json.dumps(report), expected) and not grade_response(
                json.dumps(replayed_report), expected
            ):
                strict_passes += 1
        results[name] = {
            "known_correct": correct,
            "total_only_passes": total_only_passes,
            "per_order_and_replay_passes": strict_passes,
        }
    return {"cases_per_candidate": len(cases), "candidates": results}


def main():
    parser = argparse.ArgumentParser(description="Compare two graders on hand-written candidate fixes.")
    parser.add_argument("--seed", type=int, default=100)
    args = parser.parse_args()
    seeds = list(range(args.seed, args.seed + 12))
    print(json.dumps({"seeds": seeds, **run_audit(seeds)}, indent=2))


if __name__ == "__main__":
    main()
