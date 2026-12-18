# Coding-model patch experiment

The experiment scores the same model patch under two graders, then compares the initial patch with a revision made after public feedback.

## Choose the dataset

| Suite | Task families | Public | Development | Evaluation |
| --- | --- | ---: | ---: | ---: |
| `core` | General reconciliation | 6 | 12 | 24 |
| `v1` | 24-task baseline, including core | 42 | 60 | 168 |
| `v2` | Original 100-task suite with single and combined faults | 194 | 260 | 1,080 |
| `full` | 100 qualified tasks with three faults each | 200 | 340 | 1,800 |

Each family crosses event ID scope with an accounting rule. The shifted tasks use global IDs with refunds and fees, or account-scoped IDs with captures only. These combinations are absent from development. Their written contracts and separate public examples are available during repair. Each split uses separate deterministic seeds. The repository publishes the entire dataset for offline reproduction, while collection sends only the task contract, starter, and public examples. [Fixture catalog](patch_benchmark/fixtures.py) · [Full-suite scenarios](patch_benchmark/scenarios.py)

The generator calculates expected rows from logical ledger postings before adding retry deliveries and changing their order. Two independent reconcilers check those rows on the original and replayed inputs. Run `python3 -m patch_benchmark validate --suite full` to verify the references, split boundaries, and faulty starters without executing model code. For each advanced fault, validation checks three independent held-out witnesses and verifies that an authored repair passes the entire task. Export a specific task's fixtures with `python3 -m patch_benchmark fixtures TASK_ID --split evaluation`.

## Grading

The grand-total grader sums the integer cents for the original delivery batch. The strict grader checks exact order IDs, amounts, statuses, and row shapes on that batch and on the reversed batch followed by a full replay. For advanced tasks, it additionally checks a pure reorder and interleaved retries. It checks for input mutation on every execution. A false accept is a case accepted by the grand-total grader and rejected by the strict grader. A patch passes at the task level when its grader accepts all its evaluation cases. Core tasks have four evaluation cases each. The other V1 tasks have eight, the added V2 tasks have 12, and every advanced task has 18.

