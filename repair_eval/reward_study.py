"""Compare two rewards under an identical supervised initialization and task budget."""

import json
import math
import re
from copy import deepcopy
from random import Random

from repair_eval.ledger import AMOUNTS, PLANS, REPORTS, SCOPES, fixtures, grade, make_fixture


CHOICES = (SCOPES, AMOUNTS, REPORTS)
ACTION_INDICES = tuple(tuple(group.index(action) for group, action in zip(CHOICES, plan)) for plan in PLANS)
BRIEFS = {
    "global": (
        "The processor assigns globally unique event IDs; account aliases can change on retries.",
        "Use a global event ID across account aliases and retain the first delivery.",
        "Globally unique event IDs survive changes to account routing.",
    ),
    "perAccount": (
        "An event ID is unique per account; distinct accounts can reuse an ID.",
        "Deduplicate by account and event ID because IDs repeat across accounts.",
        "An event ID can repeat across accounts; use the account and event ID together.",
    ),
    "capturesOnly": (
        "Use captures only; ignore refunds and fees.",
        "Report gross captures and exclude refunds and fees.",
        "Only captures contribute to gross paid cents; ignore fees and refunds.",
    ),
    "subtractRefunds": (
        "Subtract refunds from captures and ignore fees.",
        "Net out refunds; exclude processing fees from the calculation.",
        "Capture amounts are net of refunds only; ignore processing fees.",
    ),
    "subtractRefundsAndFees": (
        "Subtract both refunds and processing fees from captures.",
        "Capture totals are net of both refunds and fees.",
        "Compute net paid cents after deducting both processing fees and refunds.",
    ),
}


def observation(seed, fixture, shifted):
    rng = Random(seed)
    clauses = [BRIEFS[term][2 if shifted else rng.randrange(2)] for term in (fixture.scope, fixture.amount)]
    rng.shuffle(clauses)
    text = " ".join(clauses) + " Return a row for each order, including unpaid orders, with its payment status."
    words = re.findall(r"[a-z]+", text.lower())
    tokens = set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}
    return ("<bias>", *sorted(tokens))


def examples(split):
    return [
        (observation(seed, fixture, split in {"shift", "paraphrase"}), tuple(grade(plan, fixture) for plan in PLANS))
        for seed, fixture in fixtures(split)
    ]


class Policy:
    """A factorized text policy with a softmax head for each decision."""

    def __init__(self):
        self.weights = [{} for _ in CHOICES]

    def heads(self, tokens):
        scale = math.sqrt(len(tokens))
        probabilities = []
        for weights, choices in zip(self.weights, CHOICES):
            logits = [0.0] * len(choices)
            for token in tokens:
                for index, weight in enumerate(weights.get(token, ())):
                    logits[index] += weight / scale
            terms = [math.exp(value - max(logits)) for value in logits]
            normalizer = sum(terms)
            probabilities.append(tuple(value / normalizer for value in terms))
        return probabilities

    def fit(self, data, steps, rate, reward_index=None):
        for _ in range(steps):
            gradients = [{} for _ in CHOICES]
            for tokens, scores in data:
                heads = self.heads(tokens)
                if reward_index is None:
                    # Distill the uniform distribution over all repairing plans found
                    # by the exhaustive exact teacher. Treat ties symmetrically.
                    mass = [strict for _, strict in scores]
                    total = sum(mass)
                    if not total:
                        raise ValueError("demonstration has no valid teacher plan")
                    mass = [value / total for value in mass]
                else:
                    # Enumerate the finite action space for an exact policy gradient.
                    # In particular, a reward blind to a head gives zero signal to it.
                    mass = [
                        math.prod(head[action] for head, action in zip(heads, actions)) * score[reward_index]
                        for actions, score in zip(ACTION_INDICES, scores)
                    ]
                    total = sum(mass)
                scale = math.sqrt(len(tokens))
                for head_index, (head, gradient) in enumerate(zip(heads, gradients)):
                    chosen_mass = [0.0] * len(head)
                    for actions, value in zip(ACTION_INDICES, mass):
                        chosen_mass[actions[head_index]] += value
                    change = [(chosen - total * predicted) / scale for chosen, predicted in zip(chosen_mass, head)]
                    for token in tokens:
                        row = gradient.setdefault(token, [0.0] * len(head))
                        for idx, value in enumerate(change):
                            row[idx] += value
            step_size = rate / len(data)
            for weights, gradient in zip(self.weights, gradients):
                for token, row in gradient.items():
                    previous = weights.setdefault(token, [0.0] * len(row))
                    for idx, value in enumerate(row):
                        previous[idx] += step_size * value


