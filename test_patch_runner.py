from contextlib import redirect_stdout
from copy import deepcopy
import difflib
from io import StringIO
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from patch_benchmark.__main__ import main
from patch_benchmark.artifacts import verify_run
from patch_benchmark.bundles import PACKAGE, bundle
from patch_benchmark.controlled_analysis import load_study, markdown_analysis
from patch_benchmark.execution import DockerSandbox, InvalidPatch, SandboxError, apply_patch, read_limited
from patch_benchmark.experiment import CodexModel, collect, diff_from_source, extract_patch, rescore, score_patch
from patch_benchmark.fixtures import TASKS, cases
from patch_benchmark.partitions import merge_reports
from patch_benchmark.reporting import markdown
from patch_benchmark.starters import focused_starter
from patch_benchmark.study import FEEDBACK, INITIAL, NO_FEEDBACK, controlled_orders


TASK = "global-captures"
STARTER = bundle(TASK)["starter.py"]
AUTHORED_REPAIR = STARTER.replace(
    "    for event in events:\n",
    '    seen = set()\n'
    '    for event in sorted(events, key=lambda delivery: delivery["sequence"]):\n'
    '        if event["event_id"] in seen:\n'
    "            continue\n"
    '        seen.add(event["event_id"])\n',
)


def diff(source, file="starter.py", starter=STARTER):
    return "".join(difflib.unified_diff(
        starter.splitlines(keepends=True), source.splitlines(keepends=True),
        fromfile="a/" + file, tofile="b/" + file,
    ))


class AuthoredTestSandbox:
    """Run only the authored test programs through the worker protocol."""

    image_id = "unit-test-process"
    timeout = 5

    def run(self, source, inputs):
        authored_sources = {
            AUTHORED_REPAIR,
            AUTHORED_REPAIR.replace("in totals.items()\n", "in totals.items() if paid\n"),
        }
        if source not in authored_sources:
            raise AssertionError("unexpected test source")
        output = subprocess.run(
            [sys.executable, str(PACKAGE / "worker.py")],
            input=json.dumps({"source": source, "inputs": inputs}),
            capture_output=True, encoding="utf-8", timeout=self.timeout, check=True,
        )
        return {"status": "ok", **json.loads(output.stdout)}


class ScriptedTestModel:
    """Return authored responses for the collection and rescore unit test."""

    provider = "authored-test"
    settings = {}
    model = "unit-test-script"
    version = "unit-test-version"
    command = ["unit-test-script"]

    def __init__(self):
        self.prompts = []

    def request(self, prompt):
        self.prompts.append(prompt)
        source = AUTHORED_REPAIR
        if len(self.prompts) == 1:
            source = source.replace("in totals.items()\n", "in totals.items() if paid\n")
        return {"status": "ok"}, "```diff\n" + diff(source) + "```"


