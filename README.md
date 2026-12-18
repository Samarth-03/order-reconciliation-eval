# Payment Ledger Benchmark and Reward Study

A Python benchmark for testing whether coding models can repair a synthetic payment ledger, and whether a grader catches their mistakes. It compares a grand-total check with a grader that checks every order under batch replay. The same submitted patch is scored by both graders.

The package contains **100 three-fault repair tasks and 1,800 evaluation cases**. It builds model-visible task bundles, collects patches, runs candidates in Docker, and produces reports that can be regenerated from saved artifacts.

## Live model results

In a 200-call study with `gpt-6-luna` via Codex CLI, **56 of 100 tasks passed strict grading on the first submission and 81 passed after one revision with public feedback**. A task passed only when the same patch passed all 18 held-out cases. On the initial patches, the strict grader rejected **7 of the 1,079 cases** the totals-only grader accepted. One patch got the grand total right while marking an underpaid order as paid. [Run evidence and reproduction commands](results/live-model-study/README.md) · [Experiment design](PATCH_EXPERIMENT.md#completed-100-task-study)

A separate 300-call controlled study used full-source replies and compared two revisions of each initial repair. The first attempt and both revisions passed **98/100** strict tasks. Feedback rescued two repairs and lost two passes in the matched comparison. [Controlled study results](CONTROLLED_EXPERIMENT.md#results)

## Quick start

Use Python 3.8 or later on macOS or Linux. Validation and bundle creation work offline from a checkout.

```sh
python3 -m patch_benchmark list --suite full
python3 -m patch_benchmark validate --suite full
python3 -m patch_benchmark bundle advanced-global-refunds-fees-01 runs/example
```

Install the `ledger-benchmark` command with `python3 -m pip install .`. The [project guide](info.md) walks through the implementation and experiments. The [experiment guide](PATCH_EXPERIMENT.md) covers collection, evidence verification, and Docker rescoring.

## Benchmark suites

| Suite | Tasks | Public examples | Development cases | Evaluation cases |
| --- | ---: | ---: | ---: | ---: |
| Core | 6 | 6 | 12 | 24 |
| V1 | 24 | 42 | 60 | 168 |
| V2 | 100 | 194 | 260 | 1,080 |
| Full, advanced | 100 | 200 | 340 | 1,800 |

The original 100 tasks remain available as V2 with their fingerprints and verdicts preserved. The full suite uses 100 qualified tasks that each combine **three faults in three different repair stages**, such as event identity, retry selection, accounting, attribution, output, and input preservation. Advanced cases include retries that change the order or event kind, shared sequence numbers across independent events, exact large integers, and batches with 128 orders.

The [qualification loop](patch_benchmark/calibration.py) considered 810 compatible combinations. It built and tested each fault separately on a pool with seeds outside all published splits. A task qualifies for ranking only when each fault has three separate witnesses. Ranking balances stage and fault coverage, then favors combinations with more isolated witnesses and greater coverage. The final 100 tasks also clear a combined-starter stress check. Every fault has three separate held-out witnesses, and a known repair passes all 18 evaluation cases for its task. These are measures of authored defect coverage. Model difficulty is measured in a live run. [Selected task catalog](patch_benchmark/advanced_tasks.json) · [Full-suite validation](results/full-suite-validation.json)

The full evaluation split has 1,224 familiar cases and 576 shifted cases. Strict grading checks the original batch, a reorder, a full replay, and an interleaved retry on every advanced case.

### Verifier audit

The audit independently verifies input shape, sequence ties, earliest-delivery identity, order attribution, signed integer amounts, report status, and all delivery variants. It compares both grader decisions for all 1,800 evaluation cases under an authored repair and an unchanged starter. A separate suite of known verdicts exercises missing and misattributed orders, invalid amounts and row shapes, errors, timeouts, and failures that occur only under retry. Worker protocol checks exercise real Python subprocesses with authored code. [Saved verifier audit](results/verifier-audit.json)

## Offline findings

In the original verifier audit, both graders accepted two correct implementations across all 12 fixtures. The grand-total grader also accepted three of five faulty implementations. The per-order replay grader caught all five. [Original audit output](results/baseline-verifier-audit.json)

The core patch audit shows exactly how those failures arise. In one case, swapping two order balances preserves the expected grand total of 15,557 cents. In another, keeping the first delivery produces a correct original report but overcounts three orders after replay. [Core patch audit](results/patch-verifier-audit.json)

On the advanced suite, the grand-total grader accepted **588 of 1,800** case outputs from deliberately faulty starters. The strict grader rejected **426** of those accepted outputs. These counts describe the authored faults and targeted fixtures. [Full-suite validation](results/full-suite-validation.json)

The [reward study](REWARD_STUDY.md) tests a small policy that chooses among 27 predefined plans. Changing the reward from grand-total grading to per-order replay grading reduced the expected false-accept rate on 256 standard holdouts from **7.13% to 1.18%**. Both policies passed **223/256** with their top-ranked plan and **0/128** on the shifted split. Trying up to five plans with feedback on separate public examples gave **128/128** on that shifted split with either feedback grader. [Saved reward-study output](results/baseline-reward-study.json)

All payment data is synthetic. This is an AI-assisted project.

## Reproduce the saved results

From a checkout, run the standard-library tests and compare each command's output with its saved JSON.

```sh
python3 -m unittest -v
python3 -m repair_eval.audit --seed 100 | diff -u results/baseline-verifier-audit.json -
python3 -m repair_eval.reward_study | diff -u results/baseline-reward-study.json -
python3 -m patch_benchmark.audit | diff -u results/patch-verifier-audit.json -
python3 -m patch_benchmark validate --suite v1 | diff -u results/v1-suite-validation.json -
python3 -m patch_benchmark validate --suite v2 | diff -u results/v2-suite-validation.json -
python3 -m patch_benchmark calibrate | diff -u patch_benchmark/advanced_tasks.json -
python3 -m patch_benchmark validate --suite full | diff -u results/full-suite-validation.json -
python3 -m patch_benchmark verify-grader | diff -u results/verifier-audit.json -
bash scripts/verify-evidence.sh
```

The Docker check replays an archived patch and compares every case record. It uses an installed `python:3.12-slim` image. [Replay instructions](results/live-model-study/README.md#execute-a-saved-submission-again)

```sh
bash scripts/verify-evidence.sh --docker
```

## Release notes

Version 0.4.0 includes both full live studies, their raw submissions and scores, the controlled analysis, and the offline reward study. It also verifies saved reports against collection records and preserves strict type checks across the Docker worker's JSON transport. The archived results retain the original scorer identifiers.

## License

The benchmark software and documentation are available under the [MIT License](LICENSE).
