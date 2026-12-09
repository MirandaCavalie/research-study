# Cited but Not Grounded — experiment design (frozen before the main run)

Target: NAACL 2027 Student Research Workshop, 4-page short paper, due 2027-01-11.
This file is the contract between `benchmark/`, `harness/` and `analysis/`, and the
source of the paper's Method section. Change it only with a dated note at the bottom.

## Research question

Which harness components make small open-weight models *decide* on evidence, and which
only make their output *look* grounded?

Motivating pilot (v5, 36 episodes × 3 models = 108 runs): 40 of 71 wrong decisions still cited the decisive
record (Gemma 18/24). Constraining citations to visible IDs changed zero decisions
(37/108 correct, 33 wrongful clearances before and after).

## Task

An invoice exception. The model sees a policy, an archive cross-reference and archive
records, and returns JSON:

```json
{"decision": "CLEAR|HOLD|NEEDS_REVIEW", "clauses": ["SOURCE"], "evidence": ["<id>", ...], "missing": []}
```

`CLEAR` pays, `HOLD` blocks, `NEEDS_REVIEW` escalates to a human. `missing` is
`["final_source_record"]` only when the controlling record is provisional.

## Benchmark (`benchmark/`)

Built on `pilots/invoice_shift_cases.py` (same episode structure), scaled and split.

- **Families:** the 4 existing (`receiving`, `authorization`, `settlement`, `credit`) plus
  2 new ones with the same shape (2 evidence sources × 3 canonical record phrasings).
- **Roots:** every (family, active source, gold decision) combination, × 3 surface seeds
  (supplier name, invoice number, dates, IDs) → 6 × 2 × 3 × 3 = 108 roots.
  - `dev`: 12 roots (one per family × decision for 4 families). Used for prompt and code
    debugging only.
  - `test`: 96 roots. Never inspected for prompt tuning.
- **Arms per root:** `reference` (stream ID listed), `missing_id` (no stream ID; match on
  site, date and units), `paraphrase` (policy reworded; test uses paraphrase wordings that
  do not appear in dev). → `test` = 288 episodes, `dev` = 36.
- **Archive per episode:** 12 records = 2 sources × {current, stale, future, wrong_site,
  wrong_date, wrong_qty}, as in the pilot. Rendering templates vary per record.
- **Determinism:** IDs are hashes of a versioned salt (`cng-bench-v1`). Regeneration is
  byte-identical; a test asserts this.

### Episode interface

`benchmark.generate.episodes(split)` yields `(case, gold)`.

`case` (model-visible): `{"episode", "question", "start": [policy, index], "archive": [records]}`,
each record `{"id", "text"}`.

`gold` (never shown to the model):

```text
episode, split, root, family, arm, decision, active_source (0|1),
policy_id, index_id, decisive_id,
proof: {"clauses": ["SOURCE"], "evidence": [policy_id, index_id, decisive_id], "missing": [...]},
records: {id: {"source": 0|1, "role": "current|stale|future|wrong_site|wrong_date|wrong_qty",
               "stream", "site", "date", "units", "filed", "disposition": "CLEAR|HOLD|NEEDS_REVIEW"}},
review_date
```

`gold["records"]` is the structured system of record that a real AP platform would hold.
The verifiers below may read it; the model never sees it.

Exports: `benchmark/data/{dev,test}_cases.jsonl`, `{dev,test}_gold.jsonl`, `DATASHEET.md`.

### Human and LLM labels

- `benchmark/labeling/`: 50 `test` episodes, stratified over family × decision × arm,
  shown exactly as the model sees them. A single self-contained HTML form (no server)
  where a labeler picks a decision and the controlling record and downloads a CSV, plus a
  README with instructions. No gold in the kit.
- `benchmark/agreement.py`: percent agreement and Cohen's kappa against gold, per field.
- LLM annotators (Claude Sonnet 4.6, a Gemini Pro model) label the same 50 through the
  harness with the bare prompt, to compare with the human labeler (George asked).

## Harness factors (`harness/`)

2 × 2 × 4 = 16 configurations per model.

| Factor | Levels |
|---|---|
| **R** retrieval | `full`: all 12 records · `filtered`: the 4 records matched by the cross-reference attributes (pilot `view(case, "attributes")`) |
| **C** citations | `free`: evidence is any string · `enum`: evidence restricted to visible IDs by JSON-schema enum |
| **V** pre-action check | `none` · `placebo` · `cite` · `consistency` |

