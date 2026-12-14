def reconcile(orders, events):
    """Return one paid total and status per order in a payment batch."""
    paid_by_order = dict.fromkeys(orders, 0)
    for event in events:
        paid_by_order[event["order_id"]] += event["paid_cents"]

    return [
        {"order_id": order_id, "paid_cents": paid, "status": payment_status(paid, orders[order_id])}
        for order_id, paid in paid_by_order.items()
    ]


def payment_status(paid, due):
    if paid == 0:
        return "unpaid"
    if paid < due:
        return "underpaid"
    if paid > due:
        return "overpaid"
    return "paid"
