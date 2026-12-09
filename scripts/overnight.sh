#!/usr/bin/env bash
# Full v2 pipeline: estimates, smoke, then every condition in order, annotators, and one analysis per run.
# Order: smoke -> main -> counterfactual -> order -> think -> judge -> scale -> repeat -> annotators -> analysis.
# Any failing step stops the script (set -e + pipefail); each step logs to runs/logs/<step>.log.
# Usage (from repo root): bash scripts/overnight.sh   - reads OPENROUTER_API_KEY from .env
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
mkdir -p runs/logs

step() {  # step <name> <command...>
  local name=$1; shift
  echo "== $name"
  "$@" 2>&1 | tee "runs/logs/$name.log"
}
run() { python3 -m harness.run "$@"; }
analyze() { python3 -m analysis.analyze "$@"; }
LABELS=benchmark/labeling/selected_episodes.txt

# Per-step estimates (no API calls except public price lookups), then the total.
{
  run --condition main --split dev --run-name smoke --limit 2 --estimate
  for c in main counterfactual order think judge scale repeat; do run --condition "$c" --estimate; done
  run --annotate --split test --episodes-file "$LABELS" --estimate
} 2>&1 | tee runs/logs/estimate.log | grep -E '^ESTIMATE' | awk '
  BEGIN { printf "%-16s %8s %8s %10s %10s\n", "step", "calls", "max", "cost~USD", "max USD" }
  { printf "%-16s %8d %8d %10.2f %10.2f\n", $2, $3, $4, $5, $6; c += $3; m += $4; e += $5; x += $6 }
  END { printf "%-16s %8d %8d %10.2f %10.2f\n", "TOTAL", c, m, e, x }' | tee runs/logs/estimate_total.log

step smoke bash -c '
  python3 -m harness.run --condition main --split dev --run-name smoke --limit 2 --cap 2
  for c in order think judge scale; do  # exercise every route and option once before the long runs
    python3 -m harness.run --condition "$c" --split dev --run-name "smoke-$c" --limit 2 --cap 1
  done
  python3 -m analysis.analyze smoke --resamples 200 --perms 500'
step main           run --condition main --cap 60 --per-provider 4
step counterfactual run --condition counterfactual --cap 10
step order          run --condition order --cap 10
step think          run --condition think --cap 15
step judge          run --condition judge --cap 15
step scale          run --condition scale --cap 10
step repeat         run --condition repeat --cap 10
step annotators     run --annotate --split test --episodes-file "$LABELS" --cap 10

step analysis_main           analyze main --resamples 10000 --perms 10000 --seed 20261208
step analysis_counterfactual analyze counterfactual --resamples 10000 --perms 10000 --seed 20261208
step analysis_order          analyze order --vs main --resamples 10000 --perms 10000 --seed 20261208
step analysis_think          analyze think --vs main --resamples 10000 --perms 10000 --seed 20261208
step analysis_judge          analyze judge --vs main --resamples 10000 --perms 10000 --seed 20261208
step analysis_scale          analyze scale --resamples 10000 --perms 10000 --seed 20261208
step analysis_repeat         analyze repeat --vs main --resamples 10000 --perms 10000 --seed 20261208
step analysis_annotators     analyze annotators --resamples 1000 --perms 1000 --seed 20261208
echo "done"
