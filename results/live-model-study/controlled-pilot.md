# Payment ledger model evaluation

Requested model <code>gpt-6-luna</code> via <code>codex-cli</code>.
Task suite <code>full</code>. This report covers 1 of 100 tasks.

| Arm | Cohort | Strict tasks | Strict cases | Grand-total cases | False accepts / all cases | False accepts / grand-total passes | Invalid patches | Model or missing-attempt failures | Cases with a batch timeout |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One shot | familiar | 1/1 | 18/18 | 18/18 | 0/18 | 0/18 | 0 | 0 | 0 |
| After public feedback | familiar | 1/1 | 18/18 | 18/18 | 0/18 | 0/18 | 0 | 0 | 0 |
| Revision without feedback | familiar | 1/1 | 18/18 | 18/18 | 0/18 | 0/18 | 0 | 0 | 0 |

Authentication used the local ChatGPT sign-in.
Model submission format <code>source</code>.
Experiment protocol <code>matched-revisions-v1</code>.
Evaluation patch policy <code>recount</code>.
Public feedback patch policy <code>recount</code>.
Recorded calls or call failures for 3 of 3 planned slots.
Token usage was available for 3 calls (53,338 input, 999 output).

## Paired strict task outcomes

| Cohort | Task pairs | Both replies eligible | Fail → pass | Pass → fail | Passed both | Failed both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| familiar | 1 | 1 | 0 | 0 | 1 | 0 |

Each task is paired with its own initial submission. A task passes only if all its evaluation cases pass. Missing and invalid submissions count as failed tasks.

## Matched comparison of revisions

| Cohort | Task pairs | Feedback scheduled first | Only feedback passed | Only no feedback passed | Both passed | Both failed | Strict pass difference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 1 | 0 | 0 | 0 | 1 | 0 | +0.0 pp |
| familiar | 1 | 0 | 0 | 0 | 1 | 0 | +0.0 pp |

Both revisions start from the same initial reply. The difference is the strict task pass rate with feedback minus the rate without feedback. Missing and invalid submissions count as failures.
