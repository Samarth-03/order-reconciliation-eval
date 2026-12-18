"""Candidate process entry point. Its input contains source and one synthetic batch."""

import json
import os
import sys
from copy import deepcopy


REPORT_FIELDS = {"order_id": str, "paid_cents": int, "status": str}


def inputs_match(actual, original):
    if type(actual) is not type(original):
        return False
    if type(original) is dict:
        return (
            list(actual) == list(original)
            and all(type(key) is str and inputs_match(actual[key], original[key]) for key in actual)
        )
    if type(original) is list:
        return len(actual) == len(original) and all(
            inputs_match(item, previous) for item, previous in zip(actual, original)
        )
    return actual == original


def report_for_grading(report):
    if type(report) is not list or any(type(row) is not dict for row in report):
        return None
    rows = []
    for row in report:
        # JSON would convert integer and string subclasses to the base types.
        fields = {
            key: value if type(value) is REPORT_FIELDS[key] else None
            for key, value in row.items() if type(key) is str and key in REPORT_FIELDS
        }
        if len(fields) != len(row):
            fields["unexpected_field"] = None
        rows.append(fields)
    return rows


def main():
    payload = json.load(sys.stdin)
    inputs = payload["inputs"]
    original = deepcopy(inputs)
    # Keep incidental candidate prints off the result channel.
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as result:
        with open(os.devnull, "w", encoding="utf-8") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
            os.dup2(sink.fileno(), sys.stderr.fileno())
        namespace = {"__name__": "starter", "__file__": "starter.py"}
        exec(compile(payload["source"], "starter.py", "exec"), namespace)
        report = namespace["reconcile"](**inputs)
        json.dump({
            "report": report_for_grading(report),
            "mutated_inputs": not inputs_match(inputs, original),
        }, result, allow_nan=False)


if __name__ == "__main__":
    main()
