"""Deterministic splits and an oracle built before transport noise is added."""

from dataclasses import dataclass
from random import Random

from repair_eval.ledger import CONTRACTS, HELD_OUT


@dataclass(frozen=True)
class Task:
    id: str
    scope: str
    accounting: str

    @property
    def cohort(self):
        return "shifted" if (self.scope, self.accounting) in HELD_OUT else "familiar"


@dataclass(frozen=True)
class Case:
    id: str
    task_id: str
    split: str
    seed: int
    orders: dict
    events: list
    expected: list

    def inputs(self, replay=False):
        events = self.events[::-1] + self.events if replay else self.events
        return {"orders": self.orders, "events": events}


ACCOUNTING = {
    "capturesOnly": ("captures", "Ignore refunds and fees."),
    "subtractRefunds": ("refunds", "Subtract refunds and ignore fees."),
    "subtractRefundsAndFees": ("refunds-fees", "Subtract both refunds and fees."),
}
SCOPES = {"global": "Global event IDs.", "perAccount": "Account-scoped event IDs."}
TASKS = {
    f"{scope.lower()}-{ACCOUNTING[accounting][0]}": Task(
        f"{scope.lower()}-{ACCOUNTING[accounting][0]}", scope, accounting
    )
    for scope, accounting in CONTRACTS
}
SCENARIOS = {
    "public": ("mixed",),
    "development": ("mixed", "credits", "empty-events"),
    "evaluation": ("mixed", "credits", "ordered-retries", "edge"),
}
SEED_START = {"public": 100_000, "development": 200_000, "evaluation": 300_000}


def make_case(task, split, scenario, seed):
    rng = Random(seed)
    orders, expected, canonical = {}, [], []
    for index, category in enumerate(("paid", "underpaid", "overpaid", "unpaid", "credit")):
        if scenario == "edge" and task.scope == "global":
            break
        order_id = f"order-{rng.randrange(1_000_000)}-{index}"
        account_id = f"account-{index}"
        due = rng.randint(100, 10_000)
        orders[order_id] = due
        refund = rng.randint(12, 40)
        fee = rng.randint(1, 9)
        deductions = {
            "capturesOnly": 0,
            "subtractRefunds": refund,
            "subtractRefundsAndFees": refund + fee,
        }[task.accounting]

        if scenario in {"empty-events", "edge"} or category == "unpaid":
            net, status, parts = 0, "unpaid", []
        elif category == "credit":
            net, status = (-deductions, "underpaid") if deductions else (0, "unpaid")
            parts = [("refund", refund), ("fee", fee)]
        elif scenario == "credits" and category == "paid":
            # Zero net despite actual deliveries, including a full refund where applicable.
            net = 0 if deductions else due
            status = "unpaid" if deductions else "paid"
            parts = [("capture", net + deductions), ("refund", refund), ("fee", fee)]
        else:
            net = due + {"paid": 0, "underpaid": -19, "overpaid": 23}[category]
            status = category
            gross = net + deductions
            first = gross // 2
            parts = [
                ("capture", first), ("capture", gross - first),
                ("refund", refund), ("fee", fee),
            ]

        expected.append({"order_id": order_id, "paid_cents": net, "status": status})
        for part, (kind, cents) in enumerate(parts):
            event_id = f"{index}:{part}" if task.scope == "global" else str(part)
            event_account = account_id
            if task.scope == "perAccount" and kind == "capture" and part == 1:
                # Two accounts can use the same event ID while paying the same order.
                event_id, event_account = "0", f"secondary-{account_id}"
            canonical.append({
                "sequence": index * 10 + part,
                "event_id": event_id,
                "account_id": event_account,
                "order_id": order_id,
                "kind": kind,
                "cents": cents,
            })

    deliveries = []
    for index, event in enumerate(canonical):
        if event["kind"] == "capture" or (scenario == "credits" and index % 2 == 0):
            duplicate = {
                **event, "sequence": event["sequence"] + 100,
                "cents": event["cents"] + 7,
            }
            if task.scope == "global":
                duplicate["account_id"] = f"retry-{event['account_id']}"
            deliveries.append(duplicate)
        if scenario == "credits" and index % 3 == 0:
            deliveries.append(dict(event))

    if scenario == "ordered-retries":
        rng.shuffle(canonical)
        rng.shuffle(deliveries)
        events = canonical + deliveries
    else:
        events = canonical + deliveries
        rng.shuffle(events)
    return Case(f"{task.id}/{split}/{scenario}", task.id, split, seed, orders, events, expected)


def cases(split, task_id=None):
    for index, task in enumerate(TASKS.values()):
        if task_id is not None and task_id != task.id:
            continue
        if split == "development" and task.cohort == "shifted":
            continue
        for offset, scenario in enumerate(SCENARIOS[split]):
            seed = SEED_START[split] + index * 100 + offset
            yield make_case(task, split, scenario, seed)
