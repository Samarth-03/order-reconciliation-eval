# Release checklist

## Local release work

- [x] Verify that saved public feedback matches the revision prompt. Record a feedback checksum for new runs.
- [x] Reject inconsistent case verdicts, missing coverage, and incorrect report summaries before merging or rendering results.
- [x] Add archived study and pilot checks to the GitHub Actions workflow.
- [x] Reproduce all eight offline outputs, both live summaries, and the installed CLI from a clean checkout.
- [x] Regrade a saved submission with Docker on a fresh checkout. All five integration tests passed, and all 18 case records matched the archive on the recorded image.
- [x] Record the repository owner's license choice. The release includes the MIT license.
- [x] Add a local command that collects, grades, and reports using the existing Codex CLI ChatGPT sign-in.
- [x] Verify the local command with one live repair from the signed-in Mac Terminal. The `global-captures` source submission passed all four cases in Docker.

## Publication

- [ ] Get explicit approval to push the release commit.
- [ ] Push the approved commit and verify GitHub Actions.
- [ ] Publish the release tag and notes within the approved publication scope.

## Draft release notes for v0.3.0

- Releases the benchmark software and documentation under the MIT License.
- Adds 100 synthetic payment-ledger repair tasks and 1,800 evaluation cases with per-order and replay grading.
- Includes recorded evidence from the 200-call Codex study. Strict task passes were 56/100 on the first response and 81/100 after one revision with public feedback.
- Includes a separate source-format pilot and an offline reward study. The pilot ran both model replies in Docker and scored 10/18 cases per reply. The reward study reduced expected false accepts from 7.13% to 1.18% in a 27-plan policy.
- Adds `run-codex` for collection and Docker grading through a local Codex CLI ChatGPT sign-in. A live bridge smoke test passed all four cases on `global-captures`.
- Adds a matched comparison of revisions with and without public feedback. All three submissions passed 18/18 cases in the one-task live pilot.
- Run `python3 -m unittest` for the offline tests and `bash scripts/verify-evidence.sh` to check the archived study and both pilots. [Full reproduction commands](README.md#reproduce-the-saved-results)

## Research follow-up

- [x] Add a local runner for the [matched revision protocol](CONTROLLED_EXPERIMENT.md) with a three-call pilot and a resumable ten-shard study.
- [x] Run and archive the three-call live pilot. All three submissions produced the same patch and passed 18/18 cases.
- [x] Collect and analyze the full comparison with and without public feedback. All 300 calls are verified, and all three conditions scored 98/100 strict task passes. [Full results](CONTROLLED_EXPERIMENT.md#results)
- [ ] Compare diff and source submissions on a larger set with repeated runs.
- [ ] Add protected evaluation cases and a grader with a separate trusted process before offering competitive submissions.
