from collections import Counter
from dataclasses import replace
import unittest

from patch_benchmark.audit import REFERENCES, run_audit
from patch_benchmark.bundles import bundle, task_digest
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.grading import strict_issues, total
from patch_benchmark.partitions import parse_shard, partition
from patch_benchmark.validation import validate_suite
from patch_benchmark.verifier_audit import known_verdict_checks, verify_input_and_oracle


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

    def test_full_suite_validates_every_starter_and_reference(self):
        validation = validate_suite("full")
        self.assertEqual(validation["tasks"], 100)
        self.assertEqual((len(SUITES["v1"]), len(SUITES["v2"])), (24, 100))
        self.assertEqual(validation["splits"], {
            "public": {"familiar": 136, "shifted": 64},
            "development": {"familiar": 340},
            "evaluation": {"familiar": 1224, "shifted": 576},
        })
        self.assertEqual(len(validation["fault_witnesses"]), 100)
        for task_id, faults in validation["fault_witnesses"].items():
            self.assertEqual(set(faults), set(TASKS[task_id].faults))
            self.assertEqual(len(faults), 3)
            self.assertTrue(all(len(witnesses) == 3 for witnesses in faults.values()))

    def test_advanced_bundle_excludes_private_oracle_and_probes(self):
        task_id = "advanced-global-refunds-fees-01"
        public = bundle(task_id)["examples.json"]
        cases_for_task = list(cases("evaluation", task_id))
        self.assertEqual(len(cases_for_task), 18)
        self.assertTrue(all(case.id not in public for case in cases_for_task))
        self.assertNotIn('"canonical"', public)
        self.assertNotIn('"interleaved_retry"', public)

    def test_known_grader_verdicts_cover_each_runtime_stage(self):
        checks = known_verdict_checks()
        for phase in ("original", "replay", "reordered", "interleaved_retry"):
            self.assertFalse(checks[f"{phase}_timeout"]["strict_pass"])
            self.assertFalse(checks[f"{phase}_input_mutation"]["strict_pass"])
            self.assertTrue(checks[f"{phase}_input_mutation"]["aggregate_pass"])
        self.assertEqual(checks["wrong_only_on_reorder"], {"aggregate_pass": True, "strict_pass": False})

    def test_independent_oracle_rejects_corrupted_postings(self):
        task = TASKS["advanced-global-refunds-fees-01"]
        case = next(cases("evaluation", task.id))
        with self.assertRaisesRegex(ValueError, "earliest delivery"):
            verify_input_and_oracle(replace(case, canonical=case.canonical[1:]), task, Counter())

    def test_original_pilot_task_keeps_its_fingerprint(self):
        self.assertEqual(
            task_digest("global-refunds-fees"),
            "6ad2f23b7a9892eb92f21effb8069308c19006061a0e69be0191867cfb62ed03",
        )

    def test_full_suite_shards_cover_all_tasks_without_overlap(self):
        shards = [partition(SUITES["full"], parse_shard(f"{index}/10")) for index in range(1, 11)]
        self.assertEqual([len(shard) for shard in shards], [10] * 10)
        flattened = [task_id for shard in shards for task_id in shard]
        self.assertCountEqual(flattened, SUITES["full"])
        with self.assertRaises(ValueError):
            parse_shard("0/10")
        with self.assertRaises(ValueError):
            partition(SUITES["core"], parse_shard("1/8"))

    def test_strict_output_format_and_integer_cents(self):
        row = {"order_id": "a", "paid_cents": 0, "status": "unpaid"}
        self.assertIsNone(total([{**row, "paid_cents": False}]))
        self.assertTrue(strict_issues([{**row, "paid_cents": False}], [row]))
        self.assertTrue(strict_issues([{**row, "extra": "field"}], [row]))
        self.assertTrue(strict_issues([row, row], [row]))


if __name__ == "__main__":
    unittest.main()
