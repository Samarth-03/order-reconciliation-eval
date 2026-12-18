# Controlled feedback analysis

Requested model `gpt-6-luna` via `codex-cli`. Coverage was 100/100 tasks and 300 planned model calls.

## Matched comparison of revisions

| Cohort | Task pairs | Feedback scheduled first | Only feedback passed | Only no feedback passed | Both passed | Both failed | Strict pass difference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all | 100 | 50 | 2 | 2 | 96 | 0 | +0.0 pp |
| familiar | 68 | 34 | 2 | 1 | 65 | 0 | +1.5 pp |
| shifted | 32 | 16 | 0 | 1 | 31 | 0 | -3.1 pp |

Both revisions start from the same initial reply. The difference is the strict task pass rate with feedback minus the rate without feedback. Missing and invalid submissions count as failures.

## Submission outcomes and token use

| Arm | Strict task passes | Other strict failures | Invalid patches | Call failures | Tasks with a false accept | Calls with usage | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One shot | 98 | 2 | 0 | 0 | 0 | 100/100 | 1,734,224 | 32,391 |
| After public feedback | 98 | 2 | 0 | 0 | 1 | 100/100 | 1,815,281 | 32,459 |
| Revision without feedback | 98 | 2 | 0 | 0 | 0 | 100/100 | 1,773,751 | 32,428 |

## Matched outcomes by initial result and call order

| Group | Tasks | Only feedback passed | Only no feedback passed | Both passed | Both failed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial submission passed | 98 | 0 | 2 | 96 | 0 |
| Initial submission failed | 2 | 2 | 0 | 0 | 0 |
| Feedback scheduled first | 50 | 0 | 2 | 48 | 0 |
| Feedback scheduled second | 50 | 2 | 0 | 48 | 0 |
