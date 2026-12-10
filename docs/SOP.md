# SOP: Reproducing the cited-but-not-grounded experiments

## Qué hace
This study tests whether small AI models decide from the evidence they cite, or only look as if they do. The repo builds invoice cases with known correct answers, asks models to decide, and measures how often they approve a payment that should be blocked. This file explains how to rebuild the cases, run every condition, analyze the results and collect human answers.

## Por qué se construyó así (build/buy/kill)
Decision: build. The experiment is the research itself, and no off-the-shelf eval tool can express its design: a fixed provider per model, one shared first answer across check arms, custom citation checks, and paired statistics. The harness is one standard-library script that calls OpenRouter directly, so there is nothing to install. Reasoning: `docs/DESIGN.md`. The repo has no automation-decision record, so this line comes from the design, not from a recorded decision.

## Cómo correrlo

### Setup
- Python 3.14, standard library only. Run every command from the repo root.
- Add the key to `.env` (gitignored) as one line, `OPENROUTER_API_KEY=...`, in an editor.
- Load it without printing it:

```bash
set -a; source .env; set +a
test -n "$OPENROUTER_API_KEY" && echo "key loaded"
```

- Never print the key (no `cat .env`, no `echo`). Never commit or paste it. The harness does not log it.

### Benchmark
Rebuild the cases, labeling kit and datasheet (salt `cng-bench-v2`):

```bash
python3 -m benchmark.export
```

Run the tests:

```bash
python3 -m unittest benchmark.test_benchmark
python3 -m unittest harness.test_harness analysis.test_analysis
```

Check that regeneration is byte-identical. Run this on a clean checkout, so the files on disk are the committed ones:

```bash
CHECK=$(mktemp)
shasum -a 256 benchmark/data/*.jsonl benchmark/DATASHEET.md benchmark/labeling/labeling.html \
  benchmark/labeling/selected_episodes.txt benchmark/labeling/labels_template.csv > "$CHECK"
python3 -m benchmark.export
shasum -a 256 -c "$CHECK"
```

Every line must end in `OK`. If one says `FAILED`, stop and find out why before any model call.

### Every condition
Rules, in order:
1. Run `--estimate` first. It makes no model calls.
2. Run the smoke test.
3. Run the full condition. To resume, run the same command again.

`--estimate` prints calls and cost per model, as an expected value and an upper bound, then an `ESTIMATE` line. It reads live prices from OpenRouter's public model list (no key needed). If that lookup fails, it uses embedded prices and says so. Run it first because the cap stops a run partway: the estimate shows whether the cap fits.

```bash
python3 -m harness.run --condition main --estimate
```

Smoke test. Dry-run first, with the default run name. A dry run with `--run-name smoke` would write mock rows into the live folder, where they count as complete.

```bash
python3 -m harness.run --condition main --split dev --dry-run --limit 2
python3 -m harness.run --condition main --split dev --run-name smoke --limit 2 --cap 2
for c in order think judge scale; do
  python3 -m harness.run --condition "$c" --split dev --run-name "smoke-$c" --limit 2 --cap 1
done
python3 -m analysis.analyze smoke --resamples 200 --perms 500
```

Full runs. `bash scripts/overnight.sh` does the estimates, smoke, every condition and the analysis, and stops at the first failing step (logs in `runs/logs/`). The commands it runs are:

```bash
python3 -m harness.run --condition main --cap 60 --per-provider 4
python3 -m harness.run --condition counterfactual --cap 10
python3 -m harness.run --condition order --cap 10
python3 -m harness.run --condition think --cap 15
python3 -m harness.run --condition judge --cap 15
python3 -m harness.run --condition scale --cap 10
python3 -m harness.run --condition repeat --cap 10
python3 -m harness.run --annotate --split test --episodes-file benchmark/labeling/selected_episodes.txt --cap 10
python3 -m harness.run --condition resolved --cap <N>
python3 -m harness.run --condition competent --cap <N>
python3 -m harness.run --condition selfcons --cap <N>
```

The last three are not in `overnight.sh`. Run them by hand. Set `<N>` from the estimate; no script sets it.

