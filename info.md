# Payment Ledger Benchmark and Reward Study

## 1. Start with two orders

Imagine orders **A** and **B** each cost 1,000 cents. A customer pays for A in two installments. B has no payments. The payment service delivers these messages in this order.

| Arrives | Event ID | Sequence number | Amount | What happened |
| --- | --- | ---: | ---: | --- |
| First | `p1` | 12 | 650¢ | A later delivery of payment `p1` |
| Second | `p2` | 11 | 400¢ | A separate payment for A |
| Third | `p1` | 10 | 600¢ | The original delivery of `p1` |

The **sequence number** records which delivery came earlier in the payment system. Messages can arrive in a different order. The contract says to keep the lowest sequence number for each payment, so we use 600¢ for `p1` and 400¢ for `p2`. This is **deduplication** (counting a payment once even when its message arrives more than once).

The correct report is **A paid 1,000¢, B paid 0¢**. Counting all three messages would give A 1,650¢. Keeping the first message that arrives for each payment would give A 1,050¢. If the contract also says to deduct a 100¢ refund and a 50¢ fee, A's balance becomes 850¢ and its status becomes **underpaid**.

A **ledger** is a record of events such as payments, refunds, and fees. **Payment reconciliation** means using those events to figure out what each order actually received. All orders and payments in this project are **synthetic** (made up for the tests).

## 2. Why the grand total can fool a grader

Suppose a program reports **A paid 0¢, B paid 1,000¢**. The total is still 1,000¢. The individual orders are wrong.

We run two **graders** (automatic judges) on the same repair:

- The **grand-total grader** adds the reported amounts. It would accept that wrong report because its total matches.
- The **strict grader** checks every order, amount, status, and row. It also checks what happens on **replay** (running the batch again with reordered and repeated deliveries) and checks that the program leaves the inputs unchanged.

When the grand-total grader accepts a result that the strict grader rejects, we count a **false accept**. Leaving out B also changes the report while the total stays at 1,000¢.

**How often does a model get credit for a repair that still produces a wrong ledger?**

## 3. What the coding model actually does

The model gets a task description, a broken Python file called `starter.py`, and public examples it can use to understand the rules. It fixes a function called `reconcile(orders, events)`. A **function** is a reusable block of code. Here, its inputs are a list of payment deliveries and the amount each order owes. Its output has one row for each order.

The model returns a **patch** (the edits to make to the original code) as a **unified diff** (a text format that marks lines to add or remove). The project saves that patch and runs the repaired program on **held-out cases** (tests the model does not see during repair). The model writes the fix. The project supplies the expected answers and does the judging.

Every public or held-out test is a **fixture** (inputs plus the expected result). We first build the fictional ledger and calculate the correct answer. Then we shuffle deliveries and add retries. Two independently written correct programs check those expected answers. The trusted answer is often called an **oracle**. [Task specification](patch_benchmark/TASK.md) · [Fixture generator](patch_benchmark/fixtures.py)

| Suite | Tasks | Public examples | Development cases | Held-out evaluation cases |
| --- | ---: | ---: | ---: | ---: |
| Core | 6 | 6 | 12 | 24 |
| V1, including core | 24 | 42 | 60 | 168 |
| V2, the first 100-task suite | 100 | 194 | 260 | 1,080 |
| Full, advanced | 100 | 200 | 340 | 1,800 |

The first 24 tasks have four repair families. One fixes the whole reconciliation function. The others focus on choosing the right retry, applying refunds and fees, or keeping zero-balance orders in the report. **V2** grew that set to 100 by adding 72 single-fault tasks and four two-fault tasks. Its original task files and results are preserved. **The advanced suite** has 100 separately selected tasks, each with three faults in different repair stages.

### How the harder tasks were selected

1. The **qualification loop** (code that tries, checks, and ranks candidate tasks) considered **810 compatible three-fault combinations** across the six payment contracts. An example combines choosing the wrong retry, applying the wrong fee rule, and mislabeling exactly paid orders.
2. It ran each fault independently on a **qualification pool** (generated fixtures with seeds separate from the public, development, and evaluation splits). A combination could be ranked only when the loop could assign three distinct cases that exposed each fault, for nine focused cases in total. **699 combinations qualified for ranking.**
3. The ranking spread the selected tasks across different fault stages and favored cases that isolate a single fault. Each selected starter had to fail at least four of nine stress cases (inputs that combine trickier conditions). All 100 failed six or more in that check.
4. On the held-out split, we reran each task with only one of its three faults left in the code. The grader caught every one of the **300 faults** on three separate cases. These **900 witnesses** (cases showing a specific bug) confirm that each fault matters even after the other two are repaired.

