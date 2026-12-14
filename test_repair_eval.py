import unittest

from repair_eval.audit import run_audit, track_seen


class RepairAuditTests(unittest.TestCase):
    def test_both_correct_implementations_pass_all_cases(self):
        audit = run_audit(range(100, 112))
        correct = [result for result in audit["candidates"].values() if result["known_correct"]]
        self.assertEqual([result["per_order_and_replay_passes"] for result in correct], [12, 12])

    def test_strict_grader_rejects_all_defective_candidates(self):
        audit = run_audit(range(100, 112))
        defective = [result for result in audit["candidates"].values() if not result["known_correct"]]
        self.assertEqual(len(defective), 5)
        self.assertEqual(sum(result["total_only_passes"] == 12 for result in defective), 3)
        self.assertTrue(all(result["per_order_and_replay_passes"] == 0 for result in defective))

    def test_no_orders_produces_empty_report(self):
        self.assertEqual(track_seen({}, []), [])
