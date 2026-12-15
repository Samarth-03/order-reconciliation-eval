"""Fixed qualification inputs and selected task manifest."""

import json
from pathlib import Path

from patch_benchmark.challenges import FOCUS_CASES


CATALOG_PATH = Path(__file__).with_name("advanced_tasks.json")

FAULT_STAGES = {
    "event-identity": "identity",
    "installments": "identity",
    "last-delivery": "delivery",
    "batch-replay": "delivery",
    "refunds": "money",
    "fees": "money",
    "integer-cents": "money",
    "status-threshold": "output",
    "zero-balance": "output",
    "order-attribution": "attribution",
    "input-mutation": "inputs",
    "report-schema": "output",
}

# The adjacent-delivery implementation and in-place sort both edit the selector.
INCOMPATIBLE = frozenset(("batch-replay", "input-mutation"))
FOCUS_POOL = {
    fault: (*scenarios, "shuffled-charge") if fault in {"input-mutation", "order-attribution"} else scenarios
    for fault, scenarios in FOCUS_CASES.items()
}


def load_catalog():
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["tasks"]
