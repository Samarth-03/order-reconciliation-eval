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
  printf 'Shard %s of 10. Up to 30 model calls.\n' "$label"
  run_tasks "$output/shard-$label" --shard "$index/10" >/dev/null
done

combined="$(mktemp -d "$output/.combined.XXXXXXXX")"
trap 'rm -rf -- "$combined"' EXIT
python3 -m patch_benchmark merge-reports "$output"/shard-{01,02,03,04,05,06,07,08,09,10} > "$combined/report.json"
python3 -m patch_benchmark report "$combined" > "$combined/summary.md"
mv -- "$combined/report.json" "$combined/summary.md" "$output/"
cat -- "$output/summary.md"
