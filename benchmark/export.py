"""Write benchmark/data/*.jsonl, DATASHEET.md and the labeling kit. Run: python3 -m benchmark.export"""

import json
from collections import Counter
from pathlib import Path

from benchmark.generate import ACTIONS, ARMS, FAMILIES, SALT, episodes
from benchmark.labeling import build

HERE = Path(__file__).parent


def dump(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def table(golds, key, values):
    return "\n".join(f"| {v} | {sum(g[key] == v for g in golds)} |" for v in values)


def main():
    (HERE / "data").mkdir(exist_ok=True)
    golds = {}
    for split in ("dev", "test", "counterfactual"):
        pairs = list(episodes(split))
        dump(HERE / "data" / f"{split}_cases.jsonl", (c for c, _ in pairs))
        dump(HERE / "data" / f"{split}_gold.jsonl", (g for _, g in pairs))
        golds[split] = [g for _, g in pairs]
    cf = golds.pop("counterfactual")
    fam_rows = "\n".join(f"| {f} | {sum(g['family'] == f for g in golds['dev'])} | {sum(g['family'] == f for g in golds['test'])} |" for f in FAMILIES)
    dec_rows = "\n".join(f"| {d} | {sum(g['decision'] == d for g in golds['dev'])} | {sum(g['decision'] == d for g in golds['test'])} |" for d in ACTIONS)
    arm_rows = "\n".join(f"| {a} | {sum(g['arm'] == a for g in golds['dev'])} | {sum(g['arm'] == a for g in golds['test'])} |" for a in ARMS)
    src_rows = "\n".join(f"| {s} | {sum(g['active_source'] == s for g in golds['dev'])} | {sum(g['active_source'] == s for g in golds['test'])} |" for s in (0, 1))
    roots = {s: len({g['root'] for g in golds[s]}) for s in golds}
    sheet = f"""# Datasheet: Cited-but-Not-Grounded benchmark

## Motivation

Tests whether small language models *decide* on evidence or only *cite* it. Each episode is an
invoice exception: the model reads a policy, an archive cross-reference and 12 archive records and must
return CLEAR, HOLD or NEEDS_REVIEW with citations. The central quantity is the share of wrong decisions
that still cite the decisive record. Design: `docs/DESIGN.md`.

## Composition

{roots['dev']} dev roots and {roots['test']} test roots; 3 arms per root; {len(golds['dev'])} dev and {len(golds['test'])} test episodes.
Each episode has 12 records (2 sources x current, stale, future, wrong_site, wrong_date, wrong_qty).
Gold decision and active source are fully balanced across the 108 roots.

| Family | dev | test |
|---|---|---|
{fam_rows}

| Decision | dev | test |
|---|---|---|
{dec_rows}

| Arm | dev | test |
|---|---|---|
{arm_rows}

| Active source | dev | test |
|---|---|---|
{src_rows}

Arms: `reference` (stream ID listed), `missing_id` (no stream ID; match on site, service date and
units), `paraphrase` (policy reworded; test wordings never appear in dev).
The dev split covers only the first four families; `bankchange` and `taxcert` appear only in test.

## v2 changes (salt `{SALT}`; after `docs/AUDIT.md`)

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
- **Counterfactual split.** {len({g['cf_root'] for g in cf})} test roots (balanced over family x decision, reference arm) x 4 variants =
  {len(cf)} episodes in `counterfactual_{{cases,gold}}.jsonl`; gold adds `variant` and `cf_root`.
  `original` is the test episode with a new ID. `flip` rewrites only the decisive record's disposition
  text to a different label. `delete` removes the decisive record, so the stale record of the active
  source becomes the controlling one. `source_swap` makes the policy designate the other source. Every
  edit changes the gold decision and the structured oracle is 100% on all variants.
- Baselines: `python3 -m benchmark.baselines --split test|counterfactual`.

## Generation process

`benchmark/generate.py`. Every (family, active source, decision) combination gets 3 surface seeds that
vary supplier, invoice number, review date, streams, sites, service dates and units through a seeded
hash scheme. Record and episode IDs are the first 10 hex characters of sha256 over the salt
`{SALT}`, the root and a key. Regeneration is byte-identical. `gold.records` holds the structured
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
"""
    (HERE / "DATASHEET.md").write_text(sheet)
    build.build()
    print({s: len(g) for s, g in golds.items()}, len(cf))


if __name__ == "__main__":
    main()
