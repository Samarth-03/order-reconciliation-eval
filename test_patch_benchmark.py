import unittest

from patch_benchmark.audit import REFERENCES, run_audit
from patch_benchmark.fixtures import TASKS, cases
from patch_benchmark.grading import strict_issues, total


class PatchBenchmarkTests(unittest.TestCase):
    def test_split_counts_and_held_out_combinations(self):
        splits = [list(cases(name)) for name in ("public", "development", "evaluation")]
        self.assertEqual([len(split) for split in splits], [6, 12, 24])
        all_cases = [case for split in splits for case in split]
        self.assertEqual(len({case.seed for case in all_cases}), len(all_cases))
        self.assertEqual(len({case.id for case in all_cases}), len(all_cases))
        self.assertTrue(all(TASKS[case.task_id].cohort == "familiar" for case in splits[1]))
        self.assertEqual(sum(TASKS[case.task_id].cohort == "shifted" for case in splits[2]), 8)

    def test_two_independent_references_agree_with_oracle_on_every_split(self):
        for split in ("public", "development", "evaluation"):
            for case in cases(split):
                for reference in REFERENCES:
                    with self.subTest(case=case.id, reference=reference.__name__):
                        for replay in (False, True):
                            report = reference(TASKS[case.task_id], **case.inputs(replay))
                            self.assertEqual(strict_issues(report, case.expected), [])

    def test_audit_catches_each_fault_and_has_a_replay_only_failure(self):
        audit = run_audit()["candidates"]
        for report in audit.values():
            self.assertEqual(report["strict_pass"] == 24, report["reference"])
        for name in ("wrong_order", "omit_unpaid", "wrong_status"):
            self.assertEqual(audit[name]["aggregate_pass"], 24)
        replay_only = audit["first_arrival"]["first_false_accept"]
        self.assertFalse(replay_only["strict_issues"])
        self.assertTrue(replay_only["replay_issues"])

    def test_strict_output_format_and_integer_cents(self):
        row = {"order_id": "a", "paid_cents": 0, "status": "unpaid"}
        self.assertIsNone(total([{**row, "paid_cents": False}]))
        self.assertTrue(strict_issues([{**row, "paid_cents": False}], [row]))
        self.assertTrue(strict_issues([{**row, "extra": "field"}], [row]))
        self.assertTrue(strict_issues([row, row], [row]))


if __name__ == "__main__":
    unittest.main()
