# Release checklist

## Local release work

- [x] Verify that saved public feedback matches the revision prompt. Record a feedback checksum for new runs.
- [x] Reject inconsistent case verdicts, missing coverage, and incorrect report summaries before merging or rendering results.
- [x] Add archived study and pilot checks to the GitHub Actions workflow.
- [ ] Reproduce the offline outputs and verify the installed CLI from a clean checkout.
- [ ] Regrade a saved submission with Docker on a fresh checkout and compare its case verdicts with the archive.
- [ ] Record the repository owner's license choice and include the chosen license.
- [ ] Exercise the optional OpenAI API collector with a live one-task request when an API key is available.

## Publication

- [ ] Get explicit approval to push the release commit.
- [ ] Push the approved commit and verify GitHub Actions.
- [ ] Publish the release tag and notes within the approved publication scope.

## Research follow-up

- [ ] Compare a second call with and without public feedback to estimate the effect of the feedback itself.
- [ ] Compare diff and source submissions on a larger set with repeated runs.
- [ ] Add protected evaluation cases and a grader with a separate trusted process before offering competitive submissions.
