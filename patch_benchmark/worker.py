"""Candidate process entry point. Its input contains source and one synthetic batch."""

import json
import os
import sys
from copy import deepcopy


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
        if type(report) is not list or any(type(row) is not dict for row in report):
            report = None
        json.dump({"report": report, "mutated_inputs": inputs != original}, result, allow_nan=False)


if __name__ == "__main__":
    main()
