# Coding-model patch experiment

The experiment scores the same model patch under two graders, then compares the initial patch with a revision made after public feedback.

## Choose the dataset

| Suite | Task families | Public | Development | Evaluation |
| --- | --- | ---: | ---: | ---: |
| `core` | General reconciliation | 6 | 12 | 24 |
| `full` | Core plus replay, accounting, and reporting repairs | 42 | 60 | 168 |

Each family crosses event ID scope with an accounting rule. The shifted tasks use global IDs with refunds and fees, or account-scoped IDs with captures only. These combinations are absent from development. Their written contracts and separate public examples are available during repair. Each split uses separate deterministic seeds. The repository publishes the entire dataset for offline reproduction, while collection sends only the task contract, starter, and public examples. [Fixture catalog](patch_benchmark/fixtures.py) · [Full-suite scenarios](patch_benchmark/scenarios.py)

The generator calculates expected rows from logical ledger postings before adding retry deliveries and changing their order. Two independent reconcilers check those rows on the original and replayed inputs. Run `python3 -m patch_benchmark validate --suite full` to verify the references, split boundaries, and faulty starters without executing model code. Export a specific task's fixtures with `python3 -m patch_benchmark fixtures TASK_ID --split evaluation`.

## Grading

The grand-total grader sums the integer cents for the original delivery batch. The strict grader checks exact order IDs, amounts, statuses, and row shapes on that batch and on the reversed batch followed by a full replay. It also checks for input mutation. A false accept is a case accepted by the grand-total grader and rejected by the strict grader. A patch passes at the task level when its grader accepts all its evaluation cases. Core tasks have four evaluation cases each. The focused families have eight.

The scorer applies a single-file diff with Git and runs each batch in a fresh Linux container with networking disabled, a read-only root filesystem, a non-root user, and no host directory mounts. The default limits per batch are five seconds of wall time, one CPU, 128 MiB of memory, 16 processes, and 64 KiB of output. The Docker image is resolved to an image ID before grading. [Docker container options](https://docs.docker.com/reference/cli/docker/container/run/)

## Run the pilot

Use Python 3.8 or later on macOS or Linux, Git, and a Linux Docker engine. Collection can use an authenticated Codex CLI or an OpenAI API key. To use the API, put `OPENAI_API_KEY` in the environment and add `--provider openai` to the collection command. The API collector uses an independent text-only request per attempt with a 2,048-token output cap. The model ID is recorded alongside any provider-returned model ID, request and response IDs, and available token usage. [Codex CLI](https://developers.openai.com/codex/cli/) · [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

```sh
docker pull python:3.12-slim
LEDGER_TEST_DOCKER=1 python3 -m unittest -v test_patch_runner.DockerTests

python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --task global-refunds-fees runs/pilot
python3 -m patch_benchmark verify-run runs/pilot
python3 -m patch_benchmark rescore runs/pilot
python3 -m patch_benchmark report runs/pilot
```

Set `LEDGER_MODEL_ID` to a model available with your provider. To score a saved patch on its own, run `python3 -m patch_benchmark score global-captures /path/to/patch.diff`. The default split is evaluation. Use `--split public` to reproduce feedback or `--split development` for a familiar task's development cases.

## Run and resume the paired study

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --suite full --attempts 2 runs/paired-study
python3 -m patch_benchmark verify-run runs/paired-study
python3 -m patch_benchmark rescore runs/paired-study
python3 -m patch_benchmark report runs/paired-study
```

Add `--resume` to the original collection command to fill remaining slots with the same model, tasks, and feedback settings. Completed attempts are reused. If collection stops after starting a request and before saving its response, that slot is recorded as interrupted and excluded from model scoring. This avoids sending the same billed request again when its outcome is unknown. `verify-run` checks the task fingerprints and saved artifact hashes without Docker or model access. `rescore` requires Docker and uses the stored patches offline.

On GitHub, set `OPENAI_API_KEY` as an Actions repository secret and open **Actions → Model patch experiment**. The default run is the one-task pilot. To run a larger study, enable **paired_study** and select the suite. The default model is the `gpt-5.4-mini-2026-03-17` snapshot. The workflow checks Docker grading before collection and saves the prompts, responses, patches, and reports as one run artifact. [Manually run a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) · [Model snapshot](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

## Analyze the results

- **Grader effect.** Both graders see the same original-batch output for each patch. The report gives the number of false accepts out of all cases and out of cases accepted by the grand-total grader. It groups results by cohort and repair family.
- **Revision effect.** Each task has one initial call and, in the paired study, one revision call containing the original prompt, first response, and strict feedback on the separate public examples. The evaluation cases stay outside both calls. The request timeout is 180 seconds. Core budgets 12 total calls and full budgets 48. The comparison measures the joint effect of one extra call with public feedback. Measuring feedback alone would require another arm with a second call without feedback.
- **Coverage and failures.** The report includes paired task changes, invalid patches, interrupted or failed model requests, batch timeouts, and observed failure examples. Missing and invalid submissions count as failed tasks. Each patch is shared across a task's cases, so case counts measure case coverage. Task-level counts show how often a single patch solves its entire task.

Real coding-model results are pending.
