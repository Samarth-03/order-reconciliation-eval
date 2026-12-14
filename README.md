# Payment Ledger Benchmark and Reward Study

A Python benchmark for testing whether coding models can repair a synthetic payment ledger, and whether a grader catches their mistakes. It compares a grand-total check with a grader that checks every order under batch replay. The same submitted patch is scored by both graders.

The package contains **24 repair tasks, four repair families, and 168 evaluation cases**. It builds model-visible task bundles, collects patches, runs candidates in Docker, and produces reports that can be regenerated from saved artifacts.

## Quick start

Use Python 3.8 or later on macOS or Linux. Validation and bundle creation work offline from a checkout.

```sh
python3 -m patch_benchmark list --suite full
python3 -m patch_benchmark validate --suite full
python3 -m patch_benchmark bundle replay-peraccount-refunds-fees runs/example
```

Install the `ledger-benchmark` command with `python3 -m pip install .`. Use the [experiment guide](PATCH_EXPERIMENT.md) to collect patches, run a paired study, verify saved artifacts, or rescore with Docker.

## Benchmark suites

| Suite | Tasks | Public examples | Development cases | Evaluation cases |
| --- | ---: | ---: | ---: | ---: |
| Core | 6 | 6 | 12 | 24 |
| Full | 24 | 42 | 60 | 168 |

The full suite includes the core reconciliation tasks and three focused families below. Each family crosses two event ID scopes with three rules for refunds and fees. Global IDs with both deductions and account-scoped IDs with captures only are held out from development. The full evaluation split contains 112 familiar cases and 56 shifted cases.

| Repair family | Fault in the starter |
| --- | --- |
| Reconciliation | Counts repeated captures and ignores adjustments |
| Replay | Keeps the first arrival instead of the lowest sequence |
| Accounting | Adds refunds and fees to the captured amount |
| Reporting | Drops orders with a zero balance |

Evaluation includes identical installment amounts, account ID collisions, negative balances, conflicting retries, amounts above the exact-integer range of binary floating point, and batches of 64 orders. Both independent reference implementations matched the oracle on all 270 public, development, and evaluation cases. The unchanged starter failed strict grading on at least one evaluation case for every task. [Task spec](patch_benchmark/TASK.md) · [Saved suite validation](results/full-suite-validation.json)

## Offline findings

In the original verifier audit, both graders accepted two correct implementations across all 12 fixtures. The grand-total grader also accepted three of five faulty implementations. The per-order replay grader caught all five. [Original audit output](results/baseline-verifier-audit.json)

The core patch audit shows exactly how those failures arise. In one case, swapping two order balances preserves the expected grand total of 15,557 cents. In another, keeping the first delivery produces a correct original report but overcounts three orders after replay. [Core patch audit](results/patch-verifier-audit.json)

The [reward study](REWARD_STUDY.md) tests a small policy that chooses among 27 predefined plans. Changing the reward from grand-total grading to per-order replay grading reduced the expected false-accept rate on 256 standard holdouts from **7.13% to 1.18%**. Both policies passed **223/256** with their top-ranked plan and **0/128** on the shifted split. Trying up to five plans with feedback on separate public examples gave **128/128** on that shifted split with either feedback grader. [Saved reward-study output](results/baseline-reward-study.json)

These measurements come from independent references, deliberately faulty implementations, and the fixed 27-plan policy study. Real-model patch results are pending. All payment data is synthetic. This is an AI-assisted project.

## Reproduce the saved results

From a checkout, run the standard-library tests and compare each command's output with its saved JSON.

```sh
python3 -m unittest -v
python3 -m repair_eval.audit --seed 100 | diff -u results/baseline-verifier-audit.json -
python3 -m repair_eval.reward_study | diff -u results/baseline-reward-study.json -
python3 -m patch_benchmark.audit | diff -u results/patch-verifier-audit.json -
python3 -m patch_benchmark validate --suite full | diff -u results/full-suite-validation.json -
```

The repository also includes the [original duplicate-payment coding task](repair_eval/TASK.md) and the earlier [CSV answer-grading exercise](benchmark.py). Run `python3 benchmark.py grade examples/hand-written` to score the hand-written responses.
