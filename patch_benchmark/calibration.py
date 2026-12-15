"""Select multi-stage tasks by running authored faults on separate qualification fixtures."""

from collections import Counter
from dataclasses import replace
from itertools import combinations
import json

from patch_benchmark.advanced_cases import STRESS_CASES, build_advanced_case
from patch_benchmark.advanced_catalog import FAULT_STAGES, FOCUS_POOL, INCOMPATIBLE
from patch_benchmark.challenge_starters import challenge_starter
from patch_benchmark.fixtures import CORE_TASKS, Case
from patch_benchmark.grading import grade_case
from patch_benchmark.validation import authored_runner


FOCUS_PER_FAULT = 3
MIN_STRESS_FAILURES = 4


def qualification_cases(task, seed_base):
    names = list(STRESS_CASES)
    names.extend(name for pool in FOCUS_POOL.values() for name in pool)
    return {
        name: Case(
            f"{task.id}/qualification/{name}", task.id, "qualification", seed_base + index,
            *build_advanced_case(task.scope, task.accounting, name, seed_base + index),
        )
        for index, name in enumerate(dict.fromkeys(names))
    }


def allocate_focus(faults, witnesses):
    options = {
        fault: [name for name in FOCUS_POOL[fault] if name in witnesses[fault]]
        for fault in faults
    }

    def assign(remaining, used):
        if not remaining:
            return {}
        fault, *rest = remaining
        choices = sorted(
            (name for name in options[fault] if name not in used),
            key=lambda name: (sum(name in witnesses[other] for other in faults if other != fault), name),
        )
        for selected in combinations(choices, FOCUS_PER_FAULT):
            result = assign(rest, used | set(selected))
            if result is not None:
                return {fault: selected, **result}
        return None

    return assign(sorted(faults, key=lambda fault: (len(options[fault]), fault)), set())


def rank_candidates(witnesses):
    candidates, checked = [], 0
    for faults in combinations(FAULT_STAGES, 3):
        stages = tuple(sorted({FAULT_STAGES[fault] for fault in faults}))
        if len(stages) != 3 or INCOMPATIBLE <= set(faults):
            continue
        checked += 1
        focus = allocate_focus(faults, witnesses)
        if focus is None:
            continue
        isolated = sum(
            all(name not in witnesses[other] for other in faults if other != fault)
            for fault, names in focus.items() for name in names
        )
        breadth = min(len(witnesses[fault]) for fault in faults)
        candidates.append((faults, stages, focus, isolated, breadth))
    return checked, candidates


def select_contract(task, seed_base, count):
    task = replace(task, family="qualification")
    fixtures = qualification_cases(task, seed_base)
    baseline = authored_runner(challenge_starter(task, ()))
    if any(not grade_case(baseline, case)["strict_pass"] for case in fixtures.values()):
        raise ValueError(f"Correct implementation fails qualification for {task.id}")

    witnesses = {}
    for fault in FAULT_STAGES:
        faulty = authored_runner(challenge_starter(task, (fault,)))
        witnesses[fault] = {
            name for name, case in fixtures.items() if not grade_case(faulty, case)["strict_pass"]
        }

    checked, candidates = rank_candidates(witnesses)
    qualified = len(candidates)
    selected, rejected = [], 0
    stage_usage, fault_usage = Counter(), Counter()
    while len(selected) < count:
        if not candidates:
            raise ValueError(f"Too few qualified combinations for {task.id}")
        candidate = min(candidates, key=lambda item: (
            stage_usage[item[1]],
            sum(fault_usage[fault] for fault in item[0]),
            -item[3], -item[4], item[0],
        ))
        candidates.remove(candidate)
        faults, stages, focus, isolated, breadth = candidate
        starter = authored_runner(challenge_starter(task, faults))
        stress_failures = sum(not grade_case(starter, fixtures[name])["strict_pass"] for name in STRESS_CASES)
        if stress_failures < MIN_STRESS_FAILURES:
            rejected += 1
            continue
        selected.append({
            "id": f"advanced-{task.id}-{len(selected) + 1:02}",
            "contract": task.id,
            "family": "+".join(stages),
            "faults": list(faults),
            "focus": {fault: list(focus[fault]) for fault in faults},
            "qualification": {
                "isolated_focus_cases": isolated, "minimum_witnesses_per_fault": breadth,
                "combined_stress_failures": stress_failures,
            },
        })
        stage_usage[stages] += 1
        fault_usage.update(faults)
    return selected, {
        "considered": checked,
        "qualified_for_ranking": qualified,
        "rejected_on_combined_stress": rejected,
        "selected": len(selected),
    }


def calibrate():
    tasks, contracts = [], {}
    for index, task in enumerate(CORE_TASKS.values()):
        count = 16 if task.cohort == "shifted" else 17
        selected, summary = select_contract(task, 70_000_000 + index * 1_000, count)
        tasks.extend(selected)
        contracts[task.id] = summary
    return {
        "protocol": 1,
        "qualification_seed_start": 70_000_000,
        "selection": {
            "distinct_fault_stages": 3,
            "focused_cases_per_fault": FOCUS_PER_FAULT,
            "minimum_combined_stress_failures": MIN_STRESS_FAILURES,
        },
        "contracts": contracts,
        "tasks": tasks,
    }


if __name__ == "__main__":
    print(json.dumps(calibrate(), indent=2))
