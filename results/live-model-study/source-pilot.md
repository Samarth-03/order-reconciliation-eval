# Payment ledger model evaluation

Requested model <code>gpt-6-luna</code> via <code>codex-cli</code>.
Task suite <code>full</code>. This report covers 1 of 100 tasks.

| Arm | Cohort | Strict tasks | Strict cases | Grand-total cases | False accepts / all cases | False accepts / grand-total passes | Invalid patches | Model or missing-attempt failures | Cases with a batch timeout |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One shot | familiar | 0/1 | 10/18 | 10/18 | 0/18 | 0/10 | 0 | 0 | 0 |
| After public feedback | familiar | 0/1 | 10/18 | 10/18 | 0/18 | 0/10 | 0 | 0 | 0 |

Model submission format <code>source</code>.
Evaluation patch policy <code>recount</code>.
Public feedback patch policy <code>recount</code>.
Recorded calls or call failures for 2 of 2 planned slots.
Token usage was available for 2 calls (35,680 input, 678 output).

## Paired strict task outcomes

| Cohort | Task pairs | Both replies eligible | Fail → pass | Pass → fail | Passed both | Failed both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| familiar | 1 | 1 | 0 | 0 | 0 | 1 |

Each task is paired with its own initial submission. A task passes only if all its evaluation cases pass. Missing and invalid submissions count as failed tasks.

## Observed failures

- Grand-total rejection on <code>advanced-global-refunds-02/evaluation/conflicting-payload</code> (One shot). <code>Expected total 72854, reported total 72848.</code>
