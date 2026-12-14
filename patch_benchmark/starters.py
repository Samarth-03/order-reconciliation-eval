"""Generate standalone starter modules for the three focused repair families."""

CONFIGURATION = """\
EVENT_ID_SCOPE = {scope!r}
ACCOUNTING_RULE = {accounting!r}
"""

KEEP_EARLIEST = """\
def select_deliveries(events):
    selected = {{}}
    for event in events:
        identity = event_identity(event)
        previous = selected.get(identity)
        if previous is None or event["sequence"] < previous["sequence"]:
            selected[identity] = event
    return selected.values()
"""

KEEP_FIRST_ARRIVAL = """\
def select_deliveries(events):
    selected = {{}}
    for event in events:
        selected.setdefault(event_identity(event), event)
    return selected.values()
"""

RECONCILIATION = """\
def event_identity(event):
    if EVENT_ID_SCOPE == "perAccount":
        return event["account_id"], event["event_id"]
    return event["event_id"]


def reconcile(orders, events):
    totals = dict.fromkeys(orders, 0)
    for event in select_deliveries(events):
        totals[event["order_id"]] += payment_delta(event)

    return [
        {{"order_id": order, "paid_cents": cents, "status": payment_status(cents, orders[order])}}
        for order, cents in totals.items(){report_filter}
    ]


def payment_status(cents, due):
    if cents == 0:
        return "unpaid"
    if cents < due:
        return "underpaid"
    if cents == due:
        return "paid"
    return "overpaid"
"""

SIGNED_DELTA = """\
def payment_delta(event):
    kind = event["kind"]
    if kind == "capture":
        return event["cents"]
    if kind == "refund" and ACCOUNTING_RULE != "capturesOnly":
        return -event["cents"]
    if kind == "fee" and ACCOUNTING_RULE == "subtractRefundsAndFees":
        return -event["cents"]
    return 0
"""

UNSIGNED_DELTA = """\
def payment_delta(event):
    return event["cents"]
"""


def focused_starter(task):
    selection = KEEP_FIRST_ARRIVAL if task.family == "replay" else KEEP_EARLIEST
    delta = UNSIGNED_DELTA if task.family == "accounting" else SIGNED_DELTA
    report_filter = " if cents != 0" if task.family == "reporting" else ""
    return "\n\n".join((
        CONFIGURATION.format(scope=task.scope, accounting=task.accounting).rstrip(),
        selection.format().rstrip(),
        RECONCILIATION.format(report_filter=report_filter).rstrip(),
        delta.rstrip(),
    )) + "\n"