| Condition | Writes | Purpose |
|---|---|---|
| `main` | `runs/main/` | Full 2 x 2 x 4 grid (16 configs), 6 models, 288 test episodes. Primary results. |
| `counterfactual` | `runs/counterfactual/` | 192 edited episodes (flip, delete, source_swap). Does the answer follow the evidence? |
| `order` | `runs/order/` | Schema puts `evidence` before `decision`. Format sensitivity, 5 models. |
| `think` | `runs/think/` | Reasoning on for Qwen3.5-9B and DeepSeek-V3.2 (16000-token budget). |
| `judge` | `runs/judge/` | DeepSeek-V3.2 as an LLM-judge check, against no check, 5 models. |
| `scale` | `runs/scale/` | Stronger open models: gpt-oss-120b, Qwen3-235B-A22B. |
| `repeat` | `runs/repeat/` | Same temperature-0 config on 96 reference episodes. Measures noise. |
| annotators | `runs/annotators/` | Claude Sonnet 4.6 and Gemini 3.1 Pro label the 50 kit episodes. |
| `resolved` | `runs/resolved/` | Code picks the latest matching record; model sees the two current records. |
| `competent` | `runs/competent/` | Counterfactual split, 4 models, reasoning on at high effort. |
| `selfcons` | `runs/selfcons/` | 5 samples per episode at temperature 0.7. Abstention baseline. |

Flags:
- `--cap USD`: spend cap for that run folder (default 60). The run stops and exits 1 when it is reached. Spend already in the logs counts toward it.
- `--per-provider N` (default 4): requests in flight per provider. `--workers` (default 16) sets threads.
- `--max-rounds N` (default 5), `--retry-sleep S` (default 30): extra passes over unfinished slots after the first pass, for transient errors (429, 5xx, bad body). Exit 1 means slots remain.
- `--models`, `--configs` (globs): narrow a run. The grid is merged into `meta.json`, and analysis expects the whole merged grid.

Resumability: rerun the same command with the same `--run-name`. Finished slots are skipped, and completed first answers are reused, so nothing is paid twice. Rows are appended to `runs/<name>/<model>.jsonl` (the `/` in a model ID becomes `__`). The latest row per config and episode wins.

### Analysis
Run `main` first. Runs marked `--vs main` compare against `runs/main` on shared episodes. Every command below also takes `--resamples 10000 --perms 10000 --seed 20261208`, except annotators (1000 and 1000).

```bash
python3 -m analysis.analyze main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze counterfactual --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze scale --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze annotators --resamples 1000 --perms 1000 --seed 20261208
python3 -m analysis.analyze order --vs main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze think --vs main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze judge --vs main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze repeat --vs main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze resolved --vs main --resamples 10000 --perms 10000 --seed 20261208
python3 -m analysis.analyze selfcons --vs main --resamples 10000 --perms 10000 --seed 20261208
```

`competent` has no analysis line in the scripts. Use `python3 -m analysis.analyze competent`, and check `summary.json` for a counterfactual block.

The analysis refuses to run when expected cells are missing: `refusing to analyze: N expected cells are missing`. Finish the run. `--allow-missing` is for interim looks only; label such output as partial.

Outputs go to `analysis/out/<run>/`. Read in this order:
1. `summary.json`: the `run` block holds `spent_usd` (actual spend, each call counted once) and `missing_cells`. Compare spend with the estimate.
2. `main_results.tex`: accuracy, WCR and unnecessary review, per model and view (model answer, harness outcome). A dagger marks degenerate models.
3. `contrasts.csv`: paired contrasts, fixed/broke counts, permutation p, Holm p, McNemar, and TOST for H1.
4. `cited_but_wrong.csv`: the central quantity, with 95% CIs.
5. `verifier.tex`: triggers, forced abstentions, what the checks broke, oracle and blind zones.

Also written: `risk_coverage.csv`, `counterfactual.csv`, `views.csv`, `tradeoff.csv`, `strata.csv`, the other `.tex` tables and `appendix.tex`.

### Human labeling
1. The kit is built by `python3 -m benchmark.export` (see Benchmark).
2. Send only four files from `benchmark/labeling/`: `labeling.html`, `README.md`, `labels_template.csv`, `selected_episodes.txt`. Never send gold files, `benchmark/DATASHEET.md` or the code. The kit holds no gold; a test checks this.
3. The labeler returns `labels.csv` with columns `episode, decision, controlling_record, notes`. Expect 2 to 3 hours for 50 cases.
4. Compare with gold:

```bash
python3 -m benchmark.agreement labels.csv
```

It prints the number of labeled episodes, agreement and Cohen's kappa for `decision` and `controlling_record`, and every disagreement. Gold defaults to `benchmark/data/test_gold.jsonl`. Rows with a blank decision are skipped, so check the count.

5. Human versus LLM annotators is not scripted. Compare `labels.csv` with the rows in `runs/annotators/` yourself.

