# Fix duplicate payments after a batch retry

The reconciliation pipeline adds the same payment twice when an event is delivered more than once. Fix `reconcile` in `starter.py` so each unique payment is counted once.

`orders` maps order IDs to amounts due in integer cents. Each entry in `events` has an `event_id`, `order_id`, and `paid_cents`. Duplicate deliveries with the same event ID have identical data. Two events with different IDs can be separate payments of the same amount. All events reference known orders. Orders have positive amounts due and events have positive amounts paid. Either input can be empty.

Return exactly one row per order with `order_id`, `paid_cents`, and `status`. Report zero paid cents as `unpaid`. Other statuses are `underpaid`, `paid`, or `overpaid` based on the amount due. Row order is immaterial. Replaying a batch or changing event order must yield the same per-order results.
