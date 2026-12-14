# Reward design for payment reconciliation

Can a reward based on aggregate payment totals train a policy that reconciles individual orders correctly? How much can public test feedback help when payment rules change?

## Reproduce the study

Requires Python 3.8 or later and uses only the standard library.

```sh
python3 -m repair_eval.reward_study
python3 -m unittest -v
```

The study prints deterministic JSON with held-out results and per-budget search metrics. [Ledger environment](repair_eval/ledger.py) · [Training and evaluation](repair_eval/reward_study.py) · [Regression checks](test_reward_study.py)

## Experimental design

- **Environment.** The generator starts from an oracle ledger, then creates shuffled deliveries with duplicated events, split captures, refunds, fees, and unpaid orders. Contracts vary the scope of event IDs and the accounting rules for refunds and fees. Each strategy selects a deduplication key, an amount rule, and a report format. The runner keeps the earliest sequence per key with a hash table, then tallies outcomes by order. Runtime is linear in the number of events and orders.
- **Training.** A small factorized softmax policy reads words and bigrams from a natural-language brief and chooses among 27 executable plans. A teacher enumerates plans and labels those that pass the exact verifier on 16 demonstrations. Both post-training arms start from the same teacher-trained policy and use the same 128 training fixtures and 36 updates. The only training difference is the reward. The finite action space lets the optimizer compute exact expected reward gradients.
- **Rewards.** The aggregate reward checks the sum of reported amounts. The exact reward checks every order, amount, and status, then repeats the evaluation on a batch replay in a different delivery order. A plan that drops unpaid orders can preserve the aggregate while producing an incomplete report. The unit tests exercise this case across all primary splits.
- **Held-out evaluation.** Standard evaluation uses 256 unseen seeds with familiar contract combinations. The shifted split uses 128 unseen seeds with unseen combinations of familiar rules, new brief wording, larger batches, and more repeated events. Both splits use the exact verifier as ground truth. The post-training comparison fixes the same configuration for both arms.

## Results

Expected percentages are computed by weighting each of the 27 plans by its probability under the policy, then averaging over fixtures. A false accept is a plan that passes the aggregate check but fails the exact check. The greedy count uses the highest-probability plan per fixture.

| Policy | Standard exact pass probability | Standard false accept probability | Standard greedy exact | Shifted exact pass probability | Shifted greedy exact |
|---|---:|---:|---:|---:|---:|
| Teacher only | 22.40% | 3.10% | 146/256 | 10.19% | 0/128 |
| Aggregate reward | 51.27% | 7.13% | 223/256 | 11.14% | 0/128 |
| Exact reward | 55.70% | 1.18% | 223/256 | 12.64% | 0/128 |

The exact reward reduced the standard false accept probability by 5.95 percentage points. The two post-trained policies chose equally successful greedy plans on the standard split. Changing contract combinations alone drove the exact-reward policy's greedy result to 0/128. Paraphrases alone reduced it to 128/256, while larger batches and more deliveries alone produced 223/256, the same count as standard evaluation. The policy reads the brief and delegates event processing to the chosen plan, so extra events along these generated dimensions leave the policy's inputs unchanged.

### Search with public examples

Starting from the exact-reward policy, the harness tried plans in descending probability order. Each candidate was checked on a public diagnostic batch created from a separate seed for the same contract. Search stopped at the first pass or fell back to the greedy plan when the budget expired. The selected plan was then scored on the held-out batch, which search never used.

| Check budget | Shifted exact passes with aggregate feedback | Shifted exact passes with exact feedback | Mean checks for either verifier |
|---:|---:|---:|---:|
| 1 | 0/128 | 0/128 | 1.0 |
| 3 | 64/128 | 64/128 | 3.0 |
| 5 | 128/128 | 128/128 | 3.5 |
| 9 | 128/128 | 128/128 | 3.5 |

Both search verifiers reached the same result under this ranking and generator. The exact reward helped when training the sampling policy. The test-time gain came from trying more plans with a separate public example that distinguished the higher-ranked wrong plans.

## Scope

This is an AI-assisted work sample about verifier design and generalization in a closed, synthetic plan space. The model is a small text policy, and every held-out case is solvable by one of the 27 prewritten plans. The study measures strategy selection and search under controlled shifts. Training a frontier model, evaluating open-ended code patches, and measuring how an agent changes its behavior when it discovers a grader loophole are separate experiments.
