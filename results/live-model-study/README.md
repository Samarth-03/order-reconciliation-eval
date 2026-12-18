# Recorded live model study

On December 16, 2026, we requested `gpt-6-luna` through Codex CLI `0.177.3` for 100 payment ledger repair tasks. Each task got a first submission and one revision with public feedback. Both graders scored every submission on the same 18 held-out cases per task. The run used model-written unified diffs with Git's `recount` policy for public feedback and evaluation.

The strict grader passed **56/100** first submissions and **81/100** revisions. The grand-total grader accepted **7/1,079** first-submission cases and **1/1,488** revision cases that the strict grader rejected. One extra call and the accompanying feedback were evaluated together. [Full generated summary](summary.md) · [Interpretation](../../PATCH_EXPERIMENT.md#completed-100-task-study)

[The evidence archive](diff-study.zip) contains the original manifests, prompts, replies, extracted patches, public feedback, and Docker scores from all ten shards. It also contains the combined JSON report and Markdown summary. Task and input data are synthetic. [SHA-256 checksums](SHA256SUMS)

## Source-format pilot

On December 17, 2026, we requested the same model to repair `advanced-global-refunds-02` using complete Python source. We selected this task because the original first diff did not parse. The pilot used the same task fingerprint, Docker image, scorer, and recount policy as the earlier run.

| Submission format | First submission | After public feedback |
| --- | --- | --- |
| Model-written diff in the 100-task study | Invalid diff, 0/18 strict cases | Valid diff, 10/18 strict cases |
| Complete Python source in the pilot | Valid generated diff, 10/18 strict cases | Valid generated diff, 10/18 strict cases |

Both source replies produced the same patch. It repaired order attribution and the exact-paid status, but it still subtracted fees that the contract says to ignore. One of the two public examples exposed the fee error, and the revision repeated the first answer. All 144 evaluation batches ran. [Pilot archive](source-pilot.zip) · [Generated pilot summary](source-pilot.md)

To verify the source pilot and reproduce its summary from the saved scores, run from the repository root.

```bash
set -e
set -o pipefail
(cd results/live-model-study && shasum -a 256 -c SHA256SUMS)
pilot_dir="$(mktemp -d)"
python3 -m zipfile -e results/live-model-study/source-pilot.zip "$pilot_dir"
python3 -m patch_benchmark verify-run "$pilot_dir"
python3 -m patch_benchmark report "$pilot_dir" |
  diff -u results/live-model-study/source-pilot.md -
```

## Controlled revision pilot

On December 17, 2026, the three-call protocol ran on `advanced-global-refunds-02` with `gpt-6-luna` through Codex CLI. The runner collected the first reply, then the revision without feedback, then the revision with feedback. All three replies produced the same patch, and each passed **18/18** strict cases. All 216 evaluation batches ran. The result verifies collection, arm assignment, scoring, and reporting on one task. [Pilot archive](controlled-pilot.zip) · [Generated pilot summary](controlled-pilot.md) · [Protocol](../../CONTROLLED_EXPERIMENT.md)

## Controlled revision study

The full three-call study recorded all 300 replies and scores for 100 tasks. The initial submission, revision with feedback, and revision without feedback each passed **98/100** strict tasks. Feedback won two matched tasks and lost two. One loss came from an accounting change. The other came from two replay timeouts on a patch identical to the one scored for the no-feedback revision. [Generated analysis](controlled-study-analysis.md) · [Full archive](controlled-study.zip) · [Interpretation](../../CONTROLLED_EXPERIMENT.md#results)

## Inspect three first submissions

| Example | What happened |
| --- | --- |
| [Wrong status](examples/wrong-status.diff) | `advanced-global-captures-02` got the 111-cent total right while calling an underpaid order paid. |
| [Wrong order](examples/wrong-order.diff) | `advanced-peraccount-refunds-fees-02` got the 573-cent total right while assigning zero to an order that received 77 cents. |
| [Invalid diff](examples/invalid-diff.diff) | `advanced-global-refunds-02` returned bare `@@` markers. Git could not parse the diff even with recount. |

## Verify and recreate the report offline

Run `bash scripts/verify-evidence.sh` from the repository root to check the two archived studies and both pilots. The merge recalculates the task and case totals from the saved scores. The original study commands are also shown below.

```bash
set -e
set -o pipefail
(cd results/live-model-study && shasum -a 256 -c SHA256SUMS)
evidence_dir="$(mktemp -d)"
python3 -m zipfile -e results/live-model-study/diff-study.zip "$evidence_dir"
for shard_dir in "$evidence_dir"/shard-*; do
  python3 -m patch_benchmark verify-run "$shard_dir"
done
python3 -m patch_benchmark merge-reports "$evidence_dir"/shard-* |
  diff -u "$evidence_dir/report.json" -
python3 -m patch_benchmark report "$evidence_dir" |
  diff -u results/live-model-study/summary.md -
```

## Execute a saved submission again

The following command replays the first example against the held-out cases in Docker. It uses the recorded image ID if available locally. To score on another installed Python 3.12 Slim image, supply that image with `--image`. The full run's per-batch timeout was five seconds.

```bash
python3 -m patch_benchmark score advanced-global-captures-02 \
  results/live-model-study/examples/wrong-status.diff --patch-policy recount \
  --image sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
```

Run `bash scripts/verify-evidence.sh --docker` to compare every case record from the replay with the archived result. It uses `python:3.12-slim` by default. Set `LEDGER_REPLAY_IMAGE` to select an installed image, such as the recorded image ID.

To execute all saved submissions again, use `rescore` on one extracted shard at a time. Each shard directory contains the original run records. Use a separate extract when you want to keep the saved Docker scores alongside the new ones.
