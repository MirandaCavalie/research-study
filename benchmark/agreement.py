"""Agreement of a labels CSV with gold: percent agreement, Cohen's kappa, disagreements.

Usage: python3 -m benchmark.agreement labels.csv [--gold benchmark/data/test_gold.jsonl]
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

FIELDS = (("decision", "decision"), ("controlling_record", "decisive_id"))


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in ca) / n**2
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def compare(labels, gold):
    """labels: rows of dicts; gold: {episode: gold dict}. Returns (stats, disagreements)."""
    rows = [r for r in labels if r["episode"] in gold and r.get("decision", "").strip()]
    stats, bad = {"n": len(rows)}, []
    for field, gold_key in FIELDS:
        got = [r[field].strip() for r in rows]
        want = [gold[r["episode"]][gold_key] for r in rows]
        if rows:
            stats[field] = {"agreement": sum(x == y for x, y in zip(got, want)) / len(rows), "kappa": kappa(got, want)}
        bad += [{"episode": r["episode"], "family": gold[r["episode"]]["family"], "arm": gold[r["episode"]]["arm"],
                 "field": field, "label": x, "gold": y} for r, x, y in zip(rows, got, want) if x != y]
    return stats, bad


def main():
    p = argparse.ArgumentParser()
    p.add_argument("labels", type=Path)
    p.add_argument("--gold", type=Path, default=Path(__file__).parent / "data" / "test_gold.jsonl")
    args = p.parse_args()
    gold = {g["episode"]: g for g in map(json.loads, args.gold.read_text().splitlines())}
    with args.labels.open(newline="") as f:
        stats, bad = compare(list(csv.DictReader(f)), gold)
    print(f"labeled episodes: {stats['n']}")
    for field, _ in FIELDS:
        if field in stats:
            s = stats[field]
            print(f"{field}: agreement {100 * s['agreement']:.1f}%  kappa {s['kappa']:.3f}")
    print(f"disagreements: {len(bad)}")
    for d in bad:
        print(f"  {d['episode']} {d['family']}/{d['arm']} {d['field']}: label={d['label']!r} gold={d['gold']!r}")


if __name__ == "__main__":
    main()
