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

## v2 (2026-12-08, after docs/AUDIT.md and docs/SOTA_REVIEW.md; before any v2 test call)

**Benchmark v2** (salt `cng-bench-v2`):
- Decoy dispositions balanced: each source's six records carry each label exactly twice (current = a, stale = o0, future = o1, wrong_site = a, wrong_date = o0, wrong_qty = o1, or an equivalent balanced scheme). Each episode is (4, 4, 4). A test checks that the label-count heuristics score near chance (≤ 40%).
- The "Search index mention" prefix is placed on a deterministic random half of all twelve records, independent of role. A test checks that the prefix carries no information about role.
- Test paraphrases are rewritten to share few content words with the active source's record texts and policy title. A test checks that the bag-of-words overlap baseline scores ≤ 50% on the paraphrase arm.
- New `counterfactual` split built from 48 test roots (reference arm), with three variants per root, all sharing the archive except for the one edit:
  - `flip`: the decisive record's disposition text is changed to a different label, and gold follows the new label.
  - `delete`: the decisive record is removed. Gold is the stale record's disposition, because the stale record becomes the latest valid one.
  - `source_swap`: the policy designates the other source, and gold becomes that source's current record.
  Each variant is paired with its unedited original.

**Harness v2:**
- The prompt shows the expected evidence format with bare IDs (example: `"evidence": ["3fa2c9d1e0", ...]`). `free` then differs from `enum` only in schema enforcement.
- New V arms: `block` (turn-1 check with `consistency`, on failure → `NEEDS_REVIEW` without feedback) and `feedback` (`consistency` feedback turn, but the turn-2 answer is final and never forced). Both are cheap: `block` needs no extra calls, and `feedback` reuses the turn-2 call of `consistency`.
- New conditions on a subset, R=full, C=enum, V ∈ {none, consistency}:
  - `think`: reasoning enabled for Qwen3.5-9B and DeepSeek-V3.2.
  - `order`: the schema puts `evidence` before `decision`.
  - `judge`: an LLM-judge gate (DeepSeek-V3.2 sees the policy, the cited records and the decision, and answers SUPPORTED or NOT_SUPPORTED, with the same feedback and fallback as `consistency`).
  - stronger open models: gpt-oss-120b, Qwen3-235B-A22B.
  - a temperature-0 repeat of `full-enum-none` on 96 episodes, to measure noise.
- Annotators use `enum`. ValueError is treated as transient. The run loops until no slot is incomplete; the analysis refuses missing cells unless `--allow-missing` is passed.

**Analysis v2:**
- Every metric is reported in two views:
  - **model answer**: the model's own final answer, before any forced override.
  - **harness outcome**: the executed action.
  Forced abstentions are reported as their own outcome.
- Primary tests use a root-level paired sign-flip permutation test (10,000 permutations). McNemar is kept as secondary. H1 uses TOST with a ±5-point margin.
- Holm families are the primary contrasts at R=full, C=enum, per model, within each hypothesis.
- The cited-but-wrong metric is split three ways:
  - contradicts its only cited archive record
  - follows a co-cited non-decisive record
  - no archive record cited
  Two companion metrics are added: the decision-follows-cited-record rate, and the oracle zone.
- Baselines in the main table: always `NEEDS_REVIEW`, the label-count heuristic, bag-of-words overlap, the structured oracle, and scripted agents.
- Results are stratified by gold decision and family, and reported with and without degenerate models.

## Change log