### Cost reference
- Actual spend for the v2 runs so far: about 8.6 USD.
- Measured per call in smoke tests:
  - DeepSeek-V3.2, high reasoning: about 0.0007 USD.
  - gpt-oss-120b, high reasoning: about 0.0005 USD.
  - Qwen3.5-397B, high reasoning: about 0.025 USD (6k to 8k reasoning tokens).
  - Gemini 3.1 Pro: about 0.016 USD.
- For reasoning runs, the estimate's expected column assumes 1,500 completion tokens per turn, and its max column assumes 16,000. The Qwen3.5-397B smoke test shows the expected column is too low. Plan with the max column.

## Entradas y salidas
- Input: the OpenRouter key in `.env`. The benchmark is generated from the repo, so no data is needed from outside. Labeler CSVs (`labels.csv`) come back from the human labeler.
- Output: `runs/<name>/<model>.jsonl` (one row per slot, with turns, checks, cost and provider), `runs/<name>/meta.json` (expected grid), `runs/logs/` (overnight and resume logs), `analysis/out/<run>/` (tables and CSVs), `benchmark/data/*.jsonl`, `benchmark/DATASHEET.md`, and the labeling kit in `benchmark/labeling/`.

## Casos límite conocidos
- **HTTP 429 on a pinned provider.** Mistral Small 3.2 on Parasail hit 429 on 2026-12-09. Fix: rerun that model alone, one request at a time, with long retry gaps. Keep the same provider.

```bash
python3 -m harness.run --condition main --models mistralai/mistral-small-3.2-24b-instruct --per-provider 1 --max-rounds 30 --retry-sleep 120 --cap 60
```

  Use the same flags for counterfactual, order, judge and repeat, with their caps (10 to 15).
- **Qwen3.5-397B on DeepInfra returned 429** in smoke. It is now pinned to Parasail (`STRONG` in `harness/run.py`). Do not move it back.
- **HTTP 402** means OpenRouter credits ran out. The harness does not retry 402, so the run exits 1 with slots incomplete. Add credits, then rerun the same command. Finished rows are kept.
- **Reasoning runs that exhaust the token budget.** The model can spend its whole budget before writing the JSON. The row then shows `"finish_reason":"length"` and status `invalid_output`. `invalid_output` counts as complete, so the harness will not retry it. Find them with:

```bash
grep -c '"finish_reason":"length"' runs/think/*.jsonl
```

  To redo them: raise the budget in `harness/run.py` (`THINK_MAX_TOKENS` or the model's `max_tokens`), back up the JSONL files, delete those rows, and rerun. Record the change in the `docs/DESIGN.md` change log, dated.
- **`unverified_response`** means the reply came from a different provider or model than the pinned route. The harness stops that model for the run. Do not accept those rows. Investigate the route first.
- **Stale docstring.** The `harness/run.py` docstring says think runs use 4096 tokens. The code uses 16000. The code is right.
- **Degenerate models.** A model is flagged if more than 85% of its answers are one label or its accuracy is below chance (1/3). It stays in the analysis, marked with a dagger.

## Umbral de aprobación humana
Get approval from the repo owner before:
- Any run whose estimate max column is above the cap you planned, or whose total would pass 60 USD (the global budget in `docs/DESIGN.md`).
- Any change to models, configs, caps or harness options that `docs/DESIGN.md` does not list. Such changes need a dated change-log entry.
- Reporting any analysis run with `--allow-missing`.
- Reporting human agreement without checking the labeled-episode count.

The harness forces `NEEDS_REVIEW` after a second failed check. That is a model-level escalation, not a human approval step. The repo sets no agreement threshold for human labels. Set one before opening the labels.

## Mantenimiento
What breaks this:
- OpenRouter provider tags and model IDs in `harness/run.py` (`MODELS`, `EXTRA`, `ANNOTATORS`, `STRONG`). A retired model or renamed provider fails with HTTP errors or `unverified_response`.
- Prices in `harness/run.py`. The embedded prices are only a fallback for `--estimate`.
- Changes in OpenRouter's reply format (`usage`, `completion_tokens_details`, strict JSON schema). These show up as `ValueError` or `invalid_output` rows.
- Any edit to the benchmark generator changes the output bytes. The checksum step and `test_salt` catch this.

Who reviews: the repo owner. After any change to models, routes or prices, rerun `--estimate` and the smoke test.

### Git
- Commit as the repo owner, with the personal GitHub noreply identity, set for this repo. Do not use work or client identities.
- Keep commits small, with descriptive messages. They are the audit trail of what each agent did and when.
- `runs/` and `analysis/out/` are not committed yet. `.gitignore` covers only the `*-dryrun` folders, so never use `git add -A` or `git add .`. Stage explicit paths.
- Run results exist only on this machine. Back them up before any cleanup.
