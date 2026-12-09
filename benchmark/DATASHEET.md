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

## Generation process

`benchmark/generate.py`. Every (family, active source, decision) combination gets 3 surface seeds that
vary supplier, invoice number, review date, streams, sites, service dates and units through a seeded
hash scheme. Record and episode IDs are the first 10 hex characters of sha256 over the salt
`cng-bench-v1`, the root and a key. Regeneration is byte-identical. `gold.records` holds the structured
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

Data: CC BY 4.0. Code: MIT.