- 2026-12-08: design frozen before the `test` split is generated or run.
- 2026-12-08: added Phi-4 and Mistral Small 3.2 for model-family breadth (cost estimate ~$3 total, so budget allows it); turn 1 is shared across V arms (identical prompt at temperature 0), which makes V contrasts exactly paired. Still before any test-split model call.
- 2026-12-10: **deterministic record resolution** (`R=resolved`, condition `resolved`, configs `resolved-enum-none` and `resolved-enum-consistency`, test split, the six main models). For each cross-reference entry the harness shows only the latest record filed by the review date that matches it (exact stream if listed, else site + date + units); it reads `stream`, `site`, `date`, `units`, `filed` and never role, disposition or the designated source. On test the view is exactly the two `current` records (one per source), so the decisive record is shown in 288/288 episodes and the model's remaining job is choosing the source. `filtered` shows `current` + `stale` of each source, so full → filtered isolates decomposition and filtered → resolved isolates the version/date selection. Exploratory contrasts, with the full/filtered side read from `runs/main` (`analyze resolved --vs main`): R1 `full-enum-none` → `resolved-enum-none` and R3 `filtered-enum-none` → `resolved-enum-none` (accuracy, WCR, both views); R2 `full-enum-consistency` and `filtered-enum-consistency` (harness view) → `resolved-enum-none` (model view) on accuracy, WCR and unnecessary review. The 16-cell factorial is unchanged.
- 2026-12-10: **self-consistency abstention baseline** (condition `selfcons`: `full-enum-none`, test split, the six main models, k = 5 samples at temperature 0.7, one resumable row per episode). The analysis derives the majority vote (ties go to the label sampled first; invalid samples agree with nothing), agreement-threshold abstention (execute the vote only if at least t of 5 samples agree, else `NEEDS_REVIEW`) and a risk–coverage curve with confidence = agreement fraction: coverage, accuracy among covered, WCR and unnecessary review over all episodes. With `--vs main` it is compared with the consistency gate's harness view at the gate's coverage (linear interpolation between neighbouring thresholds, i.e. random abstention among ties). Every run's analysis now also writes each gate's coverage (1 − forced abstention rate) to `risk_coverage.csv`, so both fit one plot. Exploratory; added after the main results were seen.
- 2026-12-12: **real-history split `p2p`** (`benchmark/p2p.py`, condition `p2p`: `full-enum-{none,consistency}` and `resolved-enum-{none,consistency}`, the six main models; estimated $0.47). Built from the BPI Challenge 2019 purchase-to-pay log (van Dongen, 4TU.ResearchData, doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1, CC BY 4.0; 251,734 PO lines, MD5 checked). Motivation: the main objection to the benchmark is that it is synthetic; a practitioner who works with AP teams confirmed that real AP exceptions have this shape. One root = one real PO line whose invoice was put on payment block (the log later records `Remove Payment Block`). The record archive is that line's receiving status log (PO line created → `NEEDS_REVIEW`, vendor order confirmation → `NEEDS_REVIEW`, goods receipt posted → `CLEAR`, goods receipt cancelled → `HOLD`), one event per day, with real dates and users. Roles come from the real history: `current` is the latest event filed by the review date, `stale` the up-to-two earlier ones, `future` the up-to-two later ones, and `sibling` look-alikes are the real events of other lines of the same PO (up to 3 lines), with lines whose newer event has a different status put first. The review date is the last day that keeps the invoice received and still blocked and keeps `current` current. Gold is rule-derived; only identifiers, dates, users, spend areas and the order of events are real, and record wording is templated (one source, so the cross-reference lists a stream only and `R=filtered` does not apply). 45 roots per decision (`HOLD` is the binding constraint: 45 usable lines), one line per PO, 2 arms (`reference`, `paraphrase` in ERP hold-code register) = 270 episodes, 6–12 records each. Checks (`benchmark/test_p2p.py`): gold is the latest target record by the review date, `resolve` returns it and `consistency` accepts it in all episodes. Real-world agreement: on all 55,839 blocked lines, the latest receiving event on or before the block's removal is a posted goods receipt in 98.9%; on the selected roots 100% (`CLEAR`), 98% (`NEEDS_REVIEW`, released only after a later receipt) and 42% (`HOLD`: after a reversed receipt the company often released without a new one, so the rule is stricter than practice there). Policy-blind shortcut (newest record by the review date, any line): 54% (chance 33%); it is 90% on `CLEAR` roots, where few lines have a newer sibling with another status. The synthetic baselines in `analysis` do not apply to this split and are skipped. Exploratory; added after the main results were seen.
- 2026-12-19: **dataset revisions after the SRW mentor's feedback** (single decisive record and a fixed distractor count are too simple; separate retrieval failures from model failures; measure the ceiling with newer models; report wrongful approvals first, with per-label precision and recall). All exploratory, added after the main results were seen.
  - **`stress` split** (`benchmark/stress.py`, condition `stress`: `full-enum-{none,consistency}` and `resolved-enum-none`, the six main models). Every episode is an edit of a test episode with the same root, so levels are paired by root. *Archive size*: `n4` (current + stale per source), `n8` (+ future + wrong-site), `n12` (the test episode), `n24` (six more look-alikes per source, shifted site / date / units, each label twice, none matching the cross-reference); arms `reference` and `missing_id`; gold unchanged; exactly two records pass the check at every size. *Two-record rule* (`joint`, reference arm, 12 records): both sources control; `CLEAR` only if both current records clear, `HOLD` if either blocks, else `NEEDS_REVIEW`. The other source's current record is edited (as in the flip counterfactual) so that the joint decision equals the root's decision (32 per decision). Gold carries `rule="joint"` and `decisive_ids`; the prompt asks for four cited records; `consistency` requires one valid cited record per cross-reference entry and the decision to equal their combination (the `missing` field is not checked under this rule); `grade` counts the decisive evidence as cited only if both records are cited. Reading a single source is right in 67% of joint episodes (it cannot be lower with balanced labels: all `CLEAR` cases agree across sources). 864 episodes.
  - **`p2p2` split** (`benchmark/p2p.py`, condition `p2p2`: `full-enum-{none,consistency}` and `resolved-enum-{none,consistency}`). The same 135 roots and gold as `p2p`, plus a second real source: the line's invoice verification log (vendor invoice announced -> `NEEDS_REVIEW`, invoice receipt posted -> `CLEAR`, invoice receipt cancelled -> `HOLD`, vendor debit memo -> `HOLD`), with current / stale / future records of the line and up to two from sibling lines. The cross-reference lists both streams and the policy says the line is under three-way match, so the receiving log controls and the invoice log (which decides two-way-match lines in this company) does not. This is the documented process: 55,799 of the 55,800 blocked lines with an invoice receipt are three-way match, and the challenge description says such invoices "stay blocked until goods arrive". Motivation: in `p2p` exactly one record passes the check and it is the decisive one (270/270), so the check is an oracle there and harness-view numbers on `p2p` overstate it. In `p2p2` two records pass (270/270), as in the synthetic split. The invoice log's current record says `CLEAR` in 160 of the 180 episodes whose gold is not `CLEAR` ("the invoice is posted, so pay"). Shortcuts: follow the invoice log 37%, newest record on any line 40%. Archives hold 10-19 records.
  - **Ceiling models** (conditions `ceiling-stress`, `ceiling-p2p2`): DeepSeek-V4.1-Flash-1214 (SiliconFlow fp8) and Qwen4-35B-A3B (CoreWeave bf16), both released December 2026, reasoning off like the six main models, plus gpt-oss-120b (low effort).
  - **Diagnostics** (`analysis/diagnose.py`, no API calls): every answer is `grounded` (correct, decisive record cited), `lucky` (correct, not cited), a *selection* error (wrong, decisive record not cited; sub-typed by the role of the cited record it follows: stale, future, look-alike, other source), a *reasoning* error (wrong although the decisive record is cited) or `invalid`; per-label precision / recall and confusion matrices; accuracy by archive size; root-paired sign-flip tests between stress levels.
  - A researcher pass on public data found no corpus with linked PO, goods-receipt and invoice documents plus payment decisions; candidates for a second domain are BPI Challenge 2020 (travel declarations and permits; CC BY-NC on the page that was opened) and BPI Challenge 2017 (versioned loan offers). Not built.
  - **Explicit decision definitions** (conditions `define` on the test split and `define-p2p2`; `harness/view.py` `DEFINE`, option `define`). Motive: with code-selected evidence, models decided pay / block cases well but almost never answered `NEEDS_REVIEW` (recall 0-8% on `p2p2` for five of six main models); they answered `HOLD`. The original prompt lists the three decisions without saying what each one does. The new text defines them and says that a provisional latest entry still controls. Written after the errors were seen on these same splits, so the result is post hoc.
  - **`ceiling-test`**: the three ceiling models on the test split with the same four pipelines.
  - **`traces`**: 30 test episodes that DeepSeek-V3.2 or Qwen3.5-9B answered wrongly with reasoning on, re-run with the reasoning text saved (`harness/openrouter.py` keeps `message.reasoning`). Read by hand; categories in the paper appendix.
  - **Paper tables** (`python3 -m analysis.paper_tables`): writes `paper/tables/*.tex` and `numbers.json` and refreshes the rows pasted in `paper/main.tex` between `% rows:<name>` and `% end rows`. Reports wrongful approvals first and unnecessary escalations (escalated although gold is `CLEAR` or `HOLD`) as the constraint.
  - **Results** (small-model mean; synthetic / real): full archive 34% / 50% accuracy and 19% / 28% wrongful approvals; with the check 1% / 7% wrongful approvals and 80% / 55% of cases escalated; code-selected evidence 60% / 64%; code-selected evidence + definitions + check 79% / 86% accuracy, 1% / 5% wrongful approvals, 11% / 8% unnecessary escalations. 88% / 77% of wrong full-archive answers follow a record other than the controlling one. The check's escalations beat random escalation at the same share. Known gap: the check does not know which source the policy names (Gemma keeps 19% wrongful approvals on `p2p2`).
  - **Paper**: `paper/main.tex` is now a 4-page applied evaluation with an appendix; the earlier long draft is kept as `paper/long_version.tex`. Compiled with tectonic 0.17 (`tectonic paper/main.tex`): 9 pages, main text ends on page 4.
  - Spend for all runs of this entry: about $5.60 (total about $17).
- 2026-12-22: **human review kit for the real split** (`python3 -m benchmark.labeling.build` now also writes `benchmark/labeling/labeling_real.html`, `selected_real.txt`, `labels_real_template.csv`; instructions in `README_REAL.md`). 30 `p2p2` episodes: 10 distinct PO lines per decision, 5 with the reference policy wording and 5 paraphrased, shuffled; no gold in the page. Score a returned file with `python3 -m benchmark.agreement labels_real.csv --gold benchmark/data/p2p2_gold.jsonl`. The synthetic kit is byte-identical to before.