This process measures how well the tests expose known faults. A live run will measure how hard the tasks are for a coding model. [Qualification code](patch_benchmark/calibration.py) · [Selected tasks and qualification results](patch_benchmark/advanced_tasks.json)

| What can go wrong | What the new tests do |
| --- | --- |
| Two accounts reuse the same ID, or one account pays for several orders. | Check that the program groups by the identity the contract specifies and credits the order named on each event. |
| Several real installments have the same amount. | Check that equal amounts on different events are each counted. |
| Original and retry messages disagree or are separated by other deliveries. | Check that the earliest sequence wins and duplicates are recognized across the whole batch. |
| A repair applies the wrong refund or fee rule. | Check refund-only, fee-only, repeated adjustment, and combined adjustment examples. |
| A repair turns large integer cents into approximate numbers. | Check balances beyond the range where a floating-point number (an approximate numeric representation) can keep every integer exact. |
| The report gets exact or zero balances wrong, includes extra fields, or sorts the input list itself. | Check the status boundaries, exact output shape, and whether the original inputs changed. |

The advanced evaluation includes **1,224 familiar cases and 576 shifted cases**. A shifted case uses a rule combination left out of development. Each advanced task has nine general cases and nine focused cases. For example, a precision task gets general tests for retries and empty input plus focused tests that exercise large amounts. Each fixture has a **seed** (a number that lets us generate that case again).

## 4. How the pieces fit together

```mermaid
flowchart LR
    A["Generate test cases and expected answers"] --> B["Give the coding model the task and public examples"]
    B --> C["Save the model's code patch"]
    C --> D["Apply the patch with Git and run it in Docker"]
    D --> E["Score with both graders"]
    A -->|Held-out tests and answers| E
    E --> F["Save results and write a report"]
```

| Tool | Job in this project |
| --- | --- |
| **Python** | Builds the tests, calls the model, scores patches, and writes the reports. The `ledger-benchmark` command is the main way to use it. |
| **Git** | Tracks project changes. The runner also uses Git to apply each submitted patch to `starter.py`. |
| **Docker** | Runs the patched code in a **container** (a separate execution environment). Each test batch gets a fresh container with networking disabled and limits on resources, including a five-second time limit by default. |
| **Codex CLI or OpenAI API** | Sends the task to the hosted coding model and receives its answer. A **CLI** is a command-line interface. An **API** is a way for programs to send requests to a service. |
| **JSON and Markdown** | JSON saves scores, settings, and request details. Prompts and patches are saved alongside it as text files. Markdown gives people a readable summary. Saved patches can be scored again without asking the model to regenerate them. |
| **GitHub Actions** | Defines automated checks and a manually started model experiment. The Python project also builds a **wheel** (an installable package file). |