class RunnerTests(unittest.TestCase):
    def test_chatgpt_codex_uses_the_saved_login_without_key_overrides(self):
        event = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "authored reply"}})
        mode = subprocess.CompletedProcess(["codex", "login", "status"], 0, "", "Logged in using ChatGPT\n")
        api_mode = subprocess.CompletedProcess(mode.args, 0, "", "Logged in using an API key\n")
        version = subprocess.CompletedProcess(["codex", "--version"], 0, "codex-cli test\n", "")
        completed = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}})
        reply = subprocess.CompletedProcess(["codex", "exec"], 0, event + "\n" + completed, "")
        partial = subprocess.CompletedProcess(reply.args, 0, event, "")
        overrides = {name: "unit-test-placeholder" for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")}
        with patch.dict(os.environ, overrides), patch("patch_benchmark.experiment.shutil.which", return_value="codex"):
            with patch("patch_benchmark.experiment.subprocess.run", side_effect=[mode, version, reply]) as run:
                model = CodexModel("unit-test-model", require_chatgpt=True)
                request, text = model.request("synthetic public prompt")
            with patch("patch_benchmark.experiment.subprocess.run", return_value=partial):
                incomplete, partial_text = model.request("synthetic public prompt")
            with patch("patch_benchmark.experiment.subprocess.run", return_value=api_mode):
                with self.assertRaisesRegex(RuntimeError, "ChatGPT sign-in is required"):
                    CodexModel("unit-test-model", require_chatgpt=True)
        self.assertEqual(run.call_args_list[0].args[0], ["codex", "login", "status"])
        self.assertTrue(all(not (overrides.keys() & call.kwargs["env"].keys()) for call in run.call_args_list))
        self.assertEqual(model.settings, {"authentication": "chatgpt"})
        self.assertEqual((request["status"], text), ("ok", "authored reply"))
        self.assertEqual((incomplete["status"], partial_text), ("model_incomplete", "authored reply"))

    def test_worker_preserves_type_errors_across_json_transport(self):
        inputs = {"orders": {"a": 1}, "events": []}
        source = """
from enum import IntEnum

class Amount(IntEnum):
    one = 1

def reconcile(orders, events):
    orders["a"] = True
    return [{"order_id": "a", "paid_cents": Amount.one, "status": "paid"}]
"""
        result = subprocess.run(
            [sys.executable, str(PACKAGE / "worker.py")],
            input=json.dumps({"source": source, "inputs": inputs}),
            capture_output=True, encoding="utf-8", timeout=5, check=True,
        )
        output = json.loads(result.stdout)
        self.assertTrue(output["mutated_inputs"])
        self.assertIsNone(output["report"][0]["paid_cents"])

    def test_verify_run_checks_saved_report_against_collection(self):
        model, sandbox = ScriptedTestModel(), AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            collect(model, root, [TASK], 1, None)
            report = rescore(root, sandbox)
            path = root / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 1})
            report["arms"][INITIAL]["tasks"][TASK]["model_request"]["usage"] = {"input_tokens": 0}
            path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "scored request differs from the saved request"):
                verify_run(root)

    def test_run_codex_grades_and_saves_a_verified_report(self):
        model = ScriptedTestModel()
        model.settings = {"authentication": "chatgpt"}
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            argv = ["ledger-benchmark", "run-codex", "--model", model.model, "--task", TASK, "--attempts", "3", str(root)]
            with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as stdout, \
                    patch("patch_benchmark.__main__.CodexModel", return_value=model) as make_model, \
                    patch("patch_benchmark.__main__.DockerSandbox", return_value=AuthoredTestSandbox()):
                main()
            make_model.assert_called_once_with(model.model, require_chatgpt=True)
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 3})
            report = json.loads((root / "report.json").read_bytes())
            self.assertEqual(report["arms"][FEEDBACK]["tasks"][TASK]["summary"]["strict_pass"], 4)
            self.assertEqual(report["arms"][NO_FEEDBACK]["tasks"][TASK]["summary"]["strict_pass"], 4)
            summary = (root / "summary.md").read_text(encoding="utf-8")
            self.assertEqual(stdout.getvalue(), summary)
            self.assertIn("Authentication used the local ChatGPT sign-in.", summary)

    def test_bundle_contains_only_public_cases(self):
        public = json.loads(bundle(TASK)["examples.json"])
        self.assertEqual([example["case_id"] for example in public], [f"{TASK}/public/mixed"])
        evaluation_ids = [case.id for case in cases("evaluation", TASK)]
        self.assertFalse(any(case_id in bundle(TASK)["examples.json"] for case_id in evaluation_ids))

    def test_patch_must_apply_and_change_only_the_starter(self):
        proposal = extract_patch("```diff\n" + diff(AUTHORED_REPAIR) + "```")
        self.assertEqual(apply_patch(proposal, STARTER), AUTHORED_REPAIR)
        for rejected in ("", diff(AUTHORED_REPAIR, "grader.py"), diff(STARTER + "\nx =\n")):
            with self.subTest(patch=rejected):
                with self.assertRaises(InvalidPatch):
                    apply_patch(rejected, STARTER)

    def test_malformed_hunk_counts_keep_the_git_diagnostic(self):
        malformed = (
            "--- a/starter.py\n+++ b/starter.py\n@@ -1,2 +1,2 @@\n"
            "-amount = 1\n+amount = 2\n"
        )
        with self.assertRaisesRegex(InvalidPatch, "Git could not parse the unified diff"):
            apply_patch(malformed, "amount = 1\n")

    def test_recount_allows_bad_hunk_counts_with_matching_starter_context(self):
        patch = (
            "--- a/starter.py\n+++ b/starter.py\n@@ -1,2 +1,2 @@\n"
            "-amount = 1\n+amount = 2\n"
        )
        self.assertEqual(apply_patch(patch, "amount = 1\n", patch_policy="recount"), "amount = 2\n")
        with self.assertRaisesRegex(InvalidPatch, "does not apply"):
            apply_patch(patch, "amount = 9\n", patch_policy="recount")
        with self.assertRaisesRegex(InvalidPatch, "submit one text diff for starter.py"):
            apply_patch(patch.replace("starter.py", "grader.py"), "amount = 1\n", patch_policy="recount")

    def test_patch_extraction_preserves_blank_context_rows(self):
        before, after = "amount = 1\n\n", "amount = 2\n\n"
        patch = "".join(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile="a/starter.py", tofile="b/starter.py",
        ))
        self.assertTrue(patch.endswith(" \n"))
        self.assertEqual(apply_patch(extract_patch(patch), before), after)

    def test_source_collection_builds_a_patch_and_preserves_the_provider_reply(self):
        first_source = AUTHORED_REPAIR.replace("in totals.items()\n", "in totals.items() if paid\n")
        first_reply = ("```python\n" + first_source + "```\n").replace("\n", "\r\n")

        class SourceModel(ScriptedTestModel):
            def request(self, prompt):
                self.prompts.append(prompt)
                reply = first_reply if len(self.prompts) == 1 else AUTHORED_REPAIR.rstrip("\n")
                return {"status": "ok"}, reply

        model = SourceModel()
        sandbox = AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            manifest = collect(model, root, [TASK], 2, sandbox, submission_format="source")
            first = root / TASK / "attempt-1"
            self.assertEqual((first / "response.txt").read_bytes(), first_reply.encode("utf-8"))
            self.assertEqual(apply_patch((first / "patch.diff").read_text(), STARTER), first_source)
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 2})
            with self.assertRaisesRegex(ValueError, "changed settings: submission_format"):
                collect(model, root, [TASK], 2, sandbox, resume=True)
            collect(model, root, [TASK], 2, sandbox, submission_format="source", resume=True)
            report = rescore(root, sandbox)
        self.assertEqual(manifest["submission_format"], "source")
        self.assertEqual(report["submission_format"], "source")
        self.assertIn("complete replacement Python source", model.prompts[1])
        self.assertIn("missing order", model.prompts[1])
        self.assertNotIn("/evaluation/", model.prompts[1])
        self.assertEqual(len(model.prompts), 2)
        self.assertEqual(report["arms"]["one_shot"]["tasks"][TASK]["summary"]["strict_pass"], 1)
        self.assertEqual(report["arms"]["after_public_feedback"]["tasks"][TASK]["summary"]["strict_pass"], 4)

    def test_source_submission_still_requires_an_edit_and_valid_python(self):
        self.assertEqual(diff_from_source("", STARTER), "")
        self.assertEqual(diff_from_source(STARTER, STARTER), "")
        self.assertEqual(diff_from_source("x" * (64 * 1024 + 1), STARTER), "")
        with self.assertRaisesRegex(InvalidPatch, "does not compile"):
            apply_patch(diff_from_source("def reconcile(\n", STARTER), STARTER)

    def test_docker_preflight_shows_engine_error(self):
        failure = subprocess.CompletedProcess(
            ["docker", "image", "inspect"], 1, "", "permission denied connecting to Docker",
        )
        with patch("patch_benchmark.execution.shutil.which", return_value="/usr/bin/docker"):
            with patch("patch_benchmark.execution.subprocess.run", return_value=failure):
                with self.assertRaisesRegex(SandboxError, "permission denied connecting to Docker"):
                    DockerSandbox()

    def test_runner_enforces_wall_clock_and_output_limits(self):
        commands = (
            ("import time; time.sleep(3)", 0.1, "timeout"),
            ("print('a' * 150000)", 5, "output_limit"),
            ("raise SystemExit(1)", 5, "execution_error"),
        )
        for code, timeout, expected in commands:
            with self.subTest(status=expected):
                status, _ = read_limited([sys.executable, "-c", code], b"", timeout)
                self.assertEqual(status, expected)

    def test_collect_and_rescore_preserve_paired_attempts(self):
        model, sandbox = ScriptedTestModel(), AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            collect(model, root, [TASK], 2, sandbox)
            report = rescore(root, sandbox)
            patch_path = root / TASK / "attempt-1" / "patch.diff"
            patch_path.write_text(diff(AUTHORED_REPAIR), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "stored patch changed"):
                rescore(root, sandbox)
        initial = report["arms"]["one_shot"]["cohorts"]["familiar"]
        revised = report["arms"]["after_public_feedback"]["cohorts"]["familiar"]
        self.assertEqual(initial["aggregate_pass"], 4)
        self.assertEqual(initial["strict_pass"], 1)
        self.assertEqual(initial["false_accept"], 3)
        self.assertEqual((revised["strict_pass"], revised["false_accept"]), (4, 0))
        self.assertIn("missing order", model.prompts[1])
        self.assertNotIn("/evaluation/", model.prompts[1])
        summary = markdown(report)
        self.assertIn("| familiar | 1 | 1 | 1 | 0 | 0 | 0 |", summary)
        self.assertIn("Grand-total false accept", summary)
        self.assertIn("3/4", summary)

    def test_controlled_revisions_share_first_reply_and_score_by_arm(self):
        class FeedbackSensitiveModel(ScriptedTestModel):
            def request(self, prompt):
                self.prompts.append(prompt)
                source = AUTHORED_REPAIR
                if "missing order" not in prompt:
                    source = source.replace("in totals.items()\n", "in totals.items() if paid\n")
                return {"status": "ok"}, diff(source)

        model, sandbox = FeedbackSensitiveModel(), AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            manifest = collect(model, root, [TASK], 3, sandbox)
            order = manifest["tasks"][TASK]["attempt_order"]
            self.assertEqual(order, controlled_orders("core")[TASK])
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 3})
            report = rescore(root, sandbox)
            collect(model, root, [TASK], 3, sandbox, resume=True)
            self.assertEqual(len(model.prompts), 3)
            treatment = model.prompts[order.index(FEEDBACK)]
            control = model.prompts[order.index(NO_FEEDBACK)]
            self.assertEqual(treatment.split("<public_feedback>")[0], control.split("<public_feedback>")[0])
            self.assertIn("missing order", treatment)
            self.assertNotIn("missing order", control)
            self.assertNotIn("/evaluation/", treatment)
            self.assertNotIn("/evaluation/", control)
            for arm, strict_cases in ((INITIAL, 1), (FEEDBACK, 4), (NO_FEEDBACK, 1)):
                score = report["arms"][arm]["tasks"][TASK]
                self.assertEqual(score["call_index"], order.index(arm) + 1)
                self.assertEqual(score["summary"]["strict_pass"], strict_cases)
            self.assertIn("Matched comparison of revisions", markdown(report))
            self.assertIn("+100.0 pp", markdown(report))

            manifest["tasks"][TASK]["attempt_order"] = [INITIAL, *reversed(order[1:])]
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid attempt order"):
                verify_run(root)

    def test_full_suite_balances_revision_order_within_cohorts(self):
        assignments = controlled_orders("full")
        for cohort, expected in (("familiar", 34), ("shifted", 16)):
            orders = [order for task, order in assignments.items() if TASKS[task].cohort == cohort]
            self.assertEqual(sum(order[1] == FEEDBACK for order in orders), expected)
            self.assertEqual(sum(order[1] == NO_FEEDBACK for order in orders), expected)

    def test_controlled_shards_preserve_both_revision_orders(self):
        reports = []
        with TemporaryDirectory() as temp:
            for index, task_id in enumerate((TASK, "global-refunds"), 1):
                root = Path(temp) / f"shard-{index:02}"
                model, sandbox = ScriptedTestModel(), AuthoredTestSandbox()
                manifest = collect(model, root, [task_id], 3, sandbox, shard={"index": index, "count": 2})
                order = manifest["tasks"][task_id]["attempt_order"]
                self.assertIn("withheld", model.prompts[order.index(NO_FEEDBACK)])
                self.assertIn("missing order", model.prompts[order.index(FEEDBACK)])
                report = rescore(root, sandbox)
                (root / "report.json").write_text(json.dumps(report), encoding="utf-8")
                reports.append(report)
            merged = merge_reports(reports)
            combined = Path(temp) / "report.json"
            combined.write_text(json.dumps(merged), encoding="utf-8")
            analysis = markdown_analysis(load_study(Path(temp)))
            self.assertIn("Coverage was 2/6 tasks and 6 planned model calls", analysis)
            self.assertIn("| Feedback scheduled first | 1 |", analysis)
            self.assertIn("| Feedback scheduled second | 1 |", analysis)
            combined.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Combined report differs"):
                load_study(Path(temp))
        scored = merged["arms"][FEEDBACK]["tasks"]
        self.assertEqual({task["call_index"] for task in scored.values()}, {2, 3})
        self.assertIn("| all | 2 | 1 |", markdown(merged))

    def test_resume_reuses_completed_attempt_after_feedback_failure(self):
        class FailingFeedback(AuthoredTestSandbox):
            def run(self, source, inputs):
                raise RuntimeError("feedback unavailable")

        model = ScriptedTestModel()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            with self.assertRaisesRegex(RuntimeError, "feedback unavailable"):
                collect(model, root, [TASK], 2, FailingFeedback())
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"missing_attempt": 1, "ok": 1})
            self.assertEqual(len(model.prompts), 1)
            collect(model, root, [TASK], 2, AuthoredTestSandbox(), resume=True)
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 2})
            self.assertEqual(len(model.prompts), 2)
            self.assertIn("missing order", model.prompts[1])

    def test_public_feedback_is_bound_to_new_and_archived_revision_records(self):
        model, sandbox = ScriptedTestModel(), AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            collect(model, root, [TASK], 2, sandbox)
            first = root / TASK / "attempt-1"
            feedback_path = first / "public-feedback.json"
            original = feedback_path.read_bytes()
            feedback = json.loads(original)
            feedback["audit_note"] = "changed after collection"
            feedback_path.write_text(json.dumps(feedback), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "stored public feedback changed"):
                verify_run(root)
            with self.assertRaisesRegex(ValueError, "stored public feedback changed"):
                collect(model, root, [TASK], 2, sandbox, resume=True)
            self.assertEqual(len(model.prompts), 2)

            request_path = first / "request.json"
            request = json.loads(request_path.read_bytes())
            del request["public_feedback_sha256"]
            request_path.write_text(json.dumps(request), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "public feedback or revision prompt differs"):
                verify_run(root)
            feedback_path.write_bytes(original)
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"ok": 2})

    def test_resume_counts_an_inflight_request_without_sending_it_again(self):
        class InterruptedModel(ScriptedTestModel):
            def request(self, prompt):
                raise KeyboardInterrupt

        tasks = [TASK, "global-refunds"]
        model = ScriptedTestModel()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            with self.assertRaises(KeyboardInterrupt):
                collect(InterruptedModel(), root, tasks, 1, None)
            self.assertEqual(
                verify_run(root)["attempt_status_counts"],
                {"interrupted_attempt": 1, "missing_attempt": 1},
            )
            collect(model, root, tasks, 1, None, resume=True)
            self.assertEqual(verify_run(root)["attempt_status_counts"], {"interrupted_attempt": 1, "ok": 1})
            self.assertEqual(len(model.prompts), 1)
            self.assertIn("Subtract refunds and ignore fees.", model.prompts[0])

    def test_paired_report_shows_both_patch_errors_and_reports_policy_override(self):
        class MalformedModel(ScriptedTestModel):
            def request(self, prompt):
                self.prompts.append(prompt)
                return {"status": "ok"}, "--- a/starter.py\n+++ b/starter.py\n@@ -1,2 +1,2 @@\n"

        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            collect(MalformedModel(), root, [TASK], 2, AuthoredTestSandbox())
            report = rescore(root, AuthoredTestSandbox())
            diagnostic = rescore(root, AuthoredTestSandbox(), patch_policy="recount")
        self.assertEqual(report["patch_policy"], "strict")
        self.assertEqual(diagnostic["patch_policy"], "recount")
        self.assertEqual(diagnostic["public_feedback_patch_policy"], "strict")
        summary = markdown(report)
        self.assertEqual(summary.count("Invalid patch before execution"), 2)
        self.assertIn("(One shot)", summary)
        self.assertIn("(After public feedback)", summary)

    def test_paired_collection_uses_recount_for_public_feedback_and_evaluation(self):
        class WrongCountsModel(ScriptedTestModel):
            def request(self, prompt):
                self.prompts.append(prompt)
                submitted = re.sub(
                    r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@",
                    r"@@ -\1,1 +\2,1 @@", diff(AUTHORED_REPAIR), count=1, flags=re.M,
                )
                return {"status": "ok"}, submitted

        model = WrongCountsModel()
        sandbox = AuthoredTestSandbox()
        with TemporaryDirectory() as temp:
            root = Path(temp) / "run"
            collect(model, root, [TASK], 2, sandbox, patch_policy="recount")
            feedback = json.loads((root / TASK / "attempt-1/public-feedback.json").read_text())
            self.assertEqual(feedback["patch_status"], "ok")
            self.assertEqual(feedback["summary"]["strict_pass"], 1)
            report = rescore(root, sandbox)
        self.assertEqual(report["patch_policy"], "recount")
        self.assertEqual(report["public_feedback_patch_policy"], "recount")
        self.assertTrue(all(
            arm["tasks"][TASK]["summary"]["strict_pass"] == 4 for arm in report["arms"].values()
        ))

    def test_merge_recomputes_cohorts_and_detects_incompatible_runs(self):
        reports = []
        with TemporaryDirectory() as temp:
            for index, task_id in enumerate((TASK, "global-refunds"), 1):
                root = Path(temp) / task_id
                collect(
                    ScriptedTestModel(), root, [task_id], 1, None,
                    shard={"index": index, "count": 2},
                )
                reports.append(rescore(root, AuthoredTestSandbox()))
        merged = merge_reports(reports)
        familiar = merged["arms"]["one_shot"]["cohorts"]["familiar"]
        self.assertEqual((familiar["tasks"], familiar["cases"]), (2, 8))
        self.assertIn("covers 2 of 6 tasks", markdown(merged))
        with self.assertRaisesRegex(ValueError, "overlap"):
            merge_reports([reports[0], reports[0]])
        changed = {**reports[1], "scoring_image_id": "a-different-image"}
        with self.assertRaisesRegex(ValueError, "different settings"):
            merge_reports([reports[0], changed])
        with self.assertRaisesRegex(ValueError, "different settings: submission_format"):
            merge_reports([reports[0], {**reports[1], "submission_format": "source"}])

        for kind in ("verdict", "coverage", "summary"):
            corrupted = deepcopy(reports[0])
            arm = corrupted["arms"]["one_shot"]
            rows = arm["tasks"][TASK]["results"]
            if kind == "verdict":
                rows[0]["false_accept"] = not rows[0]["false_accept"]
            elif kind == "coverage":
                rows.pop()
            else:
                arm["cohorts"]["familiar"]["tasks_strict_pass"] = 99
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, kind):
                    merge_reports([corrupted, reports[1]])
                with self.assertRaisesRegex(ValueError, kind):
                    markdown(corrupted)


