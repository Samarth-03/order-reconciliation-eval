"""Build task bundles, collect patches, and score saved patches."""

import argparse
import json
from pathlib import Path
import subprocess

from patch_benchmark.artifacts import verify_run, write_json, write_text
from patch_benchmark.bundles import case_data, write_bundle
from patch_benchmark.calibration import calibrate
from patch_benchmark.execution import BATCH_TIMEOUT, IMAGE, PATCH_POLICIES, DockerSandbox
from patch_benchmark.experiment import MODEL_TIMEOUT, SUBMISSION_FORMATS, CodexModel, collect, rescore, score_patch
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.openai_model import OpenAIModel
from patch_benchmark.partitions import merge_reports, parse_shard, partition
from patch_benchmark.reporting import markdown
from patch_benchmark.validation import validate_suite
from patch_benchmark.verifier_audit import audit_verifier


def sandbox_options(command):
    command.add_argument("--image", default=IMAGE)
    command.add_argument("--batch-timeout", type=int, default=BATCH_TIMEOUT)


def collection_options(command):
    command.add_argument("--model", required=True)
    command.add_argument("--suite", choices=SUITES, help="defaults to core unless an extended task is selected")
    command.add_argument("--task", action="append", choices=TASKS, metavar="TASK_ID",
                         help="may repeat, defaults to every task in the suite")
    command.add_argument("--shard", type=parse_shard, metavar="INDEX/COUNT", help="collect one disjoint part of the tasks")
    command.add_argument("--resume", action="store_true", help="continue an existing run with the same settings")
    command.add_argument("--attempts", type=int, choices=(1, 2, 3), default=1,
                         help="three calls compare revisions of the same reply with and without feedback")
    command.add_argument("--submission-format", choices=SUBMISSION_FORMATS, default="diff",
                         help="ask for a Git diff or generate one from replacement Python source")
    command.add_argument("directory", type=Path)
    command.add_argument("--patch-policy", choices=PATCH_POLICIES, default="strict")
    sandbox_options(command)


