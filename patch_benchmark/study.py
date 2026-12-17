"""Define the call order for paired and controlled repair studies."""

from hashlib import sha256

from patch_benchmark.fixtures import SUITES, TASKS


INITIAL = "one_shot"
FEEDBACK = "after_public_feedback"
NO_FEEDBACK = "revision_without_feedback"
CONTROLLED_PROTOCOL = "matched-revisions-v1"
ARM_ORDER = (INITIAL, FEEDBACK, NO_FEEDBACK)


def controlled_orders(suite):
    """Balance which revision is called first within each full-suite cohort."""
    orders = {}
    for cohort in ("familiar", "shifted"):
        task_ids = (task_id for task_id in SUITES[suite] if TASKS[task_id].cohort == cohort)
        ranked = sorted(task_ids, key=lambda task_id: sha256(f"{CONTROLLED_PROTOCOL}:{task_id}".encode()).digest())
        for index, task_id in enumerate(ranked):
            revisions = (FEEDBACK, NO_FEEDBACK) if index % 2 == 0 else (NO_FEEDBACK, FEEDBACK)
            orders[task_id] = [INITIAL, *revisions]
    return orders


def attempt_order(manifest, task_id):
    return manifest["tasks"][task_id].get("attempt_order", ARM_ORDER[:manifest["attempts_per_task"]])
