"""Construct logical ledgers, then add noisy deliveries for the full suite."""

from collections import defaultdict
from random import Random


SCENARIOS = {
    "public": ("mixed", "late-delivery"),
    "development": ("mixed", "adjustments", "empty-events", "account-collisions"),
    "evaluation": (
        "equal-installments", "adjustments", "sequence-ties", "late-delivery",
        "account-collisions", "large-integers", "empty-ledger", "volume",
    ),
}


class Ledger:
    def __init__(self, scope, accounting, seed):
        self.scope = scope
        self.accounting = accounting
        self.rng = Random(seed)
        self.orders = {}
        self.postings = []
        self.logical_totals = defaultdict(lambda: defaultdict(int))

    def order(self, due):
        index = len(self.orders)
        order_id = f"order-{self.rng.randrange(1_000_000)}-{index}"
        self.orders[order_id] = due
        return order_id

    def post(self, order, kind, amount, account=None, identity=None):
        sequence = len(self.postings)
        self.logical_totals[order][kind] += amount
        self.postings.append({
            "sequence": sequence,
            "event_id": identity if identity is not None else f"event-{sequence}",
            "account_id": account if account is not None else f"acct-{order}",
            "order_id": order,
            "kind": kind,
            "cents": amount,
        })

    def expected(self):
        rows = []
        for order, due in self.orders.items():
            ledger = self.logical_totals[order]
            cents = ledger["capture"]
            if self.accounting != "capturesOnly":
                cents -= ledger["refund"]
            if self.accounting == "subtractRefundsAndFees":
                cents -= ledger["fee"]
            status = "unpaid"
            if cents:
                status = "underpaid" if cents < due else "overpaid" if cents > due else "paid"
            rows.append({"order_id": order, "paid_cents": cents, "status": status})
        return rows

    def deliveries(self, scenario):
        if scenario in {"empty-ledger", "empty-events", "large-integers", "equal-installments"}:
            return self.postings

        retries = []
        for index, event in enumerate(self.postings):
            if scenario == "sequence-ties" or index % 3 == 0:
                retries.append(dict(event))
            if scenario == "late-delivery" or index % 2 == 0:
                retry = {**event, "sequence": len(self.postings) + index, "cents": event["cents"] + 3}
                if self.scope == "global":
                    retry["account_id"] = f"retry-{event['account_id']}"
                retries.append(retry)

        if scenario == "late-delivery":
            return retries[::-1] + self.postings
        deliveries = self.postings + retries
        self.rng.shuffle(deliveries)
        return deliveries


def mixed(ledger, order_count):
    for index in range(order_count):
        due = ledger.rng.randint(25, 30_000)
        order = ledger.order(due)
        if index % 5 == 0:
            continue
        installment = due // 2
        ledger.post(order, "capture", installment)
        ledger.post(order, "capture", due - installment + (index % 3) * 8)
        if index % 3:
            ledger.post(order, "refund", (index % 9) + 1)
        if index % 2:
            ledger.post(order, "fee", (index % 4) + 1)


def build_scenario(scope, accounting, scenario, seed):
    ledger = Ledger(scope, accounting, seed)
    if scenario == "volume":
        mixed(ledger, 64)
    elif scenario in {"mixed", "late-delivery", "sequence-ties"}:
        mixed(ledger, 5)
    elif scenario == "adjustments":
        full_refund = ledger.order(29)
        ledger.post(full_refund, "capture", 29)
        ledger.post(full_refund, "refund", 29)
        fee_only = ledger.order(65)
        ledger.post(fee_only, "fee", 11)
        refund_only = ledger.order(33)
        ledger.post(refund_only, "refund", 5)
        ledger.order(1)
    elif scenario == "equal-installments":
        order = ledger.order(12)
        for _ in range(4):
            ledger.post(order, "capture", 3)
        underpaid = ledger.order(3)
        ledger.post(underpaid, "capture", 1)
        ledger.order(1)
    elif scenario == "account-collisions":
        first, second = ledger.order(71), ledger.order(92)
        if scope == "perAccount":
            ledger.post(first, "capture", 30, account="acct:west", identity="item")
            ledger.post(first, "capture", 41, account="acct", identity="west:item")
            ledger.post(second, "capture", 92, account="other", identity="item")
        else:
            ledger.post(first, "capture", 71, account="acct:west", identity="first")
            ledger.post(second, "capture", 92, account="acct:west", identity="second")
        ledger.order(50)
    elif scenario == "large-integers":
        order = ledger.order(2**53 + 3)
        ledger.post(order, "capture", 2**53 + 1)
        ledger.post(order, "capture", 2)
        ledger.post(order, "refund", 1)
        ledger.post(order, "fee", 1)
    elif scenario == "empty-events":
        ledger.order(ledger.rng.randint(1, 30_000))
    elif scenario != "empty-ledger":
        raise ValueError(f"unknown scenario {scenario}")
    return ledger.orders, ledger.deliveries(scenario), ledger.expected()