def report_path(directory, override_policy):
    filename = f"report.{override_policy}.json" if override_policy else "report.json"
    return directory / filename


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    listing = subcommands.add_parser("list", help="list task IDs and cohorts")
    listing.add_argument("--suite", choices=SUITES, default="full")
    listing.add_argument("--shard", type=parse_shard, metavar="INDEX/COUNT")
    validate = subcommands.add_parser("validate", help="check fixture integrity and both authored references")
    validate.add_argument("--suite", choices=SUITES, default="full")
    subcommands.add_parser("calibrate", help="rebuild the ranked advanced task catalog")
    subcommands.add_parser("verify-grader", help="check every advanced fixture and both graders independently")
    fixtures = subcommands.add_parser("fixtures", help="export fixtures and expected results for inspection")
    fixtures.add_argument("task", choices=TASKS)
    fixtures.add_argument("--split", choices=("public", "development", "evaluation"), default="public")
    bundle = subcommands.add_parser("bundle", help="write the model-visible task files")
    bundle.add_argument("task", choices=TASKS)
    bundle.add_argument("directory", type=Path)
    score = subcommands.add_parser("score", help="score a saved starter.py diff")
    score.add_argument("task", choices=TASKS)
    score.add_argument("patch", type=Path)
    score.add_argument("--split", choices=("public", "development", "evaluation"), default="evaluation")
    score.add_argument("--patch-policy", choices=PATCH_POLICIES, default="strict")
    sandbox_options(score)
    run = subcommands.add_parser("collect", help="collect model repairs")
    run.add_argument("--provider", choices=("codex", "openai"), default="codex")
    collection_options(run)
    local_run = subcommands.add_parser("run-codex", help="collect, grade, and report using the local ChatGPT sign-in")
    collection_options(local_run)
    rerun = subcommands.add_parser("rescore", help="score stored model patches without a model call")
    rerun.add_argument("directory", type=Path)
    rerun.add_argument("--patch-policy", choices=PATCH_POLICIES, help="grade into a separate policy report")
    sandbox_options(rerun)
    verify = subcommands.add_parser("verify-run", help="check run artifacts without Docker or model access")
    verify.add_argument("directory", type=Path)
    merge = subcommands.add_parser("merge-reports", help="combine compatible scored run directories as JSON")
    merge.add_argument("directories", type=Path, nargs="+")
    report = subcommands.add_parser("report", help="render a Markdown summary from report.json")
    report.add_argument("directory", type=Path)
    report.add_argument("--patch-policy", choices=PATCH_POLICIES, help="read the separate report for this policy")
    args = parser.parse_args()
    try:
        if args.command == "list":
            tasks = partition(SUITES[args.suite], args.shard)
            print(json.dumps({task_id: TASKS[task_id].cohort for task_id in tasks}, indent=2))
        elif args.command == "validate":
            print(json.dumps(validate_suite(args.suite), indent=2))
        elif args.command == "calibrate":
            print(json.dumps(calibrate(), indent=2))
        elif args.command == "verify-grader":
            print(json.dumps(audit_verifier(), indent=2))
        elif args.command == "fixtures":
            print(json.dumps([case_data(case) for case in cases(args.split, args.task)], indent=2))
        elif args.command == "bundle":
            write_bundle(args.task, args.directory)
        elif args.command == "score":
            if args.split == "development" and TASKS[args.task].cohort == "shifted":
                parser.error("shifted tasks have no development cases")
            sandbox = DockerSandbox(args.image, args.batch_timeout)
            report = score_patch(
                args.task, args.patch.read_text(encoding="utf-8"), args.split, sandbox,
                patch_policy=args.patch_policy,
            )
            print(json.dumps(report, indent=2))
        elif args.command in {"collect", "run-codex"}:
            bridge = args.command == "run-codex"
            explicit_tasks = list(dict.fromkeys(args.task or []))
            suite = args.suite or next(name for name, members in SUITES.items() if set(explicit_tasks) <= set(members))
            if set(explicit_tasks) - set(SUITES[suite]):
                parser.error("selected task is outside the chosen suite")
            tasks = partition(explicit_tasks or SUITES[suite], args.shard)
            sandbox = DockerSandbox(args.image, args.batch_timeout) if bridge or args.attempts > 1 else None
            model = (CodexModel(args.model, require_chatgpt=bridge) if bridge or args.provider == "codex"
                     else OpenAIModel(args.model, MODEL_TIMEOUT))
            manifest = collect(
                model, args.directory, tasks, args.attempts, sandbox if args.attempts > 1 else None,
                suite=suite, resume=args.resume, shard=args.shard, patch_policy=args.patch_policy,
                submission_format=args.submission_format,
            )
            if bridge:
                result = rescore(args.directory, sandbox)
                summary = markdown(result)
                write_json(report_path(args.directory, None), result)
                write_text(args.directory / "summary.md", summary)
                print(summary, end="")
            else:
                print(json.dumps(manifest, indent=2))
            if not any(
                json.loads(path.read_text(encoding="utf-8"))["status"] == "ok"
                for path in args.directory.glob("*/attempt-*/request.json")
            ):
                parser.exit(1, f"No model responses collected. See request metadata in {args.directory}.\n")
        elif args.command == "verify-run":
            print(json.dumps(verify_run(args.directory), indent=2))
        elif args.command == "merge-reports":
            reports = [
                json.loads((directory / "report.json").read_text(encoding="utf-8"))
                for directory in args.directories
            ]
            print(json.dumps(merge_reports(reports), indent=2))
        elif args.command == "report":
            path = report_path(args.directory, args.patch_policy)
            report_data = json.loads(path.read_text(encoding="utf-8"))
            print(markdown(report_data), end="")
        else:
            sandbox = DockerSandbox(args.image, args.batch_timeout)
            report = rescore(args.directory, sandbox, patch_policy=args.patch_policy)
            write_json(report_path(args.directory, args.patch_policy), report)
            print(json.dumps(report, indent=2))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
