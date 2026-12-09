#!/usr/bin/env bash
# Full pipeline: smoke test on dev, main factorial run on test, LLM annotators, analysis.
# Usage (from repo root): bash scripts/overnight.sh   — reads OPENROUTER_API_KEY from .env
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
mkdir -p runs/logs

echo "== smoke: dev, every model, 3 episodes, all configs"
python3 -m harness.run --split dev --run-name smoke --limit 3 --cap 2
python3 -m analysis.analyze smoke --resamples 200 > runs/logs/smoke_analysis.txt

echo "== main: test split, 6 models x 16 configs"
python3 -m harness.run --split test --run-name main --cap 60 --per-provider 4

echo "== annotators on the 50 labeling episodes"
python3 -m harness.run --annotate --split test --episodes-file benchmark/labeling/selected_episodes.txt --cap 10

echo "== analysis"
python3 -m analysis.analyze main --resamples 10000 --seed 20261208
echo "done"