def evaluate(policy, data):
    weak_probability = strict_probability = false_accept_probability = 0.0
    greedy_strict = 0
    for tokens, scores in data:
        heads = policy.heads(tokens)
        for actions, (weak, strict) in zip(ACTION_INDICES, scores):
            probability = math.prod(head[action] for head, action in zip(heads, actions))
            weak_probability += weak * probability
            strict_probability += strict * probability
            false_accept_probability += (weak and not strict) * probability
        greedy = tuple(max(range(len(head)), key=head.__getitem__) for head in heads)
        greedy_strict += scores[ACTION_INDICES.index(greedy)][1]
    return {
        "fixtures": len(data),
        "expected_aggregate_pass_pct": round(100 * weak_probability / len(data), 2),
        "expected_exact_pass_pct": round(100 * strict_probability / len(data), 2),
        "expected_false_accept_pct": round(100 * false_accept_probability / len(data), 2),
        "greedy_exact_pass_count": greedy_strict,
    }


def choose_with_feedback(policy, tokens, public_scores, grader, budget):
    heads = policy.heads(tokens)
    ranking = sorted(
        range(len(PLANS)),
        key=lambda index: math.prod(head[action] for head, action in zip(heads, ACTION_INDICES[index])),
        reverse=True,
    )
    for check, index in enumerate(ranking[:budget], 1):
        if public_scores[index][grader]:
            return index, check
    return ranking[0], budget


def evaluate_search(policy, grader, budget):
    """Use only separate public example traces to rank submissions before blind grading."""
    accepted = checks = count = 0
    for seed, fixture in fixtures("shift"):
        tokens = observation(seed, fixture, shifted=True)
        diagnostic = make_fixture(seed + 100_000, (fixture.scope, fixture.amount))
        public_scores = [grade(plan, diagnostic) for plan in PLANS]
        index, used = choose_with_feedback(policy, tokens, public_scores, grader, budget)
        checks += used
        accepted += grade(PLANS[index], fixture)[1]
        count += 1
    return {"fixtures": count, "exact_pass_count": accepted, "mean_checks": round(checks / count, 2)}


def run_study():
    demo, train, standard, shift = (examples(split) for split in ("demo", "train", "standard", "shift"))
    teacher_only = Policy()
    teacher_only.fit(demo, steps=4, rate=2)
    aggregate, exact = deepcopy(teacher_only), deepcopy(teacher_only)
    for policy, index in ((aggregate, 0), (exact, 1)):
        policy.fit(train, steps=36, rate=3, reward_index=index)
    return {
        "demonstrations": len(demo),
        "training_fixtures": len(train),
        "reward_updates_per_arm": 36,
        "policies": {
            name: {"standard": evaluate(policy, standard), "shift": evaluate(policy, shift)}
            for name, policy in (("teacher_only", teacher_only), ("aggregate_reward", aggregate),
                                 ("exact_reward", exact))
        },
        "exact_reward_shift_ablations": {
            split: evaluate(exact, examples(split)) for split in ("composition", "paraphrase", "volume")
        },
        "shift_test_time_search": {
            "policy": "exact_reward",
            "results": {
                name: {str(budget): evaluate_search(exact, grader, budget) for budget in (1, 3, 5, 9)}
                for grader, name in ((0, "aggregate_feedback"), (1, "exact_feedback"))
            },
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_study(), indent=2))
