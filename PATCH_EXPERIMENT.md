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

Use Python 3.8 or later and Git. To grade a patch or collect public feedback, use Docker with a Linux engine and the Python image available locally. Use an authenticated Codex CLI or the OpenAI API for model collection. Offline rescoring uses the stored patches and requires no model access. [Codex CLI documentation](https://developers.openai.com/codex/cli/) · [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create)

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
python3 -m patch_benchmark report runs/pilot
```

Run the paired study using a new output directory.

```sh
python3 -m patch_benchmark collect --model "$LEDGER_MODEL_ID" \
  --attempts 2 runs/paired-study
python3 -m patch_benchmark rescore runs/paired-study
python3 -m patch_benchmark report runs/paired-study
```

To score a patch by itself, run `python3 -m patch_benchmark score global-captures /path/to/patch.diff`. The default split is evaluation. Use `--split public` to reproduce feedback. The familiar tasks also support `--split development`.

## Run with the OpenAI API or GitHub Actions

With `OPENAI_API_KEY` in the environment, add `--provider openai` to either collection command. This sends a fresh text-only request per attempt, with no tools and a 2,048-token output cap. Use a model snapshot to reproduce the model choice. The run records the requested model, any model ID returned by the provider, response and request IDs, and available token usage. [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

On GitHub, set `OPENAI_API_KEY` as an Actions repository secret and go to **Actions → Model patch experiment** on the default branch. Run the pilot with the default options. Enable **paired_study** for the six-task experiment. The default model is the `gpt-5.4-mini-2026-03-17` snapshot. The workflow checks Docker grading before collection and uploads prompts, responses, patches, and reports as one run artifact. [Run a workflow manually](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) · [Model snapshot](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

## Compare the two effects

- **Grader choice.** For each saved patch, both graders see the same original-batch output. Report the number the grand-total grader accepts and the strict grader rejects. Give the total number of cases and, when discussing false accepts among accepted outputs, the number accepted by the grand-total grader.
- **Revision.** Each task has a fresh one-shot call and at most one revision call containing the original prompt, the first response, and strict public feedback from the separate public example. The one-shot score comes from the first patch in that pair. Evaluation feedback is withheld from both calls. The model request timeout is 180 seconds. A full paired run budgets six initial calls and six revision calls. The revision comparison measures giving the model another call together with public feedback. Estimating the effect of feedback alone would require a second-call arm without feedback.
- **Reporting.** Use `report.json` for per-case records and the `report` command for a Markdown summary. The summary shows counts by cohort and arm, both false-accept denominators, paired task changes, invalid patches, model failures, batch timeouts, and observed failure examples. Missing and invalid submissions count as failed tasks. The run directory stores prompts, raw final responses, extracted patch hashes, task fingerprints, and grading configuration.

Six tasks provide a small paired comparison. The four cases scored per task share a single patch, so case counts describe observed coverage. Real coding-model results are pending.