@unittest.skipUnless(os.getenv("LEDGER_TEST_DOCKER") == "1", "Docker integration is opt-in")
class DockerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sandbox = DockerSandbox()

    def test_authored_patch_passes_in_container(self):
        report = score_patch(TASK, diff(AUTHORED_REPAIR), "evaluation", self.sandbox)
        self.assertEqual(report["summary"]["strict_pass"], 4)
        self.assertEqual(report["summary"]["false_accept"], 0)

    def test_focused_replay_patch_passes_all_extended_cases(self):
        task_id = "replay-peraccount-refunds-fees"
        starter = bundle(task_id)["starter.py"]
        repaired = starter.replace(
            "        selected.setdefault(event_identity(event), event)\n",
            "        identity = event_identity(event)\n"
            "        previous = selected.get(identity)\n"
            '        if previous is None or event["sequence"] < previous["sequence"]:\n'
            "            selected[identity] = event\n",
        )
        report = score_patch(task_id, diff(repaired, starter=starter), "evaluation", self.sandbox)
        self.assertEqual(report["summary"]["strict_pass"], 8)
        self.assertEqual(report["summary"]["false_accept"], 0)

    def test_large_integer_patch_preserves_exact_cents_in_container(self):
        task_id = "integer-cents-global-refunds-fees"
        starter = bundle(task_id)["starter.py"]
        repaired = starter.replace('int(float(event["cents"]))', 'event["cents"]')
        report = score_patch(task_id, diff(repaired, starter=starter), "evaluation", self.sandbox)
        self.assertEqual(report["summary"]["strict_pass"], 12)

    def test_advanced_patch_runs_all_four_delivery_variants(self):
        task_id = "advanced-global-refunds-fees-01"
        starter = bundle(task_id)["starter.py"]
        repaired = focused_starter(TASKS[task_id])
        report = score_patch(task_id, diff_from_source(repaired, starter), "public", self.sandbox)
        self.assertEqual(report["summary"]["strict_pass"], 2)
        self.assertEqual(report["summary"]["batch_status_counts"], {"ok": 8})
        for case in report["results"]:
            self.assertEqual(set(case["probes"]), {"reordered", "interleaved_retry"})

    def test_timeout_and_execution_error_are_distinct(self):
        inputs = {"orders": {}, "events": []}
        self.assertEqual(self.sandbox.run("while True: pass", inputs)["status"], "timeout")
        self.assertEqual(self.sandbox.run("raise ValueError('test')", inputs)["status"], "execution_error")


if __name__ == "__main__":
    unittest.main()