The scorer applies a single-file diff with Git and runs each batch in a fresh Linux container with networking disabled, a read-only root filesystem, a non-root user, and no host directory mounts. The default limits per batch are five seconds of wall time, one CPU, 128 MiB of memory, 16 processes, and 64 KiB of output. The Docker image is resolved to an image ID before grading. [Docker container options](https://docs.docker.com/reference/cli/docker/container/run/)

## Reproduce task selection and verify the grader

```sh
python3 -m patch_benchmark calibrate | diff -u patch_benchmark/advanced_tasks.json -
python3 -m patch_benchmark validate --suite full | diff -u results/full-suite-validation.json -
python3 -m patch_benchmark verify-grader | diff -u results/verifier-audit.json -
```

The calibration pool uses separate seeds from public, development, and evaluation fixtures. The loop scores authored faults, allocates distinct focused cases, ranks eligible combinations within each contract, and checks the combined starter. A qualified task has three distinct faulty stages and three held-out witnesses per fault. Qualification is a structural and test-coverage measure. It uses authored programs throughout. The verifier audit also checks known grader verdicts and the worker's Python process interface. Docker isolation is checked separately by the integration tests.

## Run the pilot

Use Python 3.8 or later on macOS or Linux, Git, a local Docker engine, and Codex CLI signed in with ChatGPT. `run-codex` uses the existing CLI authentication. It checks the sign-in and Docker image, collects replies, verifies the saved artifacts, and writes `report.json` and `summary.md`. Use `codex login` if `codex login status` shows you are signed out. [Codex authentication](https://learn.chatgpt.com/docs/auth) · [Non-interactive Codex CLI](https://learn.chatgpt.com/docs/non-interactive-mode)

```sh
codex login status
docker pull python:3.12-slim
python3 -m patch_benchmark run-codex --model "$LEDGER_MODEL_ID" \
  --task advanced-global-refunds-fees-01 --submission-format source runs/codex-pilot
```

Set `LEDGER_MODEL_ID` to a model available in your Codex account before running the command. Add `--attempts 2` for a paired run, or use `--suite full --shard 1/10` for a shard. Use `--resume` with the same settings and directory to continue a local run. To score a saved patch on its own, run `python3 -m patch_benchmark score global-captures /path/to/patch.diff`. The default split is evaluation. Use `--split public` to reproduce feedback or `--split development` for a familiar task's development cases.

The optional OpenAI API collector has mocked request and response tests. It uses a separate Platform API key and a 2,048-token output cap. [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

## Diagnose malformed diffs

The default `strict` patch policy uses the line counts from a model's unified diff. The optional `recount` policy lets Git infer those counts from the diff body. Both policies require a single text edit to `starter.py` with matching context and compilable code. Use the same policy for public feedback and evaluation in a new paired study. Set it on the collection command with `--patch-policy recount` when you want to measure the code edits with Git inferring the counts. [Git patch options](https://git-scm.com/docs/git-apply#Documentation/git-apply.txt---recount)

For a saved run, an explicit override produces a separate report, such as `report.recount.json`. The original report and raw patches stay in the run directory. The new report records the policy used for evaluation and the policy that produced any public feedback.

```sh
python3 -m patch_benchmark rescore runs/pilot --patch-policy recount
python3 -m patch_benchmark report runs/pilot --patch-policy recount
```

For a new run, `--submission-format source` asks the model for the complete replacement `starter.py`. The runner records the raw reply and creates a Git diff against the exact starter. The generated patch goes through the same patch validation, Docker execution, and graders. The option avoids asking the model to write hunk headers and match context lines. The default `diff` asks for a unified diff, as in the completed study. Use separate run directories to compare the two formats. Resume and report merging check format compatibility.

In a targeted live source pilot on `advanced-global-refunds-02`, both generated diffs applied and ran in Docker. Both passed 10 of 18 strict cases because the repaired program still subtracted fees. The original first diff for this task failed before execution. [Pilot evidence and reproduction commands](results/live-model-study/README.md#source-format-pilot)

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --task advanced-global-refunds-fees-01 --attempts 2 \
  --submission-format source runs/source-pilot
python3 -m patch_benchmark verify-run runs/source-pilot
python3 -m patch_benchmark rescore runs/source-pilot
python3 -m patch_benchmark report runs/source-pilot
```

## Run and resume the paired study

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --suite full --patch-policy recount --attempts 2 runs/paired-study
python3 -m patch_benchmark verify-run runs/paired-study
python3 -m patch_benchmark rescore runs/paired-study
python3 -m patch_benchmark report runs/paired-study
```

Add `--resume` to the original collection command to fill remaining slots with the same model, tasks, and feedback settings. Completed attempts are reused. If collection stops after starting a request and before saving its response, that slot is recorded as interrupted and excluded from model scoring. This avoids sending the same billed request again when its outcome is unknown. `verify-run` checks task fingerprints, saved artifact hashes, and how the prompts and patches were built. It rebuilds each revision prompt from the first reply and public feedback. When a saved report is present, it also checks that the report matches the manifest and the original request records. `rescore` verifies the collection records and grades the stored patches in Docker without model access.

## Split a large study into independent shards

A **shard** (one disjoint part of a larger run) lets you collect and score subsets separately. The full suite can be split into ten shards of ten tasks each.

```sh
python3 -m patch_benchmark list --suite full --shard 1/10
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --suite full --shard 1/10 --patch-policy recount --attempts 2 runs/shard-01
python3 -m patch_benchmark verify-run runs/shard-01
python3 -m patch_benchmark rescore runs/shard-01
```

Use the same settings and image for the other shards, with their corresponding shard numbers and separate output directories. After scoring, combine the reports.

```sh
mkdir -p runs/combined
python3 -m patch_benchmark merge-reports runs/shard-* > runs/combined/report.json
python3 -m patch_benchmark report runs/combined
```

The merger rejects overlapping tasks, changed task fingerprints, mismatched run settings, and inconsistent scores. It verifies case coverage, verdicts, and totals before combining the shards. The report command applies the same score checks before rendering a summary. Use `--suite v1` or `--suite v2` to select the frozen earlier suites. For an interrupted run, use the original scorer and image recorded in its manifest.

On GitHub, set `OPENAI_API_KEY` as an Actions repository secret and open **Actions → Model patch experiment**. The workflow defaults to a one-task pilot with the `gpt-5.4-mini-2026-03-17` snapshot and the recount patch policy. A full paired run pins one Docker image, uses ten shard jobs with up to three active at once, and publishes a combined report only after all 100 tasks are accounted for. Separate artifacts retain the original prompts, patches, and per-shard scores. [Manually run a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) · [GitHub artifact handling](https://github.com/actions/download-artifact)

## Analyze the results

- **Grader effect.** Both graders see the same original-batch output for each patch. The report gives the number of false accepts out of all cases and out of cases accepted by the grand-total grader. It groups results by cohort and repair family.
- **Revision effect.** Each task has one initial call and, in the paired study, one revision call containing the original prompt, first response, and strict feedback on the separate public examples. The evaluation cases stay outside both calls. The request timeout is 180 seconds. The core suite budgets 12 calls, V1 budgets 48, and V2 and the advanced suite each budget 200. The comparison measures the joint effect of one extra call with public feedback. Measuring feedback alone would require another arm with a second call without feedback.
- **Coverage and failures.** The report includes paired task changes, invalid patches, interrupted or failed model requests, batch timeouts, and observed failure examples. Missing and invalid submissions count as failed tasks. Each patch is shared across a task's cases, so case counts measure case coverage. Task-level counts show how often a single patch solves its entire task.

## Compare revisions with and without feedback

The controlled protocol uses three calls per task. Both revision calls start from the same first reply and receive the same instructions. One sees public grader feedback and the other gets a placeholder that says feedback was withheld. The call order is balanced within each cohort of the full suite and is recorded with the run. [Protocol and analysis plan](CONTROLLED_EXPERIMENT.md)

```sh
python3 -m patch_benchmark run-codex --model "$LEDGER_MODEL_ID" \
  --attempts 3 --task advanced-global-refunds-02 --submission-format source \
  --patch-policy recount runs/controlled-pilot
```

This pilot makes three calls. A full controlled run uses 300 calls across 100 tasks. Use a new run directory, and merge only shards from the same controlled protocol and run settings.

## Completed 100-task study

The December 16, 2026 run used `gpt-6-luna` via Codex CLI `0.177.3` and collected two replies for each task across ten shards. It used unified-diff submissions and Git's `recount` policy for public feedback and held-out evaluation. Grading used Python 3.12 Slim image `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` with five seconds per batch.

| Metric | First submission | After one revision |
| --- | ---: | ---: |
| Strict tasks passed | 56/100 | 81/100 |
| Familiar strict tasks passed | 42/68 | 60/68 |
| Shifted strict tasks passed | 14/32 | 21/32 |
| Strict evaluation cases passed | 1,072/1,800 | 1,487/1,800 |
| Grand-total evaluation cases passed | 1,079/1,800 | 1,488/1,800 |
| False accepts among grand-total passes | 7/1,079 | 1/1,488 |
| Invalid patches | 35 | 15 |
| Model replies excluded for tool use | 2 | 0 |
| Cases with a batch timeout | 0 | 0 |

Across the 100 pairs, 27 tasks went from fail to pass, two went from pass to fail, 54 passed twice, and 17 failed twice. Some failures happened before the repaired code ran. Across both arms, 39 diffs failed to apply, 10 failed to parse, and one produced Python that failed to compile. The full comparison measures an additional model call with public feedback. We tested the source submission format in a later one-task pilot. [Pilot evidence](results/live-model-study/README.md#source-format-pilot)

- **Wrong status.** For `advanced-global-captures-02/evaluation/neighboring-due`, both patches reported the correct grand total of 111 cents. Both labeled a 36-cent order `paid` when it was `underpaid`.
- **Wrong order.** On `advanced-peraccount-refunds-fees-02/evaluation/shared-sequence`, the first patch reported the correct total of 573 cents while assigning zero to an order that received 77 cents.
- **Invalid diff.** On `advanced-global-refunds-02`, the first reply used bare `@@` lines without hunk ranges. Git's recount option still requires valid hunk headers, so that patch failed before execution.

The evidence package contains the original prompts, replies, patches, and scores for all ten shards. Its reproduction commands verify the stored attempt files and regenerate the combined report from the saved Docker scores without making model calls. [Evidence package and commands](results/live-model-study/README.md)
