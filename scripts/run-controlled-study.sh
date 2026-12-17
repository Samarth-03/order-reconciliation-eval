#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 || ( "$1" != "pilot" && "$1" != "full" ) ]]; then
  printf 'Usage: bash scripts/run-controlled-study.sh pilot|full MODEL [RUN_DIRECTORY]\n' >&2
  exit 2
fi

mode="$1"
model="$2"
repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"
image="$(docker image inspect --format '{{.Id}}' "${LEDGER_STUDY_IMAGE:-python:3.12-slim}")"
if [[ -z "$image" ]]; then
  printf 'Docker returned no image ID.\n' >&2
  exit 1
fi

if [[ $# -eq 3 ]]; then
  output="$3"
else
  mkdir -p runs
  output="$(mktemp -d runs/controlled.XXXXXXXX)/$mode"
fi

run_tasks() {
  local directory="$1"
  shift
  local args=(--model "$model" --suite full --attempts 3 --submission-format source
              --patch-policy recount --image "$image")
  if [[ -f "$directory/manifest.json" ]]; then
    args+=(--resume)
  fi
  python3 -m patch_benchmark run-codex "${args[@]}" "$@" "$directory"
}

printf 'Controlled %s run in %s\nDocker image %s\n' "$mode" "$output" "$image"
if [[ "$mode" == "pilot" ]]; then
  run_tasks "$output" --task advanced-global-refunds-02
  exit
fi

for ((index=1; index<=10; index++)); do
  printf -v label '%02d' "$index"
  directory="$output/shard-$label"
  if [[ -f "$directory/report.json" ]]; then
    python3 - "$directory" "$model" "$image" "$index" <<'PY'
from pathlib import Path
import sys

from patch_benchmark.controlled_analysis import verify_scored_run
from patch_benchmark.fixtures import SUITES
from patch_benchmark.partitions import partition

path, model, image, index = sys.argv[1:]
shard = {"index": int(index), "count": 10}
report = verify_scored_run(Path(path))
expected = {
    "suite": "full", "shard": shard, "model": model, "scoring_image_id": image,
    "submission_format": "source", "patch_policy": "recount",
}
if any(report.get(key) != value for key, value in expected.items()):
    raise SystemExit(f"Saved report uses different study settings: {path}")
if set(report["task_digests"]) != set(partition(SUITES["full"], shard)):
    raise SystemExit(f"Saved report has the wrong tasks for shard {index}: {path}")
PY
    printf 'Shard %s of 10. Reusing the verified report.\n' "$label"
    continue
  fi
  printf 'Shard %s of 10. Up to 30 model calls.\n' "$label"
  run_tasks "$directory" --shard "$index/10" >/dev/null
done

combined="$(mktemp -d "$output/.combined.XXXXXXXX")"
trap 'rm -rf -- "$combined"' EXIT
python3 -m patch_benchmark merge-reports "$output"/shard-{01,02,03,04,05,06,07,08,09,10} > "$combined/report.json"
python3 -m patch_benchmark report "$combined" > "$combined/summary.md"
mv -- "$combined/report.json" "$combined/summary.md" "$output/"
cat -- "$output/summary.md"
