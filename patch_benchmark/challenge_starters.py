"""Introduce deliberate faults into a working, standalone ledger starter."""

from patch_benchmark.starters import KEEP_EARLIEST, focused_starter


STARTER_EDITS = {
    "event-identity": (
        '    if EVENT_ID_SCOPE == "perAccount":',
        '    if EVENT_ID_SCOPE != "perAccount":',
    ),
    "installments": (
        '''    if EVENT_ID_SCOPE == "perAccount":
        return event["account_id"], event["event_id"]
    return event["event_id"]''',
        '    return event["order_id"], event["kind"], event["cents"]',
    ),
    "last-delivery": (
        'event["sequence"] < previous["sequence"]',
        'event["sequence"] > previous["sequence"]',
    ),
    "batch-replay": (
        KEEP_EARLIEST.format().rstrip(),
        '''def select_deliveries(events):
    selected = []
    last_identity = None
    for event in events:
        identity = event_identity(event)
        if identity != last_identity:
            selected.append(event)
        last_identity = identity
    return selected''',
    ),
    "refunds": (
        'kind == "refund" and ACCOUNTING_RULE != "capturesOnly"',
        'kind == "refund" and ACCOUNTING_RULE == "capturesOnly"',
    ),
    "fees": (
        'kind == "fee" and ACCOUNTING_RULE == "subtractRefundsAndFees"',
        'kind == "fee" and ACCOUNTING_RULE != "subtractRefundsAndFees"',
    ),
    "integer-cents": (
        '        return event["cents"]',
        '        return int(float(event["cents"]))',
    ),
    "status-threshold": (
        '    if cents < due:',
        '    if cents <= due:',
    ),
    "zero-balance": (
        '    if cents == 0:\n        return "unpaid"',
        '    if cents == 0:\n        return "underpaid"',
    ),
    "order-attribution": (
        '''    for event in select_deliveries(events):
        totals[event["order_id"]] += payment_delta(event)''',
        '''    account_orders = {}
    for event in select_deliveries(events):
        order = account_orders.setdefault(event["account_id"], event["order_id"])
        totals[order] += payment_delta(event)''',
    ),
    "input-mutation": (
        'def select_deliveries(events):\n    selected = {}',
        'def select_deliveries(events):\n    events.sort(key=lambda event: event["sequence"])\n    selected = {}',
    ),
    "report-schema": (
        '"paid_cents": cents, "status": payment_status(cents, orders[order])',
        '"paid_cents": cents, "status": payment_status(cents, orders[order]), "due_cents": orders[order]',
    ),
}


def challenge_starter(task, faults):
    source = focused_starter(task)
    for fault in faults:
        correct, broken = STARTER_EDITS[fault]
        if source.count(correct) != 1:
            raise ValueError(f"Starter edit for {fault} must match one section of {task.id}")
        source = source.replace(correct, broken, 1)
    return source
