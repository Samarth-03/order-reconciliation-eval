"""Assemble exactly the files the model sees."""

import hashlib
import json
from pathlib import Path

from patch_benchmark.challenge_starters import challenge_starter
from patch_benchmark.fixtures import ACCOUNTING, SCOPES, TASKS, cases
from patch_benchmark.starters import focused_starter


PACKAGE = Path(__file__).parent


def bundle(task_id):
    task = TASKS[task_id]
    contract = f"\n## Contract for this task\n\n{SCOPES[task.scope]} {ACCOUNTING[task.accounting][1]}\n"
    if task.advanced_focus:
        contract += (
            "\nLater retries can also carry conflicting order IDs or event kinds. Use all fields "
            "from the earliest record for that identity. Distinct payments can have the same "
            "sequence number. The input order must remain unchanged.\n"
        )
    public_examples = [
        {"case_id": case.id, **case.inputs(), "expected": case.expected}
        for case in cases("public", task_id)
    ]
    starter = (PACKAGE / "starter.py").read_text(encoding="utf-8")
    if task.faults:
        starter = challenge_starter(task, task.faults)
    elif task.family != "reconciliation":
        starter = focused_starter(task)
    return {
        "TASK.md": (PACKAGE / "TASK.md").read_text(encoding="utf-8") + contract,
        "starter.py": starter,
        "examples.json": json.dumps(public_examples, indent=2) + "\n",
    }


def write_bundle(task_id, path):
    path.mkdir(parents=True, exist_ok=False)
    for name, content in bundle(task_id).items():
        (path / name).write_text(content, encoding="utf-8")


def case_data(case):
    return {
        "id": case.id, "seed": case.seed, "original": case.inputs(),
        "replay": case.inputs(replay=True), "expected": case.expected,
        **({"probes": case.probes(), "canonical": case.canonical} if case.canonical is not None else {}),
    }


def task_digest(task_id):
    data = {
        "bundle": bundle(task_id),
        "evaluation": [case_data(case) for case in cases("evaluation", task_id)],
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()
