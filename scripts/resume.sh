#!/usr/bin/env bash
# Resume after overnight.sh stopped on Mistral rate limits (Parasail http_429, 2026-12-09).
# Lane A: every remaining condition without Mistral, normal concurrency.
# Lane B: Mistral only, one request in flight, long retry sleeps (same pinned provider, so no route change).
# Then all analyses. Usage: bash scripts/resume.sh
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
run() { python3 -m harness.run "$@"; }
LABELS=benchmark/labeling/selected_episodes.txt
M=mistralai/mistral-small-3.2-24b-instruct
SIX=qwen/qwen3.5-9b,google/gemma-3-12b-it,meta-llama/llama-3.1-8b-instruct,microsoft/phi-4,deepseek/deepseek-v3.2
FOUR=qwen/qwen3.5-9b,google/gemma-3-12b-it,meta-llama/llama-3.1-8b-instruct,microsoft/phi-4

lane_a() {
  run --condition counterfactual --models "$SIX" --cap 10
  run --condition order --models "$FOUR" --cap 10
  run --condition think --cap 15
  run --condition judge --models "$FOUR" --cap 15
  run --condition scale --cap 10
  run --condition repeat --models "$SIX" --cap 10
  run --annotate --split test --episodes-file "$LABELS" --cap 10
}
lane_b() {
  local slow=(--models "$M" --per-provider 1 --max-rounds 30 --retry-sleep 120)
  run --condition main "${slow[@]}" --cap 60
  for c in counterfactual order judge repeat; do run --condition "$c" "${slow[@]}" --cap 15; done
}
lane_a > runs/logs/resume_a.log 2>&1 & A=$!
lane_b > runs/logs/resume_b.log 2>&1 & B=$!
ra=0; rb=0; wait $A || ra=$?; wait $B || rb=$?
echo "lane A exit $ra, lane B exit $rb"

for r in main counterfactual scale; do
  python3 -m analysis.analyze "$r" --resamples 10000 --perms 10000 --seed 20261208 > "runs/logs/analysis_$r.log" 2>&1 || echo "analysis $r failed"
done
for r in order think judge repeat; do
  python3 -m analysis.analyze "$r" --vs main --resamples 10000 --perms 10000 --seed 20261208 > "runs/logs/analysis_$r.log" 2>&1 || echo "analysis $r failed"
done
python3 -m analysis.analyze annotators --resamples 1000 --perms 1000 --seed 20261208 > runs/logs/analysis_annotators.log 2>&1 || echo "analysis annotators failed"
echo done
