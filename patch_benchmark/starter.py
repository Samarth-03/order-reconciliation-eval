"""Starter implementation provided to the model."""


def reconcile(orders, events):
    """Return the paid amount and status for each order in this batch."""
    totals = dict.fromkeys(orders, 0)
    for event in events:
        if event["kind"] == "capture":
            totals[event["order_id"]] += event["cents"]

    return [
        {
            "order_id": order_id,
            "paid_cents": paid,
            "status": payment_status(paid, orders[order_id]),
        }
        for order_id, paid in totals.items()
    ]


def payment_status(paid, due):
    if paid == 0:
        return "unpaid"
    if paid < due:
        return "underpaid"
    if paid > due:
        return "overpaid"
    return "paid"
