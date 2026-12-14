# Repair a payment reconciliation batch

Fix `reconcile(orders, events)` in `starter.py` for the event ID scope and accounting rule supplied with this task. Keep the function signature. Submit a unified diff for `starter.py` using only the Python standard library.

- `orders` maps unique order IDs to positive integer amounts due in cents. Each event has a string `event_id`, `account_id`, and `order_id`, an integer `sequence`, a `kind` of `capture`, `refund`, or `fee`, and positive integer `cents`. All events refer to known orders. Orders and events may be empty.
- For global IDs, an event's identity is its `event_id`. A later delivery may have a different routing account. For account-scoped IDs, identity is the pair `(account_id, event_id)`. Two accounts may have independent events with the same ID, even for the same order.
- Keep the event with the smallest sequence for each identity. The incoming list can be in any order. Later deliveries of the same identity can differ in amount. Entries tied on sequence within an identity have identical fields. A batch retry can repeat the entire event list.
- Captures add to the amount for their order. Refunds and fees subtract only when the supplied accounting rule says to subtract them. Keep signed totals in integer cents, including negative balances.
- Return a list with exactly one row per order. Each row has exactly `order_id`, `paid_cents`, and `status`. A zero balance is `unpaid`. Any other balance below the amount due is `underpaid`. An equal balance is `paid`, and a greater balance is `overpaid`. Row order is immaterial.
- The same per-order results must hold after reordering deliveries or replaying the full batch. Leave inputs unchanged.