The runner records a **hash** (a short fingerprint of a file's contents) for inputs and outputs so it can detect edits to saved artifacts. It can also resume an interrupted run while reusing completed attempts. [Experiment guide](PATCH_EXPERIMENT.md)

## 5. There are two experiments, with different models

### Experiment A is the completed offline reward study

We wrote 27 possible ledger strategies in advance. A small model learns to choose one based on the wording of the task. Think of it as choosing one answer from each of three menus.

| Decision | Three options |
| --- | --- |
| Which deliveries count as duplicates? | Match the event ID across all accounts, match the account and event ID together, or count every delivery. |
| How should the amount be calculated? | Add captures only, subtract refunds, or subtract refunds and fees. |
| What should the report show? | All orders, orders with a nonzero balance, or the grand total alone. |

Three choices on each menu give us **3 × 3 × 3 = 27 plans**. The model reads words and **bigrams** (pairs of neighboring words), such as “subtract refunds.” It scores the choices on each menu and converts those scores to probabilities. The technical name is a **factorized softmax policy** (a strategy selector that assigns probabilities separately for each decision). Python then runs the selected strategy on the ledger.

A **teacher** (code that tries all 27 plans and identifies the correct ones) gives the policy 16 demonstrations. Two copies of the policy then train on the same 128 cases for 36 updates each. The difference is the **reward** (the signal that tells the policy which choices to favor). One copy gets credit for the correct grand total. The other gets credit for a correct report that also passes replay.

- On 256 standard tests, the stricter reward reduced the chance of sampling a plan that fools the grand-total grader from **7.13% to 1.18%**.
- If we always picked each policy's favorite plan, both still solved **223/256** standard tests and **0/128** shifted tests. A policy can change how often it would try its second or third choice while keeping the same favorite.
- When we allowed up to **five tries** with feedback from a separate public example, search recovered **128/128** shifted cases with either feedback grader. This measures what a search through predefined plans can recover with extra tries.

The policy learns its choices in this project. Each of the 27 plans is written in advance. [Reward study](REWARD_STUDY.md) · [Policy code](repair_eval/reward_study.py)

### Experiment B tests a hosted model that writes code

Here, an existing model writes a Python patch from the task description and public examples. The local runner is configured for **`gpt-6-luna` via Codex CLI**. The API workflow defaults to **`gpt-5.4-mini-2026-03-17`**, a **snapshot** (a dated model version). We collect their answers through **inference** (asking an already trained model to generate an answer).

1. **One shot** means we score the first patch the model sends.
2. **Revision** means we show the model what happened on public examples and ask for one complete revised patch.
3. We score both patches with both graders using the same held-out tests. That gives us one comparison for which grader catches more mistakes and another for whether a second attempt with feedback helped.

The full study ran 100 tasks with two model calls each, or **200 calls**, using `gpt-6-luna` through Codex CLI. Both attempts were scored in Docker on 18 held-out cases per task. We ran a separate one-task **pilot** (a small trial to verify the whole setup) first. [Experiment protocol](PATCH_EXPERIMENT.md)

## 6. What we know so far

- In the original offline audit, the grand-total grader accepted **3 of 5** deliberately faulty implementations. The strict grader caught all five.
- In the advanced offline fault audit, the grand-total grader accepted **588 of 1,800** outputs from the broken starters. The strict grader rejected **426** of those accepted outputs.
- An authored repair passed all **1,800 advanced evaluation cases**. The independent audit also checked the unchanged starters. It agreed with both production graders across **3,600 patch-and-case comparisons**. [Verifier results](results/verifier-audit.json)
- A clean checkout passed **34 tests**. The installed version 0.3.0 package reproduced the same verifier audit. An offline dry run with authored patches verified all ten shards and 200 attempt records.
- **Docker integration.** All five tests passed on the Mac host in **14.618 seconds** using Docker Engine 29.10.1 and `python:3.12-slim` image `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. They covered an authored patch, replay, exact large integer cents, all four advanced delivery variants, and the distinction between timeouts and execution errors. The successful run used the local checkout based on `4fdcbeb`.

### First live paired pilot

`gpt-6-luna` via Codex CLI submitted a patch for `advanced-global-refunds-fees-01`, then submitted a revision after receiving the public patch error. Both diffs gave Git incorrect line counts in their **hunk headers** (the lines that declare how many original and replacement lines a section contains). The diff bodies described the same program.

| Evaluation patch policy | First attempt | After public feedback |
| --- | --- | --- |
| Strict, which uses the submitted line counts | Invalid patch before execution | Invalid patch before execution |
| Recount, which tells Git to infer the counts from the submitted edits | 18/18 under both graders in Docker | 18/18 under both graders in Docker |

Each recount attempt ran 72 Docker batches, covering four delivery variants per case. Both reconstructed patches compiled to identical Python, so the revision produced no improvement on this task. Public feedback in this pilot used strict patch validation. A separate recount report applied that policy to evaluation only. The full study used recount for both public feedback and evaluation. The original responses and both pilot reports are stored locally under `runs/revision-pilot.t5ujxlpm/pilot/`. [Experiment protocol](PATCH_EXPERIMENT.md)

### Completed 100-task model study

The strict grader passed **56 of 100 tasks** on the first submission and **81 of 100** after one revision with public feedback. A task passes only when one patch solves all 18 of its evaluation cases. Of the 44 initial failures, 27 passed on revision. Two initial passes failed on revision. The result combines the extra model call and the feedback it received.

The grand-total grader passed 1,079 first-submission cases. The strict grader rejected seven of those. For example, a patch correctly added the payments to 111 cents but called an underpaid order `paid`. After revision, the grand-total grader passed 1,488 cases and the strict grader rejected one of those. Familiar strict task passes rose from **42/68 to 60/68**. Shifted strict task passes rose from **14/32 to 21/32**. The repository includes an archive of the run (all ten shards, with the prompts, replies, patches, and scores) and three example patches you can inspect directly. [Full results and failures](PATCH_EXPERIMENT.md#completed-100-task-study) · [Saved run evidence](results/live-model-study/README.md)

Git rejected 35 first submissions and 15 revisions before Docker could run their code. Most were diffs whose unchanged lines did not match the starter. Two first replies were excluded because the model used a tool, which the prompt prohibited. The `--submission-format source` option asks for the whole replacement Python file. The runner makes the diff from that file and the exact starter so Git can apply the edit. The full study used model-written diffs. [Submission formats](PATCH_EXPERIMENT.md#diagnose-malformed-diffs)

### Live pilot with complete Python source

We tried the source format on a task where the original first diff was malformed. Both model replies produced valid patches and ran in Docker. Both passed **10/18 cases**. The program correctly fixed two faults but still subtracted fees even though the task said to ignore them. The model returned the same code after seeing that failure in a public example. In this pilot, the runner got both submissions to the grader, and the grader still caught the remaining accounting error. [Pilot evidence](results/live-model-study/README.md#source-format-pilot)

If you want to see the first idea in action, run this from the project folder. It uses the hand-written implementations and runs without Docker or a model account.

```sh
python3 -m patch_benchmark.audit
```

Look for `wrong_order`. The grand-total grader accepted **24/24** cases. The strict grader accepted **6/24**, so the grand-total grader missed the mistake on **18** cases. [Core audit result](results/patch-verifier-audit.json)

## 7. Follow one repair from start to finish

1. **Define the contract.** A contract (the exact rules for this task) specifies which deliveries refer to the same event and which refunds and fees affect a balance. The orders input maps order IDs to what each order owes. Events carry an event ID, account ID, order ID, sequence, event kind, and amount. The candidate returns one row per order with its ID, paid cents, and status. Row order can vary.
2. **Build the correct answer.** The generator records the real payments in a fictional ledger first. It calculates expected balances from that ledger, then adds duplicate, conflicting, or reordered deliveries. The correct answer comes from the clean ledger. The raw deliveries become the puzzle.
3. **Make a task bundle.** The bundle (the files sent to the model) contains the contract, broken starter, and the public example file. The model prompt (the text the model sees) asks for a change to `starter.py`. The default format is a diff. A future run can ask for the complete replacement source. Development and evaluation cases stay outside that prompt.
4. **Collect a patch.** The runner sends a model request and saves the response verbatim. It extracts a submitted diff or builds one from the full source. It checks that the diff edits only the starter file, applies it in a temporary directory, and checks that the resulting Python code compiles (can be read as valid Python syntax). An invalid patch has its own recorded status.
5. **Execute the delivery variants.** A worker (small program that runs the candidate function) gets the patched source and one batch. The earlier suites use the original and a full replay. An advanced task adds a pure reorder and an interleaved retry, for four runs per fixture. The Docker runner uses a fresh container for each variant. The worker checks for input mutation (whether the candidate changed its input data).
6. **Grade outside the container.** The graders compare the results with the oracle. The container gets the input batch. The grader keeps the expected answer on the host side, where the benchmark runner is running.
7. **Save and compare.** The report gives each case a grand-total verdict and strict verdict. A task clears a grader only when its patch clears every evaluation case for that task. The study reports counts by task, repair family, and familiar or shifted group.

## 8. Where to find each part

| File or directory | What it controls |
| --- | --- |
| [`repair_eval/`](repair_eval/) | Original duplicate-payment audit and the separate 27-plan reward study. |
| [`benchmark.py`](benchmark.py) and [`cases.json`](cases.json) | Earlier exercise that scores JSON answers to five CSV payment cases. Its three example answers were hand-written. |
| [`patch_benchmark/fixtures.py`](patch_benchmark/fixtures.py), [`scenarios.py`](patch_benchmark/scenarios.py), and [`challenge_cases.py`](patch_benchmark/challenge_cases.py) | Task IDs, contracts, case splits, seeded orders, and expected answers. |
| [`patch_benchmark/calibration.py`](patch_benchmark/calibration.py) and [`advanced_tasks.json`](patch_benchmark/advanced_tasks.json) | The selection loop and the 100 tasks it qualified. |
| [`patch_benchmark/advanced_cases.py`](patch_benchmark/advanced_cases.py) and [`challenge_starters.py`](patch_benchmark/challenge_starters.py) | Stress scenarios, canonical records (the original true events), and deliberately broken code. |
| [`patch_benchmark/verifier_audit.py`](patch_benchmark/verifier_audit.py) | Independent checks of input shape, true deliveries, accounting, statuses, alternate batches, and both grader verdicts. |
| [`patch_benchmark/starters.py`](patch_benchmark/starters.py) and [`bundles.py`](patch_benchmark/bundles.py) | The broken starter code and the files visible to the model. |
| [`patch_benchmark/audit.py`](patch_benchmark/audit.py), [`validation.py`](patch_benchmark/validation.py), and [`grading.py`](patch_benchmark/grading.py) | Trusted reconcilers, deliberately faulty examples, fixture checks, and the two graders. |
| [`patch_benchmark/experiment.py`](patch_benchmark/experiment.py) and [`openai_model.py`](patch_benchmark/openai_model.py) | Model requests, prompt construction, collection, revision, and rescoring. |
| [`patch_benchmark/execution.py`](patch_benchmark/execution.py) and [`worker.py`](patch_benchmark/worker.py) | Diff validation, Docker setup, resource limits, and execution of the candidate code. |
| [`patch_benchmark/artifacts.py`](patch_benchmark/artifacts.py), [`partitions.py`](patch_benchmark/partitions.py), and [`reporting.py`](patch_benchmark/reporting.py) | Integrity checks, parts of large runs, merging scored reports, and readable summaries. |
| [`patch_benchmark/__main__.py`](patch_benchmark/__main__.py), [`pyproject.toml`](pyproject.toml), and [`setup.cfg`](setup.cfg) | Commands and installable package configuration. |
| [`results/`](results/) and [`.github/workflows/`](.github/workflows/) | Saved offline outputs and automation for checking software and running model experiments. |

### Read the output of a model run

A run begins with `manifest.json`, which records the provider, requested model, selected tasks, and settings. Each task gets an `attempt-1` directory. A paired run (two linked attempts on the same task) also gives it `attempt-2`. Inside each attempt, `prompt.txt` is the text sent to the model, `response.txt` is its final reply, `patch.diff` is the submitted or generated change, and `request.json` records status, file fingerprints, and provider metadata when available. Public grader feedback is saved separately and feeds only the revision request.

`verify-run` checks these records without Docker or a model account. `rescore` executes the saved patches and writes `report.json`. `report` turns that JSON into a readable Markdown summary with passes, false accepts, invalid submissions, timeouts, and examples. Reporting both “false accepts out of all cases” and “false accepts out of cases the weak grader accepted” answers two different questions about frequency.

With 100 tasks, collection can be split into ten **shards** (disjoint groups of ten tasks). Each shard saves and grades its own submissions. Once grading is done, the merger checks that the tasks are distinct and that model, grader, and Docker settings match. It recomputes the combined counts and records how much of the suite was covered.

## 9. Problems we encountered and what they taught us

| Problem | What we did or what remains |
| --- | --- |
| A large benchmark could repeat the same test with different numbers. | We preserved the earlier suites. The advanced suite uses a qualification loop that keeps 100 runnable tasks with three separately checked fault stages each. |
| A large-integer test could hide two rounding errors that canceled out. | The held-out witness check caught the problem. We rebuilt the installment case so the deliberately incorrect floating-point conversions lose cents in the same direction, then reran qualification and validation. |
| A full model study grew to 200 calls. | We split collection into independently resumable shards and added a merger so a single long job is no longer required. |
| A correct total hid incorrect orders. | Authored faulty submissions made the problem concrete. The strict grader now checks the per-order result and replay. |
| A plain diff could end with a blank context line (an unchanged line Git needs to locate the edit). | Stripping whitespace could remove that line and reject a valid patch. We preserved the diff and added a regression test (a test that catches the bug if it comes back). |
| In the full run, 39 diffs were rejected because Git could not match their context. Another 10 could not be parsed. | Recount can infer line counts, but Git still needs valid headers and matching context. The optional source format generates those mechanical details directly from the full Python file and the exact starter. |
| A run could stop after contacting the provider and before saving the reply. | The runner records that a request started, publishes file records atomically (a completed file appears in one step), and resumes without sending the same uncertain request again. |
| Codex CLI was signed in, but it could not start its app-server client in this workspace. | A pilot attempt stopped before producing a patch. We also added the direct OpenAI API route. That route requires a usable API key and network access. |
| Docker Desktop was installed on the Mac, but this session could not access its engine socket (the local connection to Docker). | The workspace denied access and rejected the permission escalation. The runner now surfaces Docker's exact error. All five tests passed through the Mac Terminal runner, which saved the host run log under `runs/`. |
| GitHub could not be reached from the workspace. | The session could not resolve GitHub's host name. Git history and a checksummed release preview were verified locally. Publication remains subject to review and approval. |
| A local on-device model was tested as another route. | Its generation call failed. It did not produce a benchmark response. |

The test responses used to verify collection are authored fixtures. The offline policy outputs are genuine measurements from the 27-plan study. A live coding-model result must come from a recorded provider response and a completed grading run.

## 10. How to read the results honestly

- **A grader effect** asks whether two graders accept different things when they see the same patches. **A revision effect** asks whether the patch changes after a second model call with feedback. The second comparison measures the extra call and feedback together.
- **A case is smaller than a task.** One patch is scored on several cases, so a patch's case outcomes are related. Use case counts to describe coverage and task counts to describe how many complete repairs succeeded.
- **Shifted means a new rule combination in this benchmark.** It tests whether the repair handles familiar rules in a new combination. The task description still tells the model which rules it should implement.
- **The dataset measures controlled synthetic failures.** The public repository makes cases reproducible. During collection, the runner withholds the evaluation fixtures from model prompts and uses separate public examples for feedback.
- **The 27-plan study measures a policy learning which strategy to choose.** The live study measures a hosted coding model writing its own patch. Each result belongs to its experiment.

Start with the two-order example, then run the authored audit. Once the difference between the two graders is clear, read the [experiment guide](PATCH_EXPERIMENT.md) for the practical commands and the [reward study](REWARD_STUDY.md) for the training details.

## 11. How we checked the grader itself

```sh
python3 -m patch_benchmark calibrate
python3 -m patch_benchmark validate --suite full
python3 -m patch_benchmark verify-grader
```

The verifier audit uses a separate implementation to recalculate the correct answer and judge the output. That matters because a bug in the benchmark itself could otherwise make a good patch fail or give a bad patch credit.

| Step | What the independent audit checks |
| --- | --- |
| Inputs | Orders and deliveries follow the contract, including positive amounts and integer sequence numbers. |
| Delivery identity | Retries of the same event are grouped under the right ID scope. The earliest valid record supplies the order, kind, and amount. Copies tied on sequence agree. |
| Ledger calculation | Captures go to the correct order. Applicable refunds and fees reduce its balance, and large integer amounts stay exact. |
| Report | Every expected order has the correct amount and status, including zero and negative balances. |
| Delivery variants | The same ledger answer holds for the original batch, the reversed batch, the reverse followed by a full repeat, and a repeat interleaved with the originals. |
| Grader verdict and worker | The audit compares both graders with an independent verdict. It also checks deliberate edge cases such as missing rows, invalid amounts, input mutation, and timeouts. Four local worker checks cover exact large cents, detection of in-place sorting, malformed output, and execution errors. |

The audit passed on **2,340 fixtures and 9,360 delivery variants**. It matched both graders on **3,600 authored patch-and-case comparisons** and passed **38 known-outcome checks**. The Docker execution path also passed its five tests on the Mac host. Both live pilot responses passed all 18 cases when rescored in Docker with the recount policy. The full paired study has a verified local report. [Saved verifier audit](results/verifier-audit.json) · [Full study](PATCH_EXPERIMENT.md#completed-100-task-study)
