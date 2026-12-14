from dataclasses import dataclass
from itertools import product
from random import Random


SCOPES = ("global", "perAccount", "noDeduplication")
AMOUNTS = ("capturesOnly", "subtractRefunds", "subtractRefundsAndFees")
REPORTS = ("allOrders", "omitUnpaid", "aggregateOnly")
PLANS = tuple(product(SCOPES, AMOUNTS, REPORTS))
CONTRACTS = tuple(product(SCOPES[:2], AMOUNTS))
HELD_OUT = {("global", "subtractRefundsAndFees"), ("perAccount", "capturesOnly")}


@dataclass(frozen=True)
class Event:
    sequence: int
    key: str
    account: str
    order: str
    kind: str
    cents: int


@dataclass(frozen=True)
class Fixture:
    scope: str
    amount: str
    due: dict
    events: tuple
    expected: dict


def make_fixture(seed, contract, shifted=False):
    """Generate the oracle ledger first, then encode it as noisy transport events."""
    rng = Random(seed)
    scope, amount = contract
    due, expected, events = {}, {}, []
    order_count = rng.randint(8, 12) if shifted else rng.randint(3, 5)
    for i in range(order_count):
        account = f"acct-{i}"
        order = f"order-{rng.randrange(1_000_000)}-{i}"
        due[order] = rng.randint(80, 20_000 if shifted else 800)
        if i == order_count - 1:
            expected[order] = (0, "unpaid")
            continue
        refund = rng.randint(5, 25)
        fee = rng.randint(1, 4)
        offset = (refund if amount != "capturesOnly" else 0) + (
            fee if amount == "subtractRefundsAndFees" else 0
        )
        category = i % 3
        target = due[order] + (-17, 0, 21)[category]
        expected[order] = (target, ("underpaid", "paid", "overpaid")[category])
        capture = target + offset
        parts = (("capture", capture // 2), ("capture", capture - capture // 2),
                 ("refund", refund), ("fee", fee))
        for j, (kind, cents) in enumerate(parts):
            # Account-scoped IDs intentionally recur across accounts. Globally scoped
            # IDs can be redelivered through a different account's routing alias.
            key = f"event-{i}-{j}" if scope == "global" else f"event-{j}"
            original = Event(i * 4 + j, key, account, order, kind, cents)
            events.append(original)
            if j == 0 or (shifted and rng.random() < 0.65):
                alias = f"alias-{account}" if scope == "global" else account
                events.append(Event(order_count * 4 + original.sequence, key, alias, order, kind, cents))
    rng.shuffle(events)
    return Fixture(scope, amount, due, tuple(events), expected)


def run_plan(plan, due, events):
    scope, amount, report = plan
    if scope != "noDeduplication":
        first = {}
        for event in events:
            key = event.key if scope == "global" else (event.account, event.key)
            previous = first.get(key)
            if previous is None or event.sequence < previous.sequence:
                first[key] = event
        events = first.values()

    totals = dict.fromkeys(due, 0)
    for event in events:
        if event.kind == "capture":
            totals[event.order] += event.cents
        elif (event.kind == "refund" and amount != "capturesOnly") or (
            event.kind == "fee" and amount == "subtractRefundsAndFees"
        ):
            totals[event.order] -= event.cents

    if report == "aggregateOnly":
        return {"aggregate": (sum(totals.values()), "aggregate")}
    output = {}
    for order, cents in totals.items():
        if cents == 0 and report == "omitUnpaid":
            continue
        if cents == 0:
            status = "unpaid"
        elif cents < due[order]:
            status = "underpaid"
        else:
            status = "paid" if cents == due[order] else "overpaid"
        output[order] = (cents, status)
    return output


def grade(plan, fixture):
    output = run_plan(plan, fixture.due, fixture.events)
    weak = sum(row[0] for row in output.values()) == sum(row[0] for row in fixture.expected.values())
    # A retry repeats the entire shuffled input in a different order.
    strict = output == fixture.expected and run_plan(
        plan, fixture.due, fixture.events[::-1] + fixture.events
    ) == fixture.expected
    return weak, strict


def fixtures(split):
    """Separate demonstration, training, and evaluation seeds and test compositions."""
    start, count = {
        "demo": (100, 4), "train": (10_000, 32), "standard": (20_000, 64),
        "shift": (30_000, 64), "composition": (30_000, 64),
        "paraphrase": (20_000, 64), "volume": (20_000, 64),
    }[split]
    for contract_index, contract in enumerate(CONTRACTS):
        if (split in {"shift", "composition"}) != (contract in HELD_OUT):
            continue
        for i in range(count):
            seed = start + contract_index * 1000 + i
            yield seed, make_fixture(seed, contract, shifted=split in {"shift", "volume"})
