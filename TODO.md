# Release checklist

## Local release work

- [x] Verify that saved public feedback matches the revision prompt. Record a feedback checksum for new runs.
- [x] Reject inconsistent case verdicts, missing coverage, and incorrect report summaries before merging or rendering results.
- [x] Add archived study and pilot checks to the GitHub Actions workflow.
- [x] Reproduce all eight offline outputs, both live summaries, and the installed CLI from a clean checkout.
- [ ] Regrade a saved submission with Docker on a fresh checkout. The Mac Terminal helper is `bash runs/verify-release-docker.sh`.
- [ ] Record the repository owner's license choice and include the chosen license. Awaiting the owner's selection.
- [ ] Exercise the optional OpenAI API collector with a live one-task request. This check needs an `OPENAI_API_KEY` in the environment.

## Publication

- [ ] Get explicit approval to push the release commit.
- [ ] Push the approved commit and verify GitHub Actions.
- [ ] Publish the release tag and notes within the approved publication scope.

## Draft release notes for v0.3.0

- Adds 100 synthetic payment-ledger repair tasks and 1,800 evaluation cases with per-order and replay grading.
- Includes recorded evidence from the 200-call Codex study. Strict task passes were 56/100 on the first response and 81/100 after one revision with public feedback.
- Includes a separate source-format pilot and an offline reward study. The pilot ran both model replies in Docker and scored 10/18 cases per reply. The reward study reduced expected false accepts from 7.13% to 1.18% in a 27-plan policy.
- Run `python3 -m unittest` for the offline tests and `bash scripts/verify-evidence.sh` to check both archived model runs and recreate their reports. [Full reproduction commands](README.md#reproduce-the-saved-results)

## Research follow-up

- [ ] Compare a second call with and without public feedback to estimate the effect of the feedback itself.
- [ ] Compare diff and source submissions on a larger set with repeated runs.
- [ ] Add protected evaluation cases and a grader with a separate trusted process before offering competitive submissions.
