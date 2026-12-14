# Payment Ledger Benchmark and Reward Study

How often does a grader accept a broken payment repair? The benchmark uses fictional orders and payment events to compare a grand-total grader with a grader that checks each order and replays the batch.

In the original verifier audit, both graders accepted two correct implementations on all 12 fixtures. The grand-total grader also accepted three of five faulty implementations. The per-order replay grader caught all five. A report can keep the grand total correct while assigning payments to the wrong orders, omitting unpaid orders, or giving orders the wrong status. [Saved audit output](results/baseline-verifier-audit.json)

The [reward study](REWARD_STUDY.md) tests a small policy that chooses among 27 predefined plans. On 256 standard holdouts, changing the reward from grand-total grading to per-order replay grading reduced the expected false-accept rate from **7.13% to 1.18%**. Both policies still passed **223/256** cases with their top-ranked plan and **0/128** on the shifted split. Trying up to five plans with feedback on separate public examples gave **128/128** on that shifted split with either feedback grader. [Saved study output](results/baseline-reward-study.json)

## Reproduce the offline results

Use Python 3.8 or later. These commands use the standard library and run offline.

```sh
python3 -m unittest -v
python3 -m repair_eval.audit --seed 100 | diff -u results/baseline-verifier-audit.json -
python3 -m repair_eval.reward_study | diff -u results/baseline-reward-study.json -
python3 -m patch_benchmark.audit | diff -u results/patch-verifier-audit.json -
```

The [original coding task](repair_eval/TASK.md) covers duplicate payment deliveries. The repository also includes an earlier [CSV answer-grading exercise](benchmark.py) and [hand-written responses](examples/hand-written). Run `python3 benchmark.py grade examples/hand-written` to grade those examples.

## Open-ended patch benchmark

The benchmark has six tasks with different event ID scopes and rules for refunds and fees. The 24 evaluation cases include 16 familiar cases and eight cases with rule combinations absent from development. The model receives the contract, broken `starter.py`, and a separate public example. [Task spec](patch_benchmark/TASK.md)

Both reference implementations passed all 24 evaluation cases. Three deliberately faulty implementations also passed the grand-total check on all 24, but the strict grader caught each on at least one case. [Saved patch audit](results/patch-verifier-audit.json)

| Authored implementation | Grand-total passes | Per-order replay passes |
| --- | ---: | ---: |
| Both reference implementations, each | 24/24 | 24/24 |
| Swap amounts between orders | 24/24 | 6/24 |
| Omit zero-balance orders | 24/24 | 3/24 |
| Mark every order paid | 24/24 | 3/24 |
| Keep the first delivery that arrives | 12/24 | 6/24 |
| Unchanged starter | 6/24 | 6/24 |

In `global-captures/evaluation/mixed`, swapping two order totals preserves the expected 15,557 cents. In `global-captures/evaluation/ordered-retries`, first-arrival deduplication produces the correct original report but overcounts three orders after replay. These are authored demonstrations of grading failures. Real-model patch results are pending. [Run protocol and commands](PATCH_EXPERIMENT.md)

This is an AI-assisted project. All payment data is synthetic. The baseline reward study measures a policy in a fixed strategy space.
