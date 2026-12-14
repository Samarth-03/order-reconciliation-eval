"""Build task bundles, collect patches, and score saved patches."""

import argparse
import json
from pathlib import Path
import subprocess

from patch_benchmark.artifacts import verify_run, write_json
from patch_benchmark.bundles import case_data, write_bundle
from patch_benchmark.execution import BATCH_TIMEOUT, IMAGE, DockerSandbox
from patch_benchmark.experiment import MODEL_TIMEOUT, CodexModel, collect, rescore, score_patch
from patch_benchmark.fixtures import SUITES, TASKS, cases
from patch_benchmark.openai_model import OpenAIModel
from patch_benchmark.reporting import markdown
from patch_benchmark.validation import validate_suite


def sandbox_options(command):
    command.add_argument("--image", default=IMAGE)
    command.add_argument("--batch-timeout", type=int, default=BATCH_TIMEOUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    listing = subcommands.add_parser("list", help="list task IDs and cohorts")
    listing.add_argument("--suite", choices=SUITES, default="core")
    validate = subcommands.add_parser("validate", help="check fixture integrity and both authored references")
    validate.add_argument("--suite", choices=SUITES, default="full")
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
    sandbox_options(score)
    run = subcommands.add_parser("collect", help="collect model patches")
    run.add_argument("--model", required=True)
    run.add_argument("--provider", choices=("codex", "openai"), default="codex")
    run.add_argument("--suite", choices=SUITES, help="defaults to core unless an extended task is selected")
    run.add_argument("--task", action="append", choices=TASKS, help="may repeat, defaults to every task in the suite")
    run.add_argument("--resume", action="store_true", help="continue an existing run with the same settings")
    run.add_argument("--attempts", type=int, choices=(1, 2), default=1)
    run.add_argument("directory", type=Path)
    sandbox_options(run)
    rerun = subcommands.add_parser("rescore", help="score stored model patches without a model call")
    rerun.add_argument("directory", type=Path)
    sandbox_options(rerun)
    verify = subcommands.add_parser("verify-run", help="check run artifacts without Docker or model access")
    verify.add_argument("directory", type=Path)
    report = subcommands.add_parser("report", help="render a Markdown summary from report.json")
    report.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "list":
            print(json.dumps({task_id: TASKS[task_id].cohort for task_id in SUITES[args.suite]}, indent=2))
        elif args.command == "validate":
            print(json.dumps(validate_suite(args.suite), indent=2))
        elif args.command == "fixtures":
            print(json.dumps([case_data(case) for case in cases(args.split, args.task)], indent=2))
        elif args.command == "bundle":
            write_bundle(args.task, args.directory)
        elif args.command == "score":
            if args.split == "development" and TASKS[args.task].cohort == "shifted":
                parser.error("shifted tasks have no development cases")
            sandbox = DockerSandbox(args.image, args.batch_timeout)
            report = score_patch(args.task, args.patch.read_text(encoding="utf-8"), args.split, sandbox)
            print(json.dumps(report, indent=2))
        elif args.command == "collect":
            sandbox = DockerSandbox(args.image, args.batch_timeout) if args.attempts == 2 else None
            explicit_tasks = list(dict.fromkeys(args.task or []))
            suite = args.suite or ("full" if set(explicit_tasks) - set(SUITES["core"]) else "core")
            if set(explicit_tasks) - set(SUITES[suite]):
                parser.error("selected task is outside the chosen suite")
            tasks = explicit_tasks or SUITES[suite]
            model = OpenAIModel(args.model, MODEL_TIMEOUT) if args.provider == "openai" else CodexModel(args.model)
            manifest = collect(
                model, args.directory, tasks, args.attempts, sandbox, suite=suite, resume=args.resume,
            )
            print(json.dumps(manifest, indent=2))
            if not any(
                json.loads(path.read_text(encoding="utf-8"))["status"] == "ok"
                for path in args.directory.glob("*/attempt-*/request.json")
            ):
                parser.exit(1, f"No model responses collected. See request metadata in {args.directory}.\n")
        elif args.command == "verify-run":
            print(json.dumps(verify_run(args.directory), indent=2))
        elif args.command == "report":
            report_data = json.loads((args.directory / "report.json").read_text(encoding="utf-8"))
            print(markdown(report_data), end="")
        else:
            sandbox = DockerSandbox(args.image, args.batch_timeout)
            report = rescore(args.directory, sandbox)
            write_json(args.directory / "report.json", report)
            print(json.dumps(report, indent=2))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
