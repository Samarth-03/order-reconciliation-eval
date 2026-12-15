"""Independent transaction ledgers with more hostile delivery schedules."""

from collections import Counter

from patch_benchmark.challenge_cases import SCENARIO_BUILDERS, build_challenge
from patch_benchmark.scenarios import Ledger, mixed


STRESS_CASES = (
    "conflicting-payload", "shared-sequence", "merchant-matrix",
    "signed-balances", "wide-volume", "retry-chain", "empty-ledger",
    "empty-events", "precision-window",
)


def replace_deliveries(ledger, scenario):
    originals = ledger.postings
    if not originals:
        return []
    alternate_order = next(reversed(ledger.orders))
    retries = []
    for index, event in enumerate(originals):
        later = {**event, "sequence": event["sequence"] + 1_000, "cents": event["cents"] + index + 1}
        if ledger.scope == "global":
            later["account_id"] = f"backup-{event['account_id']}"
        if scenario == "conflicting-payload":
            later["order_id"] = alternate_order
            later["kind"] = "fee" if event["kind"] == "capture" else "capture"
        retries.append(later)
    # Some canonical and late deliveries arrive together, while others arrive far apart.
    deliveries = retries[::-1] + originals[1::2] + originals[::2] + originals[::3]
    if scenario == "retry-chain":
        deliveries.extend({**event, "sequence": event["sequence"] + 1_000} for event in retries)
    return deliveries


def build_advanced_case(scope, accounting, scenario, seed):
    if scenario in SCENARIO_BUILDERS and scenario != "large-installments":
        return build_challenge(scope, accounting, scenario, seed, canonical=True)

    ledger = Ledger(scope, accounting, seed)
    if scenario == "large-installments":
        # Both captures round in the same direction if incorrectly converted to floats.
        # A seed must not accidentally cancel the precision loss across installments.
        exact_multiple = 2**57 + 64 * ledger.rng.randint(1, 100)
        order = ledger.order(2 * exact_multiple + 4)
        ledger.post(order, "capture", exact_multiple + 1)
        ledger.post(order, "capture", exact_multiple + 3)
        return ledger.orders, ledger.postings, ledger.expected(), tuple(ledger.postings)
    if scenario == "wide-volume":
        mixed(ledger, 128)
    elif scenario in {"conflicting-payload", "retry-chain"}:
        mixed(ledger, 7)
    elif scenario in {"merchant-matrix", "shared-sequence", "shuffled-charge"}:
        for index in range(8):
            due = ledger.rng.randint(20, 120)
            order = ledger.order(due)
            merchant = f"merchant-{index % 2}"
            second_merchant = f"merchant-{(index + 1) % 2}"
            ledger.post(order, "capture", due // 2, merchant)
            ledger.post(order, "capture", due - due // 2, second_merchant)
        if scenario == "shared-sequence":
            # Sequence values order retries of one identity, not distinct payments.
            for index, event in enumerate(ledger.postings):
                event["sequence"] = -8 + index // 3
    elif scenario == "signed-balances":
        for due, captured, refunded, fee in ((12, 12, 12, 0), (20, 4, 7, 5), (20, 25, 2, 3)):
            order = ledger.order(due)
            ledger.post(order, "capture", captured)
            ledger.post(order, "refund", refunded)
            if fee:
                ledger.post(order, "fee", fee)
        ledger.order(9)
    elif scenario == "precision-window":
        due = 2**53 + 2 * ledger.rng.randrange(4, 50) + 1
        order = ledger.order(due)
        ledger.post(order, "capture", due)
        ledger.post(order, "capture", 7)
        ledger.post(order, "refund", 3)
        ledger.post(order, "fee", 4)
        ledger.order(1)
    elif scenario == "empty-events":
        ledger.order(ledger.rng.randint(50, 100))
        ledger.order(1)
    elif scenario != "empty-ledger":
        raise ValueError(f"unknown advanced scenario {scenario}")

    if scenario == "shuffled-charge":
        deliveries = ledger.postings[::-1]
    else:
        deliveries = replace_deliveries(ledger, scenario)
    return ledger.orders, deliveries, ledger.expected(), tuple(ledger.postings)


def event_counts(events):
    """Compare all fields of the generated postings without using either grader."""
    return Counter(tuple(sorted(event.items())) for event in events)
