# Payment ledger model evaluation

Requested model <code>gpt-6-luna</code> via <code>codex-cli</code>.
Task suite <code>full</code>. This report covers 100 of 100 tasks.

| Arm | Cohort | Strict tasks | Strict cases | Grand-total cases | False accepts / all cases | False accepts / grand-total passes | Invalid patches | Model or missing-attempt failures | Cases with a batch timeout |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One shot | familiar | 42/68 | 813/1224 | 820/1224 | 7/1224 | 7/820 | 18 | 2 | 0 |
| One shot | shifted | 14/32 | 259/576 | 259/576 | 0/576 | 0/259 | 17 | 0 | 0 |
| After public feedback | familiar | 60/68 | 1099/1224 | 1100/1224 | 1/1224 | 1/1100 | 6 | 0 | 0 |
| After public feedback | shifted | 21/32 | 388/576 | 388/576 | 0/576 | 0/388 | 9 | 0 | 0 |

Evaluation patch policy <code>recount</code>.
Public feedback patch policy <code>recount</code>.
Recorded calls or call failures for 200 of 200 planned slots.
Token usage was available for 200 calls (3,601,263 input, 60,806 output).

## Outcomes by repair family

| Arm | Family | Strict tasks | Strict cases | False accepts |
| --- | --- | ---: | ---: | ---: |
| One shot | attribution+delivery+identity | 1/5 | 35/90 | 1 |
| One shot | attribution+delivery+money | 3/6 | 61/108 | 0 |
| One shot | attribution+delivery+output | 4/6 | 72/108 | 0 |
| One shot | attribution+identity+money | 4/6 | 72/108 | 0 |
| One shot | attribution+identity+output | 4/6 | 72/108 | 0 |
| One shot | attribution+inputs+money | 6/6 | 108/108 | 0 |
| One shot | attribution+inputs+output | 3/3 | 54/54 | 0 |
| One shot | attribution+money+output | 2/6 | 60/108 | 6 |
| One shot | delivery+identity+inputs | 1/2 | 18/36 | 0 |
| One shot | delivery+identity+money | 4/6 | 79/108 | 0 |
| One shot | delivery+identity+output | 3/6 | 54/108 | 0 |
| One shot | delivery+inputs+money | 3/6 | 54/108 | 0 |
| One shot | delivery+inputs+output | 2/6 | 36/108 | 0 |
| One shot | delivery+money+output | 2/6 | 36/108 | 0 |
| One shot | identity+inputs+money | 3/6 | 63/108 | 0 |
| One shot | identity+inputs+output | 4/6 | 72/108 | 0 |
| One shot | identity+money+output | 4/6 | 72/108 | 0 |
| One shot | inputs+money+output | 3/6 | 54/108 | 0 |
| After public feedback | attribution+delivery+identity | 4/5 | 72/90 | 0 |
| After public feedback | attribution+delivery+money | 4/6 | 72/108 | 0 |
| After public feedback | attribution+delivery+output | 5/6 | 90/108 | 0 |
| After public feedback | attribution+identity+money | 5/6 | 90/108 | 0 |
| After public feedback | attribution+identity+output | 5/6 | 90/108 | 0 |
| After public feedback | attribution+inputs+money | 6/6 | 108/108 | 0 |
| After public feedback | attribution+inputs+output | 3/3 | 54/54 | 0 |
| After public feedback | attribution+money+output | 4/6 | 91/108 | 1 |
| After public feedback | delivery+identity+inputs | 1/2 | 18/36 | 0 |
| After public feedback | delivery+identity+money | 4/6 | 75/108 | 0 |
| After public feedback | delivery+identity+output | 5/6 | 90/108 | 0 |
| After public feedback | delivery+inputs+money | 5/6 | 90/108 | 0 |
| After public feedback | delivery+inputs+output | 6/6 | 108/108 | 0 |
| After public feedback | delivery+money+output | 5/6 | 97/108 | 0 |
| After public feedback | identity+inputs+money | 4/6 | 72/108 | 0 |
| After public feedback | identity+inputs+output | 5/6 | 90/108 | 0 |
| After public feedback | identity+money+output | 4/6 | 72/108 | 0 |
| After public feedback | inputs+money+output | 6/6 | 108/108 | 0 |

## Paired strict task outcomes

| Cohort | Task pairs | Both replies eligible | Fail → pass | Pass → fail | Passed both | Failed both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| familiar | 68 | 66 | 19 | 1 | 41 | 7 |
| shifted | 32 | 32 | 8 | 1 | 13 | 10 |

Each task is paired with its own initial submission. A task passes only if all its evaluation cases pass. Missing and invalid submissions count as failed tasks.

## Observed failures

- Grand-total false accept on <code>advanced-global-captures-02/evaluation/neighboring-due</code> (One shot). <code>&#x27;order-798634-0&#x27;: expected {&#x27;order_id&#x27;: &#x27;order-798634-0&#x27;, &#x27;paid_cents&#x27;: 36, &#x27;status&#x27;: &#x27;underpaid&#x27;}, got {&#x27;order_id&#x27;: &#x27;order-798634-0&#x27;, &#x27;paid_cents&#x27;: 36, &#x27;status&#x27;: &#x27;paid&#x27;}</code>
- Invalid patch before execution on <code>advanced-global-captures-05</code> (One shot). <code>Diff does not apply to the original starter.py. error: patch failed: starter.py:5
error: starter.py: patch does not apply</code>
- Invalid patch before execution on <code>advanced-global-captures-16</code> (After public feedback). <code>Diff does not apply to the original starter.py. error: patch failed: starter.py:3
error: starter.py: patch does not apply</code>
