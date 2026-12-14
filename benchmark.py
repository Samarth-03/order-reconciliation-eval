import argparse
import csv
import io
import json
from pathlib import Path


DEFAULT_CASES = Path(__file__).with_name("cases.json")
REPORT_FIELDS = {"order_id", "paid_cents", "status"}


def as_csv(headers, rows):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue().rstrip("\n")


def render_prompt(case):
    orders = as_csv(("order_id", "expected_cents"), case["orders"])
    payments = as_csv(("order_id", "paid_cents"), case["payments"])
    return f"""Reconcile the orders and payments below. Return only a JSON array.
Include one object per order with exactly these fields:
- order_id (string)
- paid_cents (integer)
- status (one of "unpaid", "underpaid", "paid", "overpaid")

Sum all payments for the order. Use "unpaid" for zero paid cents.
For a positive payment total, compare it with expected_cents to assign
"underpaid", "paid", or "overpaid". The order of the objects does not matter.

orders.csv
{orders}

payments.csv
{payments}"""


def grade_response(raw_response, expected):
    try:
        rows = json.loads(raw_response)
    except ValueError:
        return ["Response is not valid JSON"]

    if not isinstance(rows, list):
        return ["Response must be a JSON array"]

    expected_by_id = {row["order_id"]: row for row in expected}
    seen = set()
    errors = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or row.keys() != REPORT_FIELDS:
            errors.append(f"Row {index} must contain exactly {', '.join(sorted(REPORT_FIELDS))}")
            continue

        order_id = row["order_id"]
        if not isinstance(order_id, str):
            errors.append(f"Row {index} has a non-string order_id")
            continue
        if order_id in seen:
            errors.append(f"Duplicate order {order_id}")
            continue
        seen.add(order_id)

        answer = expected_by_id.get(order_id)
        if answer is None:
            errors.append(f"Unexpected order {order_id}")
            continue
        if type(row["paid_cents"]) is not int or row["paid_cents"] != answer["paid_cents"]:
            errors.append(f"Wrong paid_cents for {order_id}: expected {answer['paid_cents']}")
        if row["status"] != answer["status"]:
            errors.append(f"Wrong status for {order_id}: expected {answer['status']}")

    for order_id in sorted(expected_by_id.keys() - seen):
        errors.append(f"Missing order {order_id}")
    return errors


def grade_directory(cases, response_dir):
    totals = {"passed": 0, "failed": 0, "missing": 0}
    results = {}
    for case_id, case in cases.items():
        response = response_dir / f"{case_id}.txt"
        if response.is_file():
            errors = grade_response(response.read_text(encoding="utf-8"), case["expected"])
            verdict = "failed" if errors else "passed"
        else:
            errors = [f"No response file named {response.name}"]
            verdict = "missing"
        totals[verdict] += 1
        results[case_id] = {"verdict": verdict, "errors": errors}
    return {"total_cases": len(cases), **totals, "cases": results}


def main():
    parser = argparse.ArgumentParser(description="Render prompts and grade model responses.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="Path to a case file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List case IDs")
    prompt_command = commands.add_parser("prompt", help="Print one model prompt")
    prompt_command.add_argument("case_id")
    grade_command = commands.add_parser("grade", help="Grade a directory of response files")
    grade_command.add_argument("response_dir", type=Path)
    args = parser.parse_args()

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.command == "list":
        print("\n".join(cases))
    elif args.command == "prompt":
        if args.case_id not in cases:
            parser.error(f"Unknown case {args.case_id}. Use the list command to see case IDs.")
        print(render_prompt(cases[args.case_id]))
    elif args.command == "grade":
        if not args.response_dir.is_dir():
            parser.error(f"Response directory does not exist: {args.response_dir}")
        print(json.dumps(grade_directory(cases, args.response_dir), indent=2))


if __name__ == "__main__":
    main()
