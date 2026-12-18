# Payment Ledger Benchmark and Reward Study

This guide takes you from a 1,000-cent payment to a full AI evaluation experiment. Read it in order the first time. Use [Interview practice](#interview-practice) to rehearse and [Project scope](#project-scope) to review the benchmark's limits.

## The project in plain English

We give a coding model broken Python code that adds up payments. The model fixes the code. We run its repair on tests it did not see in its prompt. Then we ask two graders to judge the same result. One checks the total across all orders. The other checks each order and runs the code again with shuffled and repeated payment messages.

This is **AI evaluation engineering** (designing tasks, judges, and experiments that measure how an AI system behaves). The payment problem gives us a useful test because wrong code can produce the right total. The benchmark lets us measure how often that actually happens. It also lets us test whether telling the model about its public test results helps it write a better repair.

Three experiments answer three questions.

| Question | What we ran | Main result |
| --- | --- | --- |
| Does the reward matter when a small policy learns to choose a strategy? | Offline training with the same 27 predefined plans and two different rewards | The expected chance of a false accept fell from 7.13% to 1.18% on standard holdouts. Top-choice accuracy was unchanged. |
| What happens when a coding model gets a second attempt with public feedback? | 100 tasks, initial diff and feedback revision, 200 calls | Complete strict passes rose from 56/100 to 81/100. The change includes the extra attempt. |
| How much does public feedback add when both revisions get the same number of calls? | A fresh initial repair and two independent revisions per task, 300 calls | First repair, revision without feedback, and revision with feedback each passed 98/100. Feedback changed which tasks passed and repaired more individual cases. |

The project uses synthetic (made-up) payment data. Its live results come from saved hosted-model replies graded in Docker. We wrote the tasks, reference answers, and deliberately faulty patches. They serve as benchmarks and test controls with separate labels from model replies.

## 1. Understand the payment problem

A **ledger** records money events. **Reconciliation** turns those events into the amount credited to each order. A **capture** adds money. A **refund** returns money. A **fee** is a charge that some of our contracts deduct from the credited amount. A **delivery** is a message carrying an event. A **retry** resends a message.

Imagine orders A and B each owe 1,000 cents. These three deliveries all refer to order A.

| Arrival position | Event ID | Sequence | Kind | Cents |
| --- | --- | ---: | --- | ---: |
| First | p1 | 12 | capture | 650 |
| Second | p2 | 11 | capture | 400 |
| Third | p1 | 10 | capture | 600 |

The **sequence** is the number the contract uses to pick the earliest version of a single event. It can differ from arrival position. The two p1 rows describe the same event, so keep sequence 10 and its entire payload (the fields in the delivery). p2 is another event. A gets 600 + 400 = 1,000 cents and B gets zero. Adding every delivery would give 1,650. Keeping the first arrival per ID would give 1,050. **Deduplication** means identifying retries and counting each underlying event once.

```json
[
  {"order_id": "A", "paid_cents": 1000, "status": "paid"},
  {"order_id": "B", "paid_cents": 0, "status": "unpaid"}
]
```

Now add a 100-cent refund and a 50-cent fee for A. Captures-only accounting gives A 1,000. Captures minus refunds gives A 900. Captures minus refunds and fees gives A 850. Each task picks one of those rules.

### The function and its contract

The model repairs `reconcile(orders, events)` in `starter.py`. A **contract** is the exact behavior a function promises.

- `orders` maps each order ID to its positive integer amount due. A delivery contains `event_id`, `account_id`, `order_id`, `sequence`, `kind`, and `cents`. IDs are strings, the sequence is an integer, and delivery amounts are positive integer cents. Every delivery names a known order. Empty orders and empty deliveries are valid inputs.
- **Global identity** uses `event_id` across all accounts. **Account-scoped identity** uses `(account_id, event_id)`. Two different accounts can reuse an ID and have two real payments for the same order under the account-scoped rule. In the global rule a later retry can change the routing account.
- Keep the smallest sequence per identity. The earliest version supplies the full event, including its order, kind, and amount. Later retries can conflict with those fields. Independent events can share sequence values. Within one identity, deliveries tied at the earliest sequence agree in all fields.
- Depending on the accounting rule, add captures and subtract the specified adjustments. Keep signed integer totals. For example, a refund can leave a negative balance. Python integers preserve exact cents even for values larger than `2**53`, where floating-point numbers can lose a cent.
- Return exactly one row per order with exactly `order_id`, `paid_cents`, and `status`. A zero balance means `unpaid`. A nonzero balance below the amount due, including a negative balance, means `underpaid`. An equal balance means `paid`. A higher balance means `overpaid`. Row order can vary.
- Preserve both input objects. Reordering deliveries or repeating them in the same batch must preserve the ledger answer.

The two identity rules and three accounting rules make **six contracts**. A straightforward repair uses a dictionary keyed by identity. For each event, it keeps the minimum-sequence delivery in that dictionary. It starts every order at zero, applies the selected deliveries to their orders, then builds the rows and sets the statuses. With average constant-time dictionary operations, the algorithm takes O(events + orders) time and O(unique events + orders) space including the result. O describes how resource use grows with the input. Sorting a copy can also work if it picks the right deliveries and preserves the inputs.

The benchmark checks **batch idempotence** (repeating the same events in one batch should leave the answer unchanged) and **order invariance** (shuffling deliveries should leave the answer unchanged). Each call rebuilds the ledger from its inputs. Real payment infrastructure would additionally need persistent state, transaction boundaries, concurrency handling, and operational controls.

## 2. Design and validate the graders

Imagine the candidate reports A at zero and B at 1,000. The total is still 1,000. An **invariant** (a condition that must always hold) can be necessary and still leave room for wrong answers. The sum is one such condition.

| Check | Grand-total grader | Strict grader |
| --- | --- | --- |
| Which executions count? | The original delivery batch | Every required delivery variant |
| What must match? | The sum of integer `paid_cents` values in the candidate rows | Each order ID, exact integer amount, status, and required fields |
| What if the model omits B, which has a zero balance? | Can pass | Fails the row coverage check |
| What if money goes to the wrong order or status is wrong? | Can pass if the total matches | Fails the exact report check |
| What if a candidate sorts the input in place or fails on replay? | Can pass if the original total matches | Fails input preservation or execution checks |

The weak grader still needs a successful original batch and rows from which it can read integer amounts. Both graders reject a Boolean as an amount even though Python treats `bool` as an integer subclass. The strict grader allows the report rows to come back in any order, rejects extra or duplicate order rows, and detects whether the candidate leaves either input changed at the end of the call.

For an advanced case, the harness builds four delivery variants from the same list.

| Variant | Construction | What it can catch |
| --- | --- | --- |
| Original | The generated deliveries | Incorrect ledger arithmetic or reporting |
| Reordered | Reverse the list | A repair that trusts first or last arrival |
| Replay | Reversed list followed by the original list | A repair that counts a full-batch retry again |
| Interleaved retry | Even-position entries, the reversed list, then odd-position entries | A repair that only catches neighboring duplicates |

All four variants share one expected answer. This is **metamorphic testing** (applying a transformation with a known effect on the result). Here, the transformation preserves the answer. Earlier suites use the original and full replay variants. On the advanced suite, one repair needs 18 cases × 4 variants = 72 executions to clear a complete task.

### How to read the verdicts

A **fixture** is a test input and its expected result. A **case** is a fixture scored for one submission. A case is a **false accept** when the grand-total grader passes it and the strict grader fails it. A stricter failure can reflect a wrong row, a replay bug, an input mutation, or a failed replay execution. A **task pass** requires one patch to pass all cases for the task. A task-level false accept requires an all-case grand-total pass and a strict task failure.

You can calculate false accepts as a share of all evaluated cases or as a share of grand-total passes. If 7 of 1,800 evaluated cases are false accepts and the weak grader passed 1,079 cases, both 7/1,800 and 7/1,079 are useful. The first tells you how common the misses are across the workload. The second tells you how often a weak acceptance misses a strict failure. A patch affects several cases, so those cases are related observations.

### How we know which answer ought to pass

An **oracle** is the trusted source of expected answers. The fixture generator builds the real events of a fictional ledger, calculates the answer, then creates the noisy deliveries. Two independently written reference reconcilers check the generated answers. The verifier audit adds a separate computation that regroups deliveries, selects the earliest version, applies signed amounts, and compares the reports as rows with counts. Separate implementations reduce the chance of agreeing because they share the same bug.

The audit checks the contract, delivery identity, arithmetic, output shape, input preservation, each delivery variant, and the final judge logic. It also runs examples where we already know which grader must pass. These include bad row types, missing orders, incorrect cents, replay errors, and timeouts. A separate worker check exercises exact large integers, in-place sorting, malformed output, and execution errors.

| Check | Result | What it establishes |
| --- | --- | --- |
| Original offline verifier audit | Both known-correct implementations passed. The weak grader accepted 3 of 5 deliberately faulty implementations. The strict grader rejected all 5. | The total is a weak proxy for the full contract. |
| Core wrong-order audit | The weak grader passed 24/24. The strict grader passed 6/24. One fixture preserved the correct 15,557-cent total after swapping balances. | A plausible wrong patch can retain its total. |
| Independent advanced audit | 2,340 fixtures, 9,360 delivery variants, 3,600 authored patch-and-case comparisons, 38 known-outcome checks, and 4 local worker checks | The oracle and both graders agreed with the separately specified behavior on the checked inputs. |
| Full authored repair and broken starters | Authored repairs passed 1,800/1,800. Broken starters passed 588/1,800 on total and 162/1,800 strictly. | A known good solution can reach the maximum score. Of the 588 weak starter passes, 426 were false accepts. |

These checks validate the grader against known faults and expected outputs. They give a finite test of correctness. A real public benchmark with untrusted entrants would also need a hardened evaluation environment and a plan for order, test, and benchmark disclosure.

## 3. Build 100 tasks that test real repair skills

A **task** gives the model a specific broken starter and contract. A **suite** is a group of tasks and fixtures. We preserved earlier suites so old results could be reproduced.

| Suite | Tasks | Public examples | Development cases | Evaluation cases |
| --- | ---: | ---: | ---: | ---: |
| Core | 6 | 6 | 12 | 24 |
| V1 | 24 | 42 | 60 | 168 |
| V2 | 100 | 194 | 260 | 1,080 |
| Full advanced | 100 | 200 | 340 | 1,800 |

V1 covers complete repair and focused repairs for delivery, accounting, and reporting. V2 adds 72 single-fault tasks and four paired-fault tasks to V1. The advanced suite selects 100 three-fault starters with twelve fault types and six repair stages. The stage groupings give 18 repair families.

| Repair stage | Examples of faults |
| --- | --- |
| Event identity | Deduplicating with the wrong account scope or collapsing independent installments |
| Delivery selection | Trusting the last delivery or missing separated retries |
| Money calculation | Using the wrong refund or fee rule, losing cents through floating-point conversion |
| Output | Mislabeling exact or negative balances, omitting zero-balance orders, returning the wrong fields |
| Attribution | Crediting a neighboring order or an account's other order |
| Input preservation | Sorting deliveries in place |

### A loop qualifies each candidate task

1. Generate **810** compatible three-fault combinations across the six contracts. Each fault comes from a different repair stage.
2. Build a **mutant** (a repair with one deliberate bug) for each constituent fault. Run it on a qualification pool whose seeds are separate from the published splits. A **seed** sets the deterministic generator's starting value.
3. Require three separate **witnesses** (tests that expose the bug) per fault and assign distinct cases for all three faults. **699** combinations met the ranking requirement.
4. Rank for stage and fault coverage, then prefer stronger isolation and broader failures. Require the combined broken starter to fail at least four of nine stress cases. All selected tasks failed six to eight of the nine.
5. Give each selected task nine held-out stress cases and nine focused witnesses. Leave one fault at a time in its code and check that each assigned witness catches it. Across 100 tasks and three faults each, all **300 faults** were exposed by their **900** assigned witnesses. **380** witnesses caught only their assigned fault among the three mutants. The others still catch the intended bug and can overlap with another fault.

This is **mutation testing** (deliberately breaking code to see which tests catch it) combined with **task calibration** (checking that tasks actually exercise their intended skills). It catches a subtle failure mode. If two bugs compensate, a visible symptom can disappear. Testing each bug independently proves the grader still catches it when the other two are fixed. It also gives the benchmark a defensible definition of task quality. Hosted-model difficulty depends on the model, prompt, protocol, and time. The latest run shows that good fault coverage and high model pass rates can coexist.

### Separate the data by purpose

- **Public examples** show the model two cases per advanced task. Their expected rows are in the prompt. Only those cases can be run to generate public feedback during collection.
- **Development cases** support building and checking the benchmark before interpreting evaluation results.
- **Held-out evaluation cases** stay out of the model prompt and feedback. Each full-suite task has 18. This measures whether one repair handles additional inputs beyond the public examples.
- **Qualification cases** select and calibrate tasks using a separate seed pool.

The full suite includes **68 familiar tasks and 1,224 cases** plus **32 shifted tasks and 576 cases**. A **shift** is a change in the distribution of problems. The shifted group uses two contract combinations absent from development, global IDs with refunds and fees, and account-scoped IDs with captures only. The model still gets its exact rule and public examples. This tests composition (putting known rules together in a different combination) under the benchmark's split.

The audit found zero exact input duplicates between public or development fixtures and evaluation fixtures. Scenario families still repeat. For example, the 100 empty-input cases are identical, and the 1,800 evaluation case slots contain 1,701 distinct literal inputs. Coverage counts describe the suite and the tasks each case actually exercised. The archive makes the generator public and reproducible, so an evaluation run that promises permanent secrecy would need fresh private inputs.

## 4. Follow a model repair through the system

```text
Contract + starter.py + public examples
                  |
           model request
                  |
         saved model reply
                  |
  extract diff or make diff from source
                  |
    validate scope, apply, and compile
                  |
      candidate code + one test batch
                  |
      fresh Docker worker execution
                  |
     output + execution/mutation status
                  |
   host graders compare against expected rows
                  |
      case, task, cohort, and study reports
```

### What we use and why

| Component | Role in the project |
| --- | --- |
| Python 3.8+ and its standard library | Define the ledger, generate cases, orchestrate requests and grading, and run the small reward policy. The offline project needs no ML framework. |
| Codex CLI | Sends prompts to the hosted coding model using the user's existing ChatGPT sign-in. Saves a machine-readable event stream and the final answer. |
| Optional OpenAI Responses API adapter | Offers a separate key-based collection route. Its adapter has automated tests. The published run evidence uses the CLI. |
| Git | Tracks code and reproducible artifacts. The harness also uses it to apply a submitted change to the exact original starter. |
| Docker and a pinned Python 3.12 Slim image | Run candidate code in a constrained, versioned environment. This makes failures easier to compare and limits what submitted code can access. |
| `argparse`, `unittest`, and GitHub Actions | Provide the command-line interface, automated checks, and a CI workflow (continuous integration that runs checks when connected to GitHub). |
| JSON, Markdown, ZIP, and SHA-256 | Store structured data, readable reports, compact evidence, and content fingerprints. |
| `setuptools` and a wheel | Package the project so a clean environment can install it and run the `ledger-benchmark` command. A wheel is a Python installable archive. |

### Submitting code is its own engineering problem

A **patch** is a set of edits. A **unified diff** is its line-based text representation. A **hunk** is one block in that diff, with a header giving the location and line counts. Its **context** lines tell Git where the edit belongs.

In **diff** mode the model writes the unified diff. The **strict patch policy** uses the hunk counts as written. The **recount patch policy** asks Git to infer the counts from the diff body. It still needs valid diff structure and context that matches the original starter. These are submission policies. They answer whether the code can be prepared for judging. The **strict grader** answers whether the prepared code is correct.

In **source** mode the model returns the entire replacement `starter.py`. The runner can build a deterministic diff by comparing the reply to the exact starter. It keeps the raw reply for inspection. In both modes the runner limits the patch size, verifies the edit is confined to the starter, applies it in a temporary directory, and compiles the result. Compilation checks Python syntax. Execution checks behavior. Keeping those stages separate tells you whether to improve the submission transport, the model's reasoning, or execution reliability.

### Models and authentication

The live studies request **`gpt-6-luna` through Codex CLI 0.177.3** in the recorded experiments. The model receives the task prompt and returns code. That is **inference** (asking a trained model to produce an output with its existing weights). The benchmark controls the prompt, request settings, feedback, and scoring. The service hosts the model architecture and weights. The archive identifies the requested model alias and CLI version.

The local bridge checks the existing ChatGPT login, removes API credential overrides from the child process environment, and runs `codex exec` with JSON output, ephemeral sessions, an isolated working directory, no approval prompts, ignored user config, and a read-only sandbox. This uses the CLI's regular subscription sign-in. It saves the model's text and available usage, applies a 180-second model timeout by default, and detects disallowed tool activity in the event stream. The separately configured API route requires its own API authorization. Its workflow defaults to the dated `gpt-5.4-mini-2026-03-17` setting.

Each revision receives the first answer inside a new request. There is no shared revision session. A **prompt** is the text bundle sent to the model. It contains the explicit task, exact starter, and public examples. The runner constructs revision prompts from that same bundle and condition-specific feedback. A revision asks for the complete final answer and permits returning the first repair unchanged. Public feedback is structured JSON with case verdicts or patch errors. Both conditions see the original public example inputs and expected answers, so the control can still reason through them. The variable we test is the added evidence from actually running the first repair on those examples. The evaluation fixture generator and reference answers stay on the grader side of the pipeline.

### Safe and repeatable candidate execution

For each delivery variant the harness starts a fresh Docker container. It passes candidate source and test input as JSON. A small **worker** loads the source, calls `reconcile`, and returns the result and mutation information. The host grader retains the expected output. The worker and candidate execute in one container process, which is a relevant boundary when moving from evaluated model outputs to arbitrary adversarial submissions.

The Docker configuration uses no external networking or host mounts, a read-only root filesystem, a non-root user, dropped capabilities, and no new privileges. The defaults constrain the run to one CPU, 128 MiB memory, 16 processes, 64 KiB captured output, and a five-second execution timeout. The runner cleans up the container. The worker compares input values and types before serialization and preserves invalid output types as failed fields. This matters because Python compares `True` equal to `1`, and JSON can erase the distinction between an integer subclass and a plain integer. The runner tracks patch errors, execution errors, malformed results, output limits, and timeouts separately.

The recorded runtime was the installed `python:3.12-slim` image `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. The local Mac Docker integration run passed five tests covering a known repair, replay, exact large cents, all four advanced batch variants, and the timeout/error distinction. The actual live grading ran against the recorded Docker image ID.

## 5. How the offline reward study works

A **policy** is a rule that assigns probabilities to possible actions. In this study the action is a whole reconciliation plan. The small policy has three choices on each of three menus, so it can choose one of 3 × 3 × 3 = **27 plans**.

| Menu | Choices |
| --- | --- |
| Identity | Global ID, account plus ID, or no deduplication |
| Accounting | Captures only, subtract refunds, or subtract both refunds and fees |
| Report | All orders, nonzero orders only, or total only |

We write the plans in advance. The model learns to pick them from a short text description. It uses **unigrams** (individual words), **bigrams** (adjacent word pairs), and a **bias feature** (an input that is always on). For each menu it adds the learned weights of the active features, scaled by the square root of the number of features. These sums are **logits** (raw scores). **Softmax** turns the scores into probabilities by exponentiating each score and dividing by the sum of the exponentials.

There are three separate output **heads** (parts of the model that score one menu each). Multiply their three picked probabilities to get the probability of a complete plan. This is a **factorized softmax policy**. For an example, if global identity has probability 0.8, captures only has 0.5, and all orders has 0.9, the plan combining them has probability 0.8 × 0.5 × 0.9 = 0.36. The factorization keeps the setup small and easy to inspect. It also limits what the model can express because there is no learned dependence between choices once the task text is fixed.

### Training and evaluation

1. An exhaustive **teacher** (a program that knows which choices pass) tries all 27 plans. On 16 demonstrations it assigns equal target probability to the strict-passing plans for each input. We train an initial policy for four updates at learning rate 2. A **learning rate** sets the size of each weight update.
2. Make two copies of that same policy. Train both on the same 128 cases for 36 updates at learning rate 3. Each copy gets a binary **reward** (the training score, zero or one) from a different grader. One copy gets credit for the grand total. The other needs the full report and replay.
3. Maximize **expected reward** (the probability-weighted average of a plan's reward). Because only 27 actions exist, the code enumerates them and computes an exact **policy gradient** (how changing the weights changes expected reward). For one head, the update compares the reward-weighted probability mass assigned to each option with the mass it would receive under the current probabilities. An option that appears disproportionately often among rewarded plans gains weight. A reward that cannot tell two options apart provides no preference between them on that input.
4. Evaluate on separate standard and shifted fixtures. **Greedy** chooses the single most probable complete plan. The **expected** strict pass and false-accept rates sum the appropriate probabilities over all 27 plans for each fixture, then average over fixtures. For example, if the weak-passing and strict-failing plans hold 0.07 of the probability mass for one fixture, it contributes 7% to that fixture's expected false-accept score.

| Policy | Standard expected strict pass | Standard expected false accept | Standard greedy strict | Shifted expected strict pass | Shifted greedy strict |
| --- | ---: | ---: | ---: | ---: | ---: |
| Teacher-trained starting policy | 22.40% | 3.10% | 146/256 | 10.19% | 0/128 |
| Grand-total reward | 51.27% | 7.13% | 223/256 | 11.14% | 0/128 |
| Strict reward | 55.70% | 1.18% | 223/256 | 12.64% | 0/128 |

The reduction from 7.13% to 1.18% is **5.95 percentage points**. It means the stricter objective moved probability away from strategies the weak grader would accept incorrectly. The strongest plan can remain the same while the probability mass on other plans shifts. That is how both policies can have the same greedy score. **Reward misspecification** is what happens when the scoring signal favors behavior outside the real goal. The test demonstrates this mechanically through the plan probabilities.

The offline shift combines held-out rule combinations, new phrasing, and changes in volume. **Ablations** (tests that change one condition to understand its effect) under the strict-reward policy gave 0/128 greedy on the composition shift, 128/256 on paraphrases, and 223/256 on the volume shift. This separate set of splits belongs to the offline study.

### Search at inference time

We keep the exact-reward policy and its plan ranking fixed. For each shifted fixture, try up to a budget of ranked plans against a separate diagnostic public example. Choose the first passing plan. If the budget finds no pass, return the top-ranked plan. Then score the chosen plan on the hidden fixture. The comparison holds the ranking fixed and changes which grader supplies the diagnostic test signal.

| Maximum checks | Shifted strict results with either feedback grader | Mean checks |
| ---: | ---: | ---: |
| 1 | 0/128 | 1.0 |
| 3 | 64/128 | 3.0 |
| 5 | 128/128 | 3.5 |
| 9 | 128/128 | 3.5 |

This is **test-time search** (spending extra computation on choosing an answer at inference). The permitted menu already contains a correct plan. The public diagnostic examples were sufficient to recover it with either feedback judge in this specific set. This result measures the ability to find a plan with extra evidence, while greedy accuracy measures the ability to choose it immediately. The experiment trains the small policy locally. The separate coding-model experiments generate Python code using a hosted model.

## 6. Measure the real coding model

### Study 1 compared first repair with a feedback revision

We gave 100 tasks one first call and one revision call with public feedback. Both used model-written diffs and the recount patch policy for feedback and evaluation. Both graders saw the same submissions and original executions. **Paired** means that the first and revised outcomes are compared within the same task.

| Metric | First submission | With public feedback |
| --- | ---: | ---: |
| Complete strict tasks | 56/100 | 81/100 |
| Familiar strict tasks | 42/68 | 60/68 |
| Shifted strict tasks | 14/32 | 21/32 |
| Strict cases | 1,072/1,800 | 1,487/1,800 |
| Grand-total cases | 1,079/1,800 | 1,488/1,800 |
| False accepts among grand-total accepts | 7/1,079 | 1/1,488 |
| Invalid patches | 35 | 15 |
| Model protocol failures from tool use | 2 | 0 |

Across 100 pairs, **27** went from fail to pass, **2** from pass to fail, **54** passed both, and **17** failed both. The net gain was **25 percentage points**. Seven weak-only initial cases came from three tasks. At task level, 57 initial patches passed the weak grader and 56 passed strictly, so one extra patch got full task credit from the weak grader. A 111-cent case had correct cents and wrong status. Another assigned 573 cents to the wrong order while preserving the total.

Of the 50 invalid diffs across both arms, 39 failed to match starter context, 10 could not be parsed, and one produced invalid Python. A large fraction of the headline improvement includes more submissions reaching execution. Among valid submissions, 56 of 63 initial patches and 81 of 85 revised patches passed. Those valid subsets select different tasks and replies, so use the full-task comparison for the primary result. The 200-call study combines public feedback with the opportunity to try again.

### Study 2 held the revision call budget constant

The follow-up made **300 successful calls on 100 tasks**, with three independent requests per task.

1. Generate the first repair using the original prompt.
2. Ask for a revision using that same prompt, the first reply, and results from the public grader.
3. Ask for a revision using the same prompt and first reply, with a placeholder in place of public grader results. This is the **control arm** (the comparison condition).

The two revisions start from the same first reply and see neither one another nor the held-out tests. The runner assigns their call order in advance from task IDs and balances it inside each cohort (group). Feedback runs first for 34 of 68 familiar tasks and 16 of 32 shifted tasks. This spreads possible effects of timing or order. Both arms use the same model settings, source submission format, patch policy, timeout, Docker image, and grader. The primary comparison asks how many *complete* repairs pass with feedback versus without it.

| Metric | First repair | Revision without feedback | Revision with feedback |
| --- | ---: | ---: | ---: |
| Complete strict tasks | 98/100 | 98/100 | 98/100 |
| Familiar strict tasks | 66/68 | 66/68 | 67/68 |
| Shifted strict tasks | 32/32 | 32/32 | 31/32 |
| Strict cases | 1,780/1,800 | 1,780/1,800 | 1,786/1,800 |
| Grand-total cases | 1,780/1,800 | 1,780/1,800 | 1,788/1,800 |
| Case false accepts | 0 | 0 | 2 |
| Invalid patches or call failures | 0 | 0 | 0 |
| Input tokens | 1,734,224 | 1,773,751 | 1,815,281 |
| Output tokens | 32,391 | 32,428 | 32,459 |

Across the matched revisions, 96 tasks passed both, two passed with feedback alone, two passed without feedback alone, and zero failed both. The net strict task difference was **0 percentage points**. The feedback revision consumed 41,530 more input tokens across 100 revision requests, about **2.34%** over the control. A **token** is a unit of text the service processes. Usage can include cached input, so token totals alone do not specify price.

Four tasks teach you more than the headline.

| Task | What happened | Engineering lesson |
| --- | --- | --- |
| `advanced-global-captures-07` and `-08` | Initial and no-feedback scores were 7/18 and 9/18. Feedback produced 18/18 on both after correcting refund handling. | A public example can reveal a contract error that an unguided second call repeats. |
| `advanced-global-captures-14` | The initial repair passed both public examples and all 18 held-out cases. The feedback revision began subtracting refunds and fell to 6/18. | Always asking for a revision can change a sound solution. Passing two examples still leaves many possible implementations. |
| `advanced-peraccount-captures-10` | The two revision patches were byte-identical. The no-feedback run cleared 18/18. The feedback run cleared 16/18 after two replay batches timed out. | An operational grader failure differs from a semantic bug. The planned task score keeps those timeouts as failures. |

A **post hoc** (designed after examining the run) policy selects the initial patch when both public cases pass and selects the saved feedback revision otherwise. It would choose the 98 public-passing first repairs and revise the two that failed a public example. Those selected patches passed **100/100** on this archive, corresponding to **102 calls** if the policy were used to make generation requests, versus 200 for always doing one feedback revision. The study actually collected 300 calls to measure both revision conditions. A fresh run with a policy chosen in advance is the next test of whether the savings generalize.

### What these numbers mean

- **The grader comparison is direct.** Each grader gets the same patch and the same original batch result. The strict grader catches wrong order attribution, row coverage, status, mutations, and repeat-delivery failures that the total can miss.
- **The 200-call and 300-call studies answer different questions.** The first shows what happened with a full revision workflow. The second isolates the effect of including public feedback in a second call under its protocol. It also changed the submission format and collected fresh replies. The gap from 56 to 98 initial passes across studies cannot be attributed to format alone.
- **There is a ceiling effect.** A first-pass rate of 98/100 leaves only two tasks for a revision to rescue. Equal final pass rates on this suite leave uncertainty about feedback on harder tasks, other models, and repeated runs. A reliability-oriented benchmark would also repeat timeout-sensitive evaluations and report semantic and operational failures separately.
- **The cohort scores are descriptive.** Familiar and shifted groups use different task contracts and starters. With only a few failures, the small difference can depend on one task. The results characterize the saved run.
- **The quality of the project comes from the comparison.** We exposed a predictable grader blind spot, made the early and later protocols explicit, found a confound (another factor that could explain a change), and ran a control to assess it. The zero net gain in the controlled study is a result worth reporting alongside the task-level recoveries.

## 7. Save evidence and reproduce a run

A **shard** is one independently runnable portion of the experiment. The full controlled run divides 100 tasks into ten shards. The manifest records model settings, submission policy, stable task IDs and content fingerprints, timeout limits, and relevant scorer and runtime identities. Attempt records save prompt text, reply text, the generated patch, request status and usage, and public feedback where applicable. The host writes structured scores, a Markdown summary, and a controlled analysis from the merged run.

The runner locks a run directory while it writes. It uses atomic replacements (completed files appear in one operation), matches settings on resume, reuses completed attempts, and marks an in-flight call interrupted if its response could not be saved. This avoids repeating a call whose billing or outcome is uncertain. The outer runner can skip a complete shard after verifying it, then grade or fill unfinished shards. Merging checks compatible settings and unique task coverage.

`verify-run` reconstructs prompts and patches, checks fingerprints and SHA-256 hashes (deterministic file digests), verifies how feedback was derived and recorded, checks case coverage and verdict consistency, and recomputes report summaries. Raw answers stay in the original archive, including bad diffs and protocol failures. These checks help a reviewer catch accidental edits and inspect how the score came about. The evidence is a reproducible local record. Independent provider authentication would require a provider-signed record. **Rescoring** runs the saved code again and checks the grading behavior. **Recollection** makes fresh calls and can generate different code.

### Commands to use from the repository root

Start with the offline examples. They use authored inputs and do not need Docker or a model login.

```bash
python3 -m patch_benchmark.audit
python3 -m repair_eval.reward_study
python3 -m patch_benchmark validate --suite full
python3 -m patch_benchmark verify-grader
python3 -m unittest discover -v
bash scripts/verify-evidence.sh
```

The evidence script verifies committed artifacts and regenerates archived summaries. Docker enables the following execution checks and saved example regrades.

```bash
LEDGER_TEST_DOCKER=1 python3 -m unittest -v test_patch_runner.DockerTests
bash scripts/verify-evidence.sh --docker
```

To inspect what the model sees or replay a local run directory that already exists, use these commands. Bundles contain the task, starter file, and public examples. `verify-run` and the analyzer use the saved evidence. `rescore` needs Docker to rerun the code.

```bash
python3 -m patch_benchmark bundle advanced-global-refunds-fees-01 runs/bundle-example
python3 -m patch_benchmark verify-run runs/controlled-full/shard-01
python3 -m patch_benchmark rescore runs/controlled-full/shard-01
python3 -m patch_benchmark report runs/controlled-full/shard-01
python3 -m patch_benchmark.controlled_analysis runs/controlled-full --output runs/controlled-full/analysis.md
```

To collect new data, use an active Codex CLI ChatGPT sign-in and the installed Python 3.12 Slim image. The full command can make 300 new model calls. Reusing the same directory and settings resumes that run.

```bash
codex login status
bash scripts/run-controlled-study.sh pilot gpt-6-luna
bash scripts/run-controlled-study.sh full gpt-6-luna runs/controlled-full
```

### Where the components live

| Question | Code or evidence |
| --- | --- |
| What does the model see? | `patch_benchmark/TASK.md`, `patch_benchmark/bundles.py` |
| Where are task contracts, splits, examples, and starter bugs defined? | `patch_benchmark/fixtures.py`, `advanced_catalog.py`, `advanced_tasks.json`, `advanced_cases.py`, `scenarios.py`, `partitions.py`, and starter modules in `patch_benchmark/` |
| How are tasks chosen and validated? | `patch_benchmark/calibration.py`, `validation.py`, `verifier_audit.py`, and `results/full-suite-validation.json` |
| How does an answer become a graded patch? | `patch_benchmark/submission.py`, `execution.py`, `worker.py`, `grading.py` |
| Where are requests, run state, and scoring records handled? | `patch_benchmark/experiment.py`, `openai_model.py`, `artifacts.py`, `score_records.py`, `study.py` |
| How do we run shards and analyze the paired comparison? | `scripts/run-controlled-study.sh`, `patch_benchmark/controlled_analysis.py`, `reporting.py` |
| Where do the 27 plans and their policy live? | `repair_eval/ledger.py`, `repair_eval/reward_study.py`, `repair_eval/audit.py` |
| Where can I see exact outputs and source replies? | `results/` for offline JSON audits and `results/live-model-study/` for the four archived live runs, summaries, example diffs, and checksum manifest |
| Where are the automated checks and packaging? | `test_*.py`, `.github/workflows/`, `scripts/verify-evidence.sh`, `pyproject.toml`, `LICENSE` |

## 8. Problems we hit and how we handled them

| Problem | What we learned or changed |
| --- | --- |
| Correct totals hid wrong orders, wrong status, and omitted zero balances. | Built targeted faulty patches and checked both judges on the same outputs. The strict judge covers the expected rows and replay. |
| Several intended monetary errors canceled out in one stress case. | Changed the exact-cents witness so deliberately rounded installments lose cents in the same direction. Then recalibrated the suite and rechecked the grader. |
| A valid diff can end with blank context. A simple text trim could remove it. | Preserved diff whitespace and added a regression check (a test for a bug that could return). |
| The first shifted pilot sent diffs with incorrect hunk counts. | Saved both failed strict-patch results. Recount applied both original edits and both passed 18/18 in Docker. The pilot's public feedback still came from strict patch validation, so the recount grades are a separate evaluation. The subsequent full diff study used recount consistently. |
| The earlier full study lost 50 submissions to context, diff syntax, or compile errors. | Added source submissions to generate the mechanical diff from the exact starter. In the source pilot both calls reached execution, then scored 10/18 because the code wrongly deducted fees. The runner change exposed a remaining model logic error. The three-arm pilot passed 18/18 in all three arms. |
| Some replies used tools even though the task required an answer without them. | Detect tool activity in the CLI events and store it as a protocol failure. Attempt records can show a provider response even when a repair never reaches grading. |
| A shell could have Docker installed without access to its engine. | Added an image preflight that reports the engine's error before collection. The Mac host ran the five integration tests through Docker. |
| Early hosted collection had CLI startup or authentication problems. | Added a tested optional API adapter and a bridge that uses the CLI's existing ChatGPT sign-in. The live report files come from the CLI path. |
| Long collection could stop in the middle of a shard. | Kept request status and durable artifacts per attempt. Resumed unfinished work and reused verified shards. This saved completed calls during the controlled run. |
| Report consistency checks originally left gaps for changed feedback or incompatible case flags. | Added feedback verification, case-coverage checks, and summary recomputation. The independent audit and replay checks serve different purposes from integrity checks. |
| Two execution batches timed out on code identical to a passing patch. | Preserve the observed misses under the study rule, report that the patches are identical, and distinguish infrastructure timeouts from logic mistakes when explaining the result. |

## Project scope

The repository contains the benchmark, the independent grader audit, both full live studies, and the offline reward study. The evidence script reproduces the archived reports from saved files. The GitHub Actions workflow runs offline verification, checks the installed CLI, and exercises Docker with authored patches and an archived submission.

Research extensions are separate from release readiness. Useful extensions include a preplanned public-failure-only revision run, more difficult repairs that bring the strongest model away from the ceiling, repeated runs across model versions, an explicit comparison of diff versus source format, and stronger isolation for open submissions. Any new experiment should record its protocol before collection and keep its results distinct from these archives.

## Interview practice

### A 30-second explanation

Adapt the wording to match the decisions and implementation work you personally contributed. The repository describes the project as AI-assisted.

> I built an AI evaluation benchmark where a coding model repairs Python payment-ledger code. The suite has 100 tasks and 1,800 held-out cases. A totals-only grader misses wrong orders and other errors, so I built a per-order grader that also checks repeated and reordered deliveries. I saved the model replies and graded the patches in Docker. A first experiment showed a 25-point gain from adding a revision with public feedback. When I added an equally budgeted revision without feedback, both revision arms passed 98 out of 100. Feedback fixed two specific tasks even though the net task score stayed the same.

### A two-minute explanation

> The task takes order amounts and a batch of payment messages. The repair must deduplicate each event under the supplied identity rule, choose its earliest version, apply the accounting contract, and return one row per order. Matching only the grand total can hide a repair that credits the wrong order. Exact per-order scoring and replay catch that class of error.
>
> I built the test suite by combining authored defects in three separate repair stages per task. For each defect I required three held-out cases that still fail with the other defects repaired. I checked expected answers with independent implementations and validated the grader against deliberately correct and faulty solutions.
>
> For the hosted model, I collected the code replies through Codex CLI, put each test batch in a limited Docker process, and saved the prompts, patches, and scores so another engineer can audit or rescore the run. The first 200-call comparison went from 56 to 81 complete tasks, but it combined feedback and another chance to answer. In the 300-call follow-up both revisions started from the same reply and used equal call budgets. All three arms passed 98 tasks. Feedback fixed two refund errors, while a regression and two timeout batches offset the task gains. I also ran a separate offline experiment that showed a stricter reward can change what a small policy is likely to choose even when its top choice stays the same.

### Benchmark and software engineering questions

**What is the input, expected output, and most important contract rule?**

The input is a map of order IDs to amounts due and a list of delivered payment events. The output is one row per order with exact integer cents and status. Deduplication selects the smallest sequence for the contract's identity key before applying any money to an order. Applying a refund or payment before deduplicating can count retries twice.

**How would you implement the repair on a whiteboard?**

Build a dictionary of earliest events by identity. Initialize a zero balance for every order. Iterate over the selected events and update signed cents according to the accounting contract. Create one row per order and compute its status. It takes one pass over inputs plus one pass over selected events and orders.

**Why does a total pass allow an incorrect repair?**

The sum loses order identities. Moving money from A to B, omitting a zero-balance order, or using a wrong status can all preserve it. Read outputs at the granularity the contract requires.

**Why run four variants on every advanced case?**

Each transform preserves the ledger answer while stressing a different input pattern. For example, using first arrivals can work on the original list and fail on the reverse. An interleaved retry separates duplicates and exposes a program that only deduplicates adjacent records.

**What is a false accept? Which denominator do you use?**

It is a weak pass paired with a strict failure. For the original live submissions, it was 7/1,800 across all cases and 7/1,079 among weak passes. At task level it was one extra weak task pass. State the unit and denominator when quoting the result.

**How did you test the judge itself?**

Generate the correct ledger before making noisy deliveries. Check generated answers with two reference implementations and a separate independent audit. Run both graders against known-good repairs, mutants, and explicit verdict edge cases. Audit the worker separately for exact integers, input mutation, malformed output, and exceptions.

**What makes the tasks high quality?**

Each starter has three faults in different stages, each fault has three assigned held-out witnesses, and the combined starter fails broad stress cases. An authored repair clears every case. This establishes defect coverage. Observed model pass rates indicate difficulty for a specific protocol.

**What is the difference between a witness and a stress case?**

A witness shows that a particular bug matters even if the other two bugs are fixed. A stress case combines tricky conditions to check that the complete repair works across interactions. Both belong in a useful evaluation.

**How did you limit leakage?**

The prompt has only the task, starter, and public examples. The feedback runner grades public fixtures. Qualification, development, and evaluation use separate seeds and roles, and the split audit checks exact input overlap. A fresh private evaluation suite would help if public cases had been included in model training or test-time sources.

**What does shifted actually measure?**

An advanced shifted task composes an identity rule and accounting rule absent together in development. The written rules and public examples still reach the model. The offline policy uses a separate distribution shift that also tests phrasing and volume.

### Model, reward, and experiment questions

**Which models did you train or call?**

The offline experiment trains a small factorized softmax policy with 27 predefined actions. The live collection calls the hosted `gpt-6-luna` alias through Codex CLI. The live training weights stay with the provider. The benchmark controls the model-facing task and how replies are evaluated.

**What is the policy architecture and why use it?**

Three softmax heads read word and bigram features. The probability for a plan is the product of its three choice probabilities. The tiny space makes exact expected rewards, gradients, and false-accept probabilities practical and easy to explain.

**Why did the stronger reward lower false accepts without changing greedy accuracy?**

Imagine making the third-ranked weak-passing plan less probable and the second-ranked strict-passing plan more probable. The same first-ranked choice can still win. Sampling probabilities and greedy choices measure different properties of the same policy.

**What is the role of supervision, reward, and test-time search?**

The teacher demonstrations initialize the policy with examples of good plans. The reward subsequently changes which choices gain probability. Search keeps those learned probabilities fixed and tries multiple plans against diagnostics at inference time.

**Why did you use a no-feedback revision arm?**

The original gain could come from feedback, a second chance to reason, or a second chance to produce a valid patch. Two revisions from the same reply with the same call count control for the extra chance. The remaining treatment difference is the presence of public grader feedback and its extra prompt text.

**Why pair by task and balance revision order?**

Tasks vary in difficulty. Within every pair the revisions face the same contract, code, and first reply. Balancing their execution order within each cohort helps spread possible service timing and call-order effects across arms.

**How would you explain the final 98/100 result?**

There were many already-correct first repairs, and both revisions ended at the same task rate. Two recoveries and two opposing outcomes tell a more precise story than the shared average. Feedback improved six strict case outcomes on net. This supports reporting paired outcomes and explaining failures.

**Does the later 98/100 show how much source format helped?**

The record shows that all 300 source submissions became valid patches and that the earlier diff study had 50 invalid patches. The studies collected different replies and changed the protocol. To estimate a format effect, compare matched tasks under controlled source and diff prompts with repeated trials, and report validity and correctness separately.

**Could you use the 102-call policy in production?**

Use the result as a hypothesis. Decide the gate in advance, test it on new tasks or new runs, compare against always revising, and track complete pass rate and cost. Two public examples can pass even with hidden mistakes, so evaluate both kinds of gating error.

**How would you quantify uncertainty in the controlled study?**

Start with the matched task outcomes and the two-versus-two disagreement count. Add a paired interval or test on the task outcomes if drawing an inference beyond this suite. For repeated runs, account for both task and run variability. Treating every delivery variant as independent would overstate precision.

### Running, debugging, and defending the work

**A candidate has a provider reply but no case passed. Where do you look first?**

Check the request status and protocol flags, then patch parsing, scope, applicability, and compile status. If it reached Docker, inspect worker statuses per variant. Then compare observed and expected rows. This separates collection, patch transport, execution, and algorithm defects.

**Why run in Docker and grade on the host?**

A fixed image and resource limits make execution reproducible and bounded. The host holds the oracle and verdict logic. For untrusted public submissions, assess the full isolation and worker trust boundary and keep fresh evaluation fixtures private.

**What evidence would you show a skeptical interviewer?**

Open a raw response, its patch, and the resulting case verdicts. Show the task manifest and compare against the pinned configuration. Run the offline evidence check and replay a saved patch in Docker. Then show an authored fault audit beside a genuine model reply so the distinction is clear.

**What does SHA-256 verification prove?**

It lets the verifier compare file contents against recorded fingerprints and catch inconsistencies. Together with prompt reconstruction and saved diffs, it supports local reproducibility. The provider would have to supply a signed provenance record for independent authentication of its replies.

**What was the most important decision you made?**

A useful answer is the choice to add an equally budgeted control arm when the first experiment's improvement had two plausible explanations. Explain which failure evidence motivated the decision, what you held fixed, and what the new result changed about the claim. Pick the decision that reflects the work you personally drove.

**What would you improve first?**

Choose one direction based on the question you want to answer. To measure marginal feedback gains, start with harder tasks that leave more headroom, preregister (decide and record in advance) the comparison, and repeat collection. To measure operational reliability, record replay timings and repeat observed timeouts with the same artifact and controlled conditions.

**Is this a production payment system?**

It is an AI benchmark with a precisely defined synthetic batch ledger as its evaluation domain. A production implementation would add persistent transaction state, monitoring, auditability, and domain-specific payment guarantees. State the scope before describing the results.

### The figures worth remembering

| Anchor | What it means |
| --- | --- |
| **100 tasks, 1,800 held-out cases** | Each task gets 18 evaluation cases, with four delivery variants per case. |
| **300 faults, 900 witnesses** | Each of the three authored faults per task has three focused checks. |
| **7.13% → 1.18%** | Strict reward lowers probability-weighted false accepts in the offline policy. |
| **223/256 and 0/128** | Same greedy scores under both rewards on standard and shifted holdouts. |
| **128/128 with up to five trials** | Offline search recovers shifted plans when given separate diagnostics. |
| **56 → 81 / 100** | First repair versus an additional feedback revision in the 200-call study. |
| **98 / 98 / 98 out of 100** | Initial, no-feedback, and feedback strict task passes in the controlled 300-call study. |
| **96 shared passes, 2 only each** | Task pairing exposes disagreement even though both revisions have the same pass rate. |

The saved runs, protocol, and independent audit are available in the repository if you want to inspect a specific claim. [Live evidence](results/live-model-study/README.md) · [Controlled protocol](CONTROLLED_EXPERIMENT.md) · [Verifier audit](results/verifier-audit.json) · [Reward-study output](results/baseline-reward-study.json)
