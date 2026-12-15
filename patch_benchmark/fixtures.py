"""Deterministic splits and an oracle built before transport noise is added."""

from dataclasses import dataclass
from random import Random

from repair_eval.ledger import CONTRACTS, HELD_OUT
from patch_benchmark.advanced_cases import STRESS_CASES, build_advanced_case
from patch_benchmark.advanced_catalog import load_catalog
from patch_benchmark.challenge_cases import build_challenge
from patch_benchmark.challenges import COMBINED_TASKS, FOCUS_CASES, focused_cases
from patch_benchmark.scenarios import SCENARIOS as V1_SCENARIOS, build_scenario


@dataclass(frozen=True)
class Task:
    id: str
    scope: str
    accounting: str
    family: str = "reconciliation"
    faults: tuple = ()
    advanced_focus: tuple = ()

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
    canonical: tuple = None

    def inputs(self, replay=False):
        events = self.events[::-1] + self.events if replay else self.events
        return {"orders": self.orders, "events": events}

    def probes(self):
        if self.canonical is None:
            return {}
        return {
            "reordered": {"orders": self.orders, "events": self.events[::-1]},
            "interleaved_retry": {
                "orders": self.orders,
                "events": self.events[::2] + self.events[::-1] + self.events[1::2],
            },
        }


ACCOUNTING = {
    "capturesOnly": ("captures", "Ignore refunds and fees."),
    "subtractRefunds": ("refunds", "Subtract refunds and ignore fees."),
    "subtractRefundsAndFees": ("refunds-fees", "Subtract both refunds and fees."),
}
SCOPES = {"global": "Global event IDs.", "perAccount": "Account-scoped event IDs."}
CORE_TASKS = {
    f"{scope.lower()}-{ACCOUNTING[accounting][0]}": Task(
        f"{scope.lower()}-{ACCOUNTING[accounting][0]}", scope, accounting
    )
    for scope, accounting in CONTRACTS
}
V1_TASKS = {
    **CORE_TASKS,
    **{
        f"{family}-{task.id}": Task(f"{family}-{task.id}", task.scope, task.accounting, family)
        for family in ("replay", "accounting", "reporting")
        for task in CORE_TASKS.values()
    },
}
V2_TASKS = {
    **V1_TASKS,
    **{
        f"{fault}-{task.id}": Task(f"{fault}-{task.id}", task.scope, task.accounting, fault, (fault,))
        for fault in FOCUS_CASES
        for task in CORE_TASKS.values()
    },
    **{
        f"{name}-{contract}": Task(
            f"{name}-{contract}", CORE_TASKS[contract].scope, CORE_TASKS[contract].accounting,
            "combined", faults,
        )
        for name, contract, faults in COMBINED_TASKS
    },
}
ADVANCED_TASKS = {
    entry["id"]: Task(
        entry["id"], CORE_TASKS[entry["contract"]].scope, CORE_TASKS[entry["contract"]].accounting,
        entry["family"], tuple(entry["faults"]),
        tuple((fault, tuple(names)) for fault, names in entry["focus"].items()),
    )
    for entry in load_catalog()
}
TASKS = {**V2_TASKS, **ADVANCED_TASKS}
SUITES = {
    "core": tuple(CORE_TASKS), "v1": tuple(V1_TASKS),
    "v2": tuple(V2_TASKS), "full": tuple(ADVANCED_TASKS),
}
TASK_INDEX = {task_id: index for index, task_id in enumerate(TASKS)}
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


def cases(split, task_id=None, suite="core"):
    selected = (task_id,) if task_id is not None else SUITES[suite]
    for task_id in selected:
        task = TASKS[task_id]
        if split == "development" and task.cohort == "shifted":
            continue
        index = TASK_INDEX[task_id]
        if task.advanced_focus:
            for offset, scenario in enumerate(advanced_scenarios(task, split)):
                seed = SEED_START[split] * 100 + index * 100 + offset
                orders, events, expected, canonical = build_advanced_case(task.scope, task.accounting, scenario, seed)
                yield Case(f"{task.id}/{split}/{scenario}", task.id, split, seed, orders, events, expected, canonical)
        elif task_id in CORE_TASKS:
            for offset, scenario in enumerate(SCENARIOS[split]):
                seed = SEED_START[split] + index * 100 + offset
                yield make_case(task, split, scenario, seed)
        else:
            for offset, scenario in enumerate(task_scenarios(task, split)):
                seed = SEED_START[split] * 10 + index * 100 + offset
                focus = task.faults and scenario in focused_cases(task.faults)
                builder = build_challenge if focus else build_scenario
                orders, events, expected = builder(task.scope, task.accounting, scenario, seed)
                yield Case(
                    f"{task.id}/{split}/{scenario}", task.id, split, seed, orders, events, expected,
                )


def task_scenarios(task, split):
    if not task.faults:
        return V1_SCENARIOS[split]
    focus = focused_cases(task.faults)
    return {
        "public": ("mixed", focus[0]),
        "development": ("mixed", "empty-events", *focus[:2]),
        "evaluation": (*V1_SCENARIOS["evaluation"], *focus),
    }[split]


def advanced_scenarios(task, split):
    focus = tuple(scenario for _, scenarios in task.advanced_focus for scenario in scenarios)
    return {
        "public": ("merchant-matrix", "signed-balances"),
        "development": ("retry-chain", "empty-events", *focus[:3]),
        "evaluation": (*STRESS_CASES, *focus),
    }[split]
