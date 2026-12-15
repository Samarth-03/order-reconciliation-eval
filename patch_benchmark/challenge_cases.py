"""Construct targeted scenarios around concrete payment and delivery invariants."""

from patch_benchmark.scenarios import Ledger, mixed


def account_routes(ledger, scenario):
    accounts = {
        "identity-reuse": ("north", "south"),
        "routing-alias": ("north", "north-routed"),
        "delimited-identity": ("acct:west", "acct"),
        "overlapping-accounts": ("merchant", "merchant"),
        "shared-account": ("merchant", "merchant"),
        "shared-account-splits": ("merchant", "merchant"),
        "merchant-fanout": ("merchant", "merchant", "merchant"),
    }[scenario]
    for index, account in enumerate(accounts):
        due = ledger.rng.randint(70, 120)
        order = ledger.order(due)
        event_id = f"payment-{index}"
        if ledger.scope == "perAccount" and len(set(accounts)) > 1:
            event_id = "payment"
            if scenario == "delimited-identity":
                event_id = ("item", "west:item")[index]
        if scenario == "shared-account-splits":
            ledger.post(order, "capture", 12, account)
            due -= 12
        ledger.post(order, "capture", due, account, event_id)
    ledger.order(1)
    return ledger.deliveries(scenario)


def equal_installments(ledger, scenario):
    orders = 3 if scenario == "same-amount-orders" else 2
    amount = 1 if scenario == "one-cent-payments" else ledger.rng.randint(7, 28)
    ids = [ledger.order(3 * amount) for _ in range(orders)]
    order_stream = ids * 3 if scenario == "separated-installments" else [
        order for order in ids for _ in range(3)
    ]
    for order in order_stream:
        ledger.post(order, "capture", amount)
    if scenario == "separated-installments":
        return ledger.postings[::-1]
    return ledger.postings


def delivery_retries(ledger, scenario):
    mixed(ledger, 4)
    original = ledger.postings
    # Alter the payload of later deliveries without changing the underlying postings.
    retries = [
        {**event, "sequence": len(original) + index, "cents": event["cents"] + 5}
        for index, event in enumerate(original)
    ]
    if scenario == "reverse-arrival":
        return retries[::-1] + original[::-1]
    if scenario == "whole-retry":
        return original + retries + original
    if scenario == "interleaved-retry":
        return original[::2] + retries[1::2] + original[1::2] + retries[::2]
    return retries[:2] + original + retries[2:]


ADJUSTMENTS = {
    "partial-refund": (("capture", 5), ("refund", 2)),
    "refund-only": (("refund", 3),),
    "multiple-refunds": (("capture", 6), ("refund", 1), ("refund", 2)),
    "refund-and-fee": (("capture", 6), ("refund", 2), ("fee", 1)),
    "fee-on-capture": (("capture", 5), ("fee", 2)),
    "fee-only": (("fee", 3),),
    "multiple-fees": (("capture", 6), ("fee", 1), ("fee", 2)),
    "fees-across-orders": (("capture", 3), ("fee", 1)),
}


def adjustments(ledger, scenario):
    order_count = 3 if scenario == "fees-across-orders" else 2
    for _ in range(order_count):
        unit = ledger.rng.randint(3, 19)
        order = ledger.order(unit * 5)
        for kind, amount in ADJUSTMENTS[scenario]:
            ledger.post(order, kind, amount * unit)
    ledger.order(1)
    return ledger.deliveries(scenario)


def precision(ledger, scenario):
    exponent = {"precision-edge": 53, "large-capture": 55,
                "large-installments": 57, "precision-adjustments": 59}[scenario]
    gross = 2**exponent + 2 * ledger.rng.randint(2, 60) + 1
    order = ledger.order(gross)
    ledger.post(order, "capture", gross)
    if scenario == "large-installments":
        ledger.post(order, "capture", gross + 2)
    if scenario == "precision-adjustments":
        ledger.post(order, "refund", 7)
        ledger.post(order, "fee", 3)
    return ledger.postings


def status_boundaries(ledger, scenario):
    due = ledger.rng.randint(20, 150)
    if scenario == "neighboring-due":
        amounts = (due - 1, due, due + 1)
    elif scenario == "unfunded-orders":
        amounts = (0, 0, 0)
    elif scenario == "partial-balance":
        amounts = (due // 2, 0)
    else:
        amounts = (due, 0)

    for amount in amounts:
        order = ledger.order(due)
        if scenario == "split-due" and amount:
            ledger.post(order, "capture", 1)
            amount -= 1
        if amount:
            ledger.post(order, "capture", amount)
            if scenario == "full-refund":
                ledger.post(order, "refund", amount)
    return ledger.postings


SCENARIO_BUILDERS = {
    **dict.fromkeys((
        "identity-reuse", "routing-alias", "delimited-identity", "overlapping-accounts",
        "shared-account", "shared-account-splits", "merchant-fanout",
    ), account_routes),
    **dict.fromkeys((
        "equal-charges", "same-amount-orders", "one-cent-payments", "separated-installments",
    ), equal_installments),
    **dict.fromkeys((
        "conflicting-retry", "reverse-arrival", "whole-retry", "interleaved-retry",
    ), delivery_retries),
    **dict.fromkeys(ADJUSTMENTS, adjustments),
    **dict.fromkeys((
        "precision-edge", "large-capture", "large-installments", "precision-adjustments",
    ), precision),
    **dict.fromkeys((
        "exact-due", "neighboring-due", "split-due", "zero-and-exact",
        "unfunded-orders", "full-refund", "partial-balance",
    ), status_boundaries),
}


def build_challenge(scope, accounting, scenario, seed, *, canonical=False):
    ledger = Ledger(scope, accounting, seed)
    deliveries = SCENARIO_BUILDERS[scenario](ledger, scenario)
    result = ledger.orders, deliveries, ledger.expected()
    return (*result, tuple(ledger.postings)) if canonical else result
