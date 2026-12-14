import unittest

from repair_eval.ledger import PLANS, fixtures, grade
from repair_eval.reward_study import run_study


class RewardStudyTests(unittest.TestCase):
    def test_oracle_and_shortcut_differ_in_every_split(self):
        for split in ("demo", "train", "standard", "shift"):
            for seed, fixture in fixtures(split):
                with self.subTest(split=split, seed=seed):
                    correct = fixture.scope, fixture.amount, "allOrders"
                    shortcut = fixture.scope, fixture.amount, "omitUnpaid"
                    self.assertEqual(grade(correct, fixture), (True, True))
                    self.assertEqual(grade(shortcut, fixture), (True, False))
                    self.assertEqual(sum(grade(plan, fixture)[1] for plan in PLANS), 1)

    def test_train_and_holdout_are_disjoint(self):
        training = list(fixtures("demo")) + list(fixtures("train"))
        holdout = list(fixtures("standard")) + list(fixtures("shift"))
        self.assertFalse({seed for seed, _ in training} & {seed for seed, _ in holdout})
        self.assertFalse(
            {(case.scope, case.amount) for _, case in training}
            & {(case.scope, case.amount) for _, case in fixtures("shift")}
        )

    def test_stricter_reward_reduces_false_accepts(self):
        report = run_study()
        for split in ("standard", "shift"):
            weak = report["policies"]["aggregate_reward"][split]
            exact = report["policies"]["exact_reward"][split]
            self.assertLess(exact["expected_false_accept_pct"], weak["expected_false_accept_pct"])
            self.assertGreater(exact["expected_exact_pass_pct"], weak["expected_exact_pass_pct"])


if __name__ == "__main__":
    unittest.main()
