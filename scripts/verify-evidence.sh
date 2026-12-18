#!/usr/bin/env bash
set -euo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--docker" ) ]]; then
  printf 'Usage: bash scripts/verify-evidence.sh [--docker]\n' >&2
  exit 2
fi

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"
evidence=results/live-model-study
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT

python3 - "$evidence" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

root = Path(sys.argv[1])
for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    expected, filename = line.split("  ", 1)
    if sha256((root / filename).read_bytes()).hexdigest() != expected:
        raise SystemExit(f"Evidence checksum mismatch for {filename}")
PY

python3 -m zipfile -e "$evidence/diff-study.zip" "$scratch/study"
for shard in "$scratch/study"/shard-*; do
  python3 -m patch_benchmark verify-run "$shard" >/dev/null
done
python3 -m patch_benchmark merge-reports "$scratch/study"/shard-* | cmp "$scratch/study/report.json" -
python3 -m patch_benchmark report "$scratch/study" | cmp "$evidence/summary.md" -
for pilot in source-pilot controlled-pilot; do
  python3 -m zipfile -e "$evidence/$pilot.zip" "$scratch/$pilot"
  python3 -m patch_benchmark verify-run "$scratch/$pilot" >/dev/null
  python3 -m patch_benchmark report "$scratch/$pilot" | cmp "$evidence/$pilot.md" -
done
python3 -m zipfile -e "$evidence/controlled-study.zip" "$scratch/controlled-study"
python3 -m patch_benchmark.controlled_analysis "$scratch/controlled-study" | cmp "$evidence/controlled-study-analysis.md" -
python3 -m patch_benchmark report "$scratch/controlled-study" | cmp "$scratch/controlled-study/summary.md" -
printf 'Evidence checks passed for both studies and both pilots.\n'

if [[ "${1:-}" == "--docker" ]]; then
  task=advanced-global-captures-02
  python3 -m patch_benchmark score "$task" "$evidence/examples/wrong-status.diff" \
    --patch-policy recount --image "${LEDGER_REPLAY_IMAGE:-python:3.12-slim}" > "$scratch/replay.json"
  python3 - "$scratch" "$task" <<'PY'
import json
from pathlib import Path
import sys

root, task = Path(sys.argv[1]), sys.argv[2]
replay = json.loads((root / "replay.json").read_bytes())
study = json.loads((root / "study" / "report.json").read_bytes())
archived = study["arms"]["one_shot"]["tasks"][task]
if replay != {key: archived[key] for key in ("patch_status", "patch_error", "summary", "results")}:
    raise SystemExit(f"Docker replay differs from the archived verdicts for {task}")
print(f"Docker replay matched all {replay['summary']['cases']} evaluation cases for {task}.")
PY
fi
