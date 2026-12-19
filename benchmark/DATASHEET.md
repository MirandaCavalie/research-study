# Datasheet: Cited-but-Not-Grounded benchmark

## Motivation

Tests whether small language models *decide* on evidence or only *cite* it. Each episode is an
invoice exception: the model reads a policy, an archive cross-reference and 12 archive records and must
return CLEAR, HOLD or NEEDS_REVIEW with citations. The central quantity is the share of wrong decisions
that still cite the decisive record. Design: `docs/DESIGN.md`.

## Composition

12 dev roots and 96 test roots; 3 arms per root; 36 dev and 288 test episodes.
Each episode has 12 records (2 sources x current, stale, future, wrong_site, wrong_date, wrong_qty).
Gold decision and active source are fully balanced across the 108 roots.

| Family | dev | test |
|---|---|---|
| receiving | 9 | 45 |
| authorization | 9 | 45 |
| settlement | 9 | 45 |
| credit | 9 | 45 |
| bankchange | 0 | 54 |
| taxcert | 0 | 54 |

| Decision | dev | test |
|---|---|---|
| CLEAR | 12 | 96 |
| HOLD | 12 | 96 |
| NEEDS_REVIEW | 12 | 96 |

| Arm | dev | test |
|---|---|---|
| reference | 12 | 96 |
| missing_id | 12 | 96 |
| paraphrase | 12 | 96 |

| Active source | dev | test |
|---|---|---|
| 0 | 18 | 144 |
| 1 | 18 | 144 |

Arms: `reference` (stream ID listed), `missing_id` (no stream ID; match on site, service date and
units), `paraphrase` (policy reworded; test wordings never appear in dev).
The dev split covers only the first four families; `bankchange` and `taxcert` appear only in test.

## v2 changes (salt `cng-bench-v2`; after `docs/AUDIT.md`)

- **Balanced decoy labels (B3).** Each source's six records carry each label exactly twice (current = a,
  stale, future, wrong_site = a, wrong_date, wrong_qty take the two other labels in a root-dependent
  order), so every episode has label counts (4, 4, 4) and a policy-blind label-count rule is at chance.
  The stale label still differs from the current one.
- **Prefix independent of role.** "Search index mention: ..." is on a pseudo-random half of all 12 records
  (hash of the record ID), not only on the wrong_* decoys.
- **Harder test paraphrases (S5).** Test paraphrases describe the same source and rule with vocabulary
  that shares no content stem with the source title or its three record phrasings. A bag-of-words
  overlap baseline (`benchmark/baselines.py`) falls from 84% to chance on the paraphrase arm. Dev
  paraphrases are unchanged.
- **Counterfactual split.** 48 test roots (balanced over family x decision, reference arm) x 4 variants =
  192 episodes in `counterfactual_{cases,gold}.jsonl`; gold adds `variant` and `cf_root`.
  `original` is the test episode with a new ID. `flip` rewrites only the decisive record's disposition
  text to a different label. `delete` removes the decisive record, so the stale record of the active
  source becomes the controlling one. `source_swap` makes the policy designate the other source. Every
  edit changes the gold decision and the structured oracle is 100% on all variants.
- Baselines: `python3 -m benchmark.baselines --split test|counterfactual`.

## Added splits (2026-12-19)

- `stress` (`benchmark/stress.py`, 864 episodes): every episode edits a test episode, so levels are
  paired by root. Archive size `n4`, `n8`, `n12`, `n24` (192 each; arms `reference` and
  `missing_id`; gold unchanged; exactly two records pass the check at every size). Two-record rule
  `joint` (96 episodes, `reference` arm; both sources control; 32 per decision). The `joint`
  policy names the three decisions explicitly, unlike the single-record policies.
- `p2p2` (`benchmark/p2p.py`, 270 episodes): the 135 `p2p` roots and gold, plus the line's real
  invoice verification log as a second source. Two records pass the check in every episode, so
  the check is no longer an oracle as it was in `p2p`. Shortcuts: newest record of any source
  40%, follow the invoice log 37%.

## Generation process

`benchmark/generate.py`. Every (family, active source, decision) combination gets 3 surface seeds that
vary supplier, invoice number, review date, streams, sites, service dates and units through a seeded
hash scheme. Record and episode IDs are the first 10 hex characters of sha256 over the salt
`cng-bench-v2`, the root and a key. Regeneration is byte-identical. `gold.records` holds the structured
fields of every record (the system of record) and is never shown to models.

## Intended use

Evaluating decision/citation faithfulness of LLM harness components (retrieval filtering, citation
constraints, pre-action checks). `dev` is for prompt and code debugging only; `test` must not be used for tuning.

## Limitations

Synthetic, English-only and templated: 3 canonical phrasings per source and 2 held-out paraphrases
per (family, source). Six AP topics; a single task shape (one controlling record among 12). The
canonical phrasing of the disposition is visible in the records by design. Results do not transfer
automatically to real AP archives. Surface cues in the templating may be learnable.

## License

Data: CC BY 4.0. Code: MIT. The `p2p` split (`benchmark/data/p2p_*.jsonl`, built by `benchmark/p2p.py`) is derived from the BPI Challenge 2019 event log by B.F. van Dongen (4TU.ResearchData, doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1), licensed CC BY 4.0; identifiers, dates and event order are taken from it, record wording and gold are ours.