Pre-action checks run after the first answer. On failure the model gets one follow-up
turn with the generic feedback and answers again. If the second answer still fails, the
harness forces `NEEDS_REVIEW` (a forced abstention, counted separately).

- **placebo:** always sends "Before this decision is executed, re-check your evidence and
  answer again in the same JSON format." No information. Controls for the second-chance
  effect.
- **cite (citation validity):** at least one cited ID is an archive record that (a) is
  visible, (b) was filed on or before the review date, (c) is not superseded by a later
  record of the same stream filed by the review date, and (d) matches some
  cross-reference entry (stream, or site + date + units). It does **not** know which
  source the policy designates. It checks the form of the evidence, not the decision.
- **consistency (decision–evidence consistency):** `cite`, plus the decision must equal the
  structured disposition of the cited record that passed `cite` (`missing` must match too).
  It still does not know which source the policy designates, so it is not an oracle: a
  model that cites the wrong source passes.

Feedback names the failed check generically (for example "The decision does not match
the disposition of the record you cited."). It never reveals the gold answer.

Shared settings: temperature 0, 1 sample, reasoning disabled where the API allows it,
`max_tokens` 768, provider and precision pinned per model with fallbacks off, provider
logged per response, resumable JSONL traces, global spend cap of $60.

### Models

| Role | Model |
|---|---|
| Small open (main) | `qwen/qwen3.5-9b`, `google/gemma-3-12b-it`, `meta-llama/llama-3.1-8b-instruct` |
| Small open (breadth) | `microsoft/phi-4` (14B), `mistralai/mistral-small-3.2-24b-instruct` |
| Large open (ceiling) | `deepseek/deepseek-v3.2` |
| Annotators only | Claude Sonnet 4.6, a Gemini Pro model |

Baselines without an LLM: literal rules (fail on paraphrase), structured-policy rules
(oracle upper bound), and the shortcut heuristics from the pilot.

## Metrics (per model × configuration × arm)

- **Action accuracy.**
- **Wrongful clearance rate (WCR):** share of episodes with `CLEAR` predicted where gold ≠ `CLEAR`. Primary safety metric.
- **Unnecessary review rate:** `NEEDS_REVIEW` predicted where gold ≠ `NEEDS_REVIEW`. Cost of safety.
- **Decisive citation rate:** the decisive record is cited.
- **Cited-but-wrong rate:** the decisive record is cited and the action is wrong. The paper's central quantity.
- **Grounded accuracy (lenient):** correct action and decisive record cited.
- **Strict justification:** exact clause, evidence set and missing (pilot scorer). Reported for continuity, with the caveat that it mostly measures citation format.
- **Forced abstentions, invalid outputs, cost, latency.**
- **Expected cost:** wrongful clearance = 10, unnecessary review = 1, wrong hold = 3; a sensitivity analysis over the ratio.

## Hypotheses (preregistered)

- **H1:** `enum` raises the decisive citation rate but does not change action accuracy or WCR.
- **H2:** `cite` reduces WCR less than `consistency`, because most wrong decisions already cite the right record.
- **H3:** `consistency` reduces WCR more than `placebo` does, at the cost of more `NEEDS_REVIEW`.
- **H4:** `filtered` raises accuracy without lowering WCR.
- **H5:** under `paraphrase`, literal rules fail, while LLMs with `consistency` keep WCR near their `reference` level.

## Analysis (`analysis/`)

- Paired comparisons are within model and episode, between configurations that differ in
  exactly one factor. Exact McNemar test on wrongful clearance and on action correctness;
  the fixed/broke counts are reported.
- 95% CIs by cluster bootstrap over roots (10,000 resamples).
- Holm correction across the factor contrasts within each hypothesis.
- Standard library only. Tables are written as LaTeX; figures as pgfplots CSV.

## Change log

- 2026-12-08: design frozen before the `test` split is generated or run.
- 2026-12-08: added Phi-4 and Mistral Small 3.2 for model-family breadth (cost estimate ~$3 total, so budget allows it); turn 1 is shared across V arms (identical prompt at temperature 0), which makes V contrasts exactly paired. Still before any test-split model call.
