# Does public feedback improve coding repairs?

The archived 100-task study observed 56 first-submission passes and 81 passes after one revision with public feedback. This protocol measures how much feedback adds when both revisions receive the same number of model calls and start from the same repair.

## Results

The controlled study collected 300 successful replies from `gpt-6-luna` across 100 tasks. Each condition passed **98/100** strict tasks. Feedback was the only passing revision on two tasks, and the revision without feedback was the only passing revision on two. Both revisions passed the other 96 tasks. Feedback added 41,530 input tokens across its 100 revision calls compared with the no-feedback condition. [Verified analysis](results/live-model-study/controlled-study-analysis.md) · [Saved run](results/live-model-study/controlled-study.zip)

- On `advanced-global-captures-07` and `advanced-global-captures-08`, public examples exposed a refund-counting bug. Feedback lifted the repairs from 7/18 and 9/18 cases to 18/18. The no-feedback revisions kept the original scores.
- On `advanced-global-captures-14`, the feedback revision introduced a refund subtraction even though the initial repair had passed both public examples. The held-out score fell from 18/18 to 6/18.
- On `advanced-peraccount-captures-10`, the two revision patches were byte-identical. Two replay batches timed out in the feedback arm, giving it 16/18 against 18/18 without feedback. The primary comparison counts these timeouts as failures under the planned rule.

An exploratory replay of the saved scores kept the first patch whenever its public tests passed and selected the saved feedback revision on the two tasks that failed a public test. That rule selected a strict pass on all 100 tasks and corresponds to a 102-call budget on this run. It was evaluated after collection on these same submissions.

## Protocol

1. Ask the model for an initial repair using the task contract, starter, and public examples.
2. Make two independent revision calls. Both contain the original prompt and first reply. The feedback condition includes the public grader's result. The other condition includes a placeholder where feedback would appear. Neither revision sees the other revision or the held-out inputs.
3. Score all three submissions using the same held-out cases, both graders, the same patch policy, and the same Docker image. A strict task pass requires a single submitted repair to pass every evaluation case.

The task is the unit of comparison. The runner assigns the feedback condition to the second call for half of each full-suite cohort and to the third call for the other half. It determines the order from task IDs before making requests and stores each task's assignment. Sharded runs preserve those assignments. Both revisions use the same model settings and request timeout. Report observed token use because the feedback payload can increase prompt length.

## Readout

- **Primary outcome.** For each task, record whether only the feedback revision passed, only the revision without feedback passed, both passed, or both failed. Report the strict task pass rate with feedback minus the rate without feedback. Count invalid patches, model failures, and missing submissions as task failures.
- **Secondary outcomes.** Report the comparison by familiar and shifted cohort. Count invalid patches and case-level false accepts so readers can see whether improvements come through submission validity or ledger correctness. Keep case outcomes connected to the task that produced them.
- **Scope.** Use a fresh run for both revision conditions. The archived 200-call study remains the earlier comparison. The full protocol gives one paired comparison per task for one model configuration.

## Run budget

The one-task pilot verified all three arms on `advanced-global-refunds-02`. The model returned the same patch each time and all three submissions passed 18 of 18 held-out cases. The full study uses 300 calls. Keep the model, submission format, patch policy, and Docker image fixed across shards. [Pilot evidence](results/live-model-study/README.md#controlled-revision-pilot) · [Commands](PATCH_EXPERIMENT.md#compare-revisions-with-and-without-feedback)

The local runner uses the existing Codex CLI ChatGPT login and grades in Docker. Run these commands from the repository root with an installed Python 3.12 Slim image.

```bash
bash scripts/run-controlled-study.sh pilot gpt-6-luna
bash scripts/run-controlled-study.sh full gpt-6-luna runs/controlled-full
```

The full command runs ten shards in sequence and writes a combined `report.json` and `summary.md`. Repeat it with the same model and directory to reuse verified shard reports, grade collected submissions on unfinished shards, and fill remaining call slots. Set `LEDGER_STUDY_IMAGE` to select a different installed Docker image before starting a run. The runner resolves the image to an ID before collecting replies.

After collection, verify the saved request records and merged report, then break down the matched outcomes by initial result and call order. This check uses the saved files and requires neither Docker nor model access.

```bash
python3 -m patch_benchmark.controlled_analysis runs/controlled-full --output runs/controlled-full/analysis.md
```
