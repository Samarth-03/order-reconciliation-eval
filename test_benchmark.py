import json
import unittest

from benchmark import DEFAULT_CASES, grade_directory, grade_response, render_prompt


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(DEFAULT_CASES.read_text(encoding="utf-8"))

    def test_reference_answers_pass(self):
        for case_id, case in self.cases.items():
            with self.subTest(case=case_id):
                self.assertEqual(grade_response(json.dumps(case["expected"]), case["expected"]), [])

    def test_amount_assigned_to_wrong_order_fails(self):
        case = self.cases["wrong-order"]
        swapped = [
            {"order_id": "B1", "paid_cents": 0, "status": "unpaid"},
            {"order_id": "B2", "paid_cents": 1000, "status": "paid"},
        ]
        errors = grade_response(json.dumps(swapped), case["expected"])
        self.assertIn("Wrong paid_cents for B1: expected 1000", errors)

    def test_duplicate_order_fails(self):
        expected = self.cases["no-payments"]["expected"]
        self.assertIn("Duplicate order C1", grade_response(json.dumps(expected * 2), expected))

    def test_false_is_not_accepted_as_zero_cents(self):
        expected = self.cases["no-payments"]["expected"]
        response = json.dumps([{**expected[0], "paid_cents": False}])
        self.assertIn("Wrong paid_cents for C1: expected 0", grade_response(response, expected))

    def test_empty_and_invalid_responses_fail(self):
        expected = self.cases["no-payments"]["expected"]
        self.assertIn("Missing order C1", grade_response("[]", expected))
        self.assertIn("Response is not valid JSON", grade_response("here is the report", expected))

    def test_prompt_includes_inputs_without_reference_output(self):
        prompt = render_prompt(self.cases["split-payment"])
        self.assertIn("A1,600", prompt)
        self.assertNotIn(json.dumps(self.cases["split-payment"]["expected"][0]), prompt)

    def test_hand_written_examples_report_pass_fail_and_missing(self):
        report = grade_directory(self.cases, DEFAULT_CASES.parent / "examples" / "hand-written")
        self.assertEqual((report["passed"], report["failed"], report["missing"]), (1, 2, 2))


if __name__ == "__main__":
    unittest.main()
