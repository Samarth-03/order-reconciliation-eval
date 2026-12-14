# Coding-model patch experiment

The experiment compares two graders on the same submitted patches. It also compares the model's initial patch with its final patch after one round of public feedback.

## Dataset

| Split | Cases | Model visibility |
| --- | ---: | --- |
| Public | 6 | One example per task, including expected output |
| Development | 12 | Three cases per familiar task for harness development |
| Evaluation | 24 | Four cases per task, withheld from collection prompts |

Each task combines an event ID scope with an accounting rule. The shifted tasks use global IDs with refunds and fees, or account-scoped IDs with captures only. Both combinations are absent from development. Their written contracts and separate public examples are available during repair. Each split uses its own deterministic seeds. Held-out fixtures are reproducible from this repository, so the experiment relies on withholding them from the model during collection. [Fixture generator](patch_benchmark/fixtures.py)

The generator writes the expected rows from target net balances before adding duplicate and reordered deliveries. Two independently implemented reference reconcilers are checked against those rows on all three splits. Cases include partially paid orders, full refunds, signed negative net balances, unpaid orders, account-scoped ID collisions, repeated global IDs, and empty input.

## Grading

The grand-total grader sums the integer cents for the original delivery batch. The strict grader checks the exact orders, amounts, statuses, and row shapes on that batch and on the reversed batch followed by a full replay. It also checks that both input values are unchanged. A false accept is a case accepted by the grand-total grader and rejected by the strict grader. A patch passes at the task level when its grader accepts all four evaluation cases.

The scorer applies a single-file diff with Git, then runs each batch in a fresh Linux container with networking disabled, a read-only root filesystem, a non-root user, and no host directory mounts. The default limits are five seconds of wall time per batch, one CPU, 128 MiB of memory, 16 processes, and 64 KiB of process output. The Docker image is resolved to an image ID before grading. [Docker container options](https://docs.docker.com/reference/cli/docker/container/run/)

## Run locally

Use Python 3.8 or later and Git. To grade a patch or collect public feedback, use Docker with a Linux engine and the Python image available locally. Model collection uses an authenticated Codex CLI. Offline rescoring uses the stored patches and requires no model access. [Codex CLI documentation](https://developers.openai.com/codex/cli/)

```sh
python3 -m patch_benchmark list
python3 -m patch_benchmark bundle global-captures runs/example-task

docker pull python:3.12-slim
LEDGER_TEST_DOCKER=1 python3 -m unittest -v test_patch_runner.DockerTests
```

Set `LEDGER_MODEL_ID` to an explicit model ID available to your Codex account. Collect a single one-shot patch before running the six-task comparison.

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --task global-refunds-fees runs/pilot
python3 -m patch_benchmark rescore runs/pilot
```

Run the paired study using a new output directory.

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --attempts 2 runs/paired-study
python3 -m patch_benchmark rescore runs/paired-study
```

To score a patch by itself, run `python3 -m patch_benchmark score global-captures /path/to/patch.diff`. The default split is evaluation. Use `--split public` to reproduce feedback. The familiar tasks also support `--split development`.

## Compare the two effects

- **Grader choice.** For each saved patch, both graders see the same original-batch output. Report the number the grand-total grader accepts and the strict grader rejects. Give the total number of cases and, when discussing false accepts among accepted outputs, the number accepted by the grand-total grader.
- **Revision.** Each task has a fresh one-shot call and at most one revision call containing the original prompt, the first response, and strict public feedback from the separate public example. The one-shot score comes from the first patch in that pair. Evaluation feedback is withheld from both calls. The limit is 180 seconds per model call. A full paired run budgets six initial calls and six revision calls.
- **Reporting.** Use `report.json` for case and task counts by cohort and arm. Show strict passes, false accepts, invalid patches, model failures, and batch timeouts. Use the per-case issue lists to explain observed failures. The run directory stores the prompts, raw final responses, extracted patches, model ID, available token usage, task fingerprints, and grading configuration.

Six tasks provide a small paired comparison. The four cases scored per task share a single patch, so case counts describe observed coverage. Real coding-model results are pending.
