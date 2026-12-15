"""Focused fault coverage and multi-fault task definitions."""

FOCUS_CASES = {
    "event-identity": ("identity-reuse", "routing-alias", "delimited-identity", "overlapping-accounts"),
    "installments": ("equal-charges", "same-amount-orders", "one-cent-payments", "separated-installments"),
    "last-delivery": ("conflicting-retry", "reverse-arrival", "whole-retry", "interleaved-retry"),
    "batch-replay": ("interleaved-retry", "whole-retry", "conflicting-retry", "reverse-arrival"),
    "refunds": ("partial-refund", "refund-only", "multiple-refunds", "refund-and-fee"),
    "fees": ("fee-on-capture", "fee-only", "multiple-fees", "fees-across-orders"),
    "integer-cents": ("precision-edge", "large-capture", "large-installments", "precision-adjustments"),
    "status-threshold": ("exact-due", "neighboring-due", "split-due", "zero-and-exact"),
    "zero-balance": ("unfunded-orders", "full-refund", "partial-balance", "zero-and-exact"),
    "order-attribution": ("shared-account", "shared-account-splits", "merchant-fanout", "overlapping-accounts"),
    "input-mutation": ("reverse-arrival", "interleaved-retry", "separated-installments", "whole-retry"),
    "report-schema": ("zero-and-exact", "unfunded-orders", "shared-account", "partial-balance"),
}

COMBINED_TASKS = (
    ("combined-identity-refunds", "global-refunds", ("event-identity", "refunds")),
    ("combined-retry-routing", "peraccount-refunds-fees", ("last-delivery", "order-attribution")),
    ("combined-fees-report", "global-refunds-fees", ("fees", "report-schema")),
    ("combined-precision-mutation", "peraccount-captures", ("integer-cents", "input-mutation")),
)


def focused_cases(faults):
    """Allocate equal focus to both faults on a combined task."""
    per_fault = 4 // len(faults)
    return tuple(name for fault in faults for name in FOCUS_CASES[fault][:per_fault])
