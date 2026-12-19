"""Diagnostics on a finished run, no API calls: where errors come from, per-label precision/recall, archive size.

  python3 -m analysis.diagnose main            # -> analysis/out/main/diagnose.json (+ printed tables)
  python3 -m analysis.diagnose p2p --config full-enum-none

Error split (mutually exclusive, per answer):
  grounded      correct and cites the decisive record
  lucky         correct without citing the decisive record
  selection     wrong and does not cite the decisive record; sub-typed by the role of the cited record it follows
  reasoning     wrong although the decisive record is cited (alone: `reasoning_sole`; with others: `reasoning_mixed`)
  invalid       malformed output
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from analysis.analyze import DECISIONS, ROOT, chosen, derive_arms, load_rows, well_formed

LABELS = (*DECISIONS, "INVALID")


def followed_role(pred, gold):
    """Role of the cited archive record the wrong decision follows (first match), else of the first cited one."""
    records = gold["records"]
    cited = [i for i in dict.fromkeys(pred["evidence"]) if i in records]
    if not cited:
        return "no_record"
    pick = next((i for i in cited if records[i]["disposition"] == pred["decision"]), cited[0])
    rec = records[pick]
    if rec["role"] == "current" and rec["source"] != gold["active_source"]:
        return "other_source"
    if rec["stream"] != gold["records"][gold["decisive_id"]]["stream"] and rec["source"] == gold["active_source"]:
        return "lookalike"
    return rec["role"] if rec["role"] in ("stale", "future") else "lookalike"


def category(pred, gold):
    if not well_formed(pred):
        return "invalid"
    correct = pred["decision"] == gold["decision"]
    ids = gold.get("decisive_ids") or [gold["decisive_id"]]
    cites = all(i in pred["evidence"] for i in ids)
    if correct:
        return "grounded" if cites else "lucky"
    if cites:
        archive = [i for i in dict.fromkeys(pred["evidence"]) if i in gold["records"]]
        return "reasoning_sole" if set(archive) == set(ids) else "reasoning_mixed"
    return "selection:" + followed_role(pred, gold)


def prf(confusion):
    """confusion[gold][pred] -> per-label precision/recall/f1 and macro-F1. INVALID is a prediction only."""
    out = {}
    for label in DECISIONS:
        tp = confusion[label][label]
        predicted = sum(confusion[g][label] for g in DECISIONS)
        actual = sum(confusion[label].values())
        p, r = (tp / predicted if predicted else None), (tp / actual if actual else None)
        out[label] = {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p and r else 0.0, "support": actual}
    out["macro_f1"] = sum(out[label]["f1"] for label in DECISIONS) / len(DECISIONS)
    return out


def diagnose(rows, gold, cases, configs, views=("model", "harness")):
    rows = {**rows, **derive_arms(rows)}
    size = {c["episode"]: len(c["archive"]) for c in cases}
    out = []
    for config in configs:
        for model in sorted({m for m, c, _ in rows if c == config}):
            for view in views:
                cats, conf, by_size = Counter(), {g: Counter() for g in DECISIONS}, defaultdict(lambda: [0, 0, 0])
                for (m, c, e), row in rows.items():
                    if (m, c) != (model, config) or e not in gold:
                        continue
                    pred, _ = chosen(row, view)
                    g = gold[e]
                    ok = well_formed(pred)
                    decision = pred["decision"] if ok else "INVALID"
                    cats[category(pred, g)] += 1
                    conf[g["decision"]][decision] += 1
                    s = by_size[size[e]]
                    s[0] += 1
                    s[1] += decision == g["decision"]
                    s[2] += decision == "CLEAR" and g["decision"] != "CLEAR"
                n = sum(cats.values())
                wrong = sum(v for k, v in cats.items() if k.startswith(("selection", "reasoning")))
                selection = sum(v for k, v in cats.items() if k.startswith("selection"))
                out.append({"model": model, "config": config, "view": view, "n": n, "categories": dict(cats),
                            "wrong": wrong, "selection_share": selection / wrong if wrong else None,
                            "confusion": {g: {p: conf[g][p] for p in LABELS} for g in DECISIONS}, "prf": prf(conf),
                            "by_archive_size": {str(k): {"n": v[0], "accuracy": v[1] / v[0], "wcr": v[2] / v[0]}
                                                for k, v in sorted(by_size.items())}})
    return out


def stress_table(rows, gold, view="model"):
    """Stress split: per model, config and level -> rates, and root-paired sign-flip tests between levels
    (n4 vs n24: more look-alikes; n12 vs joint: one vs two decisive records; reference arm only for joint)."""
    from analysis.analyze import episode_record, sign_flip_p
    rows = {**rows, **derive_arms(rows)}
    recs = defaultdict(dict)  # (model, config) -> (root, arm, level) -> record
    for (m, c, e), row in rows.items():
        g = gold.get(e)
        if g and g.get("stress"):
            recs[m, c][g["root"], g["arm"], g["stress"]] = {**episode_record(row, g, "harness" if c.endswith("consistency") else view),
                                                            "selection": int(category(chosen(row, view)[0], g).startswith("selection"))}
    out = []
    for (m, c), by in sorted(recs.items()):
        levels = sorted({k[2] for k in by}, key=lambda x: (x == "joint", int(x[1:]) if x != "joint" else 0))
        cell = {"model": m, "config": c, "levels": {}}
        for lv in levels:
            sel = [r for k, r in by.items() if k[2] == lv]
            cell["levels"][lv] = {"n": len(sel), **{k: sum(r[k] for r in sel) / len(sel) for k in
                                  ("accuracy", "wcr", "unnecessary_review", "grounded", "forced_abstain", "selection")}}
        for a, b, arms in (("n4", "n24", ("reference", "missing_id")), ("n12", "n24", ("reference", "missing_id")), ("n12", "joint", ("reference",))):
            for metric in ("accuracy", "wcr"):
                d = defaultdict(list)
                for (root, arm, lv), r in by.items():
                    if lv == a and arm in arms and (root, arm, b) in by:
                        d[root].append(by[root, arm, b][metric] - r[metric])
                diffs = [sum(v) / len(v) for v in d.values()]
                if diffs:
                    cell[f"{a}->{b}:{metric}"] = {"diff": sum(diffs) / len(diffs), "p": sign_flip_p(diffs), "roots": len(diffs)}
        out.append(cell)
    return out


def stress_report(table):
    for config in sorted({c["config"] for c in table}):
        print(f"\n== stress, {config}: accuracy / wrongful clearance by level; paired differences (points, p) ==")
        for c in (x for x in table if x["config"] == config):
            lv = "  ".join(f"{k}:{pct(v['accuracy'])}/{pct(v['wcr'])}" for k, v in c["levels"].items())
            tests = "  ".join(f"{k.split(':')[0]} {100 * c[k]['diff']:+.0f} (p={c[k]['p']:.3f})" for k in c if k.endswith(":accuracy"))
            print(c["model"].split("/")[-1][:30].ljust(31) + lv + "  | " + tests)


def pct(x):
    return "  -" if x is None else f"{100 * x:3.0f}"


def report(cells):
    for config, view in sorted({(c["config"], c["view"]) for c in cells}):
        sel = [c for c in cells if (c["config"], c["view"]) == (config, view)]
        print(f"\n== {config} [{view}]  errors: selection vs reasoning (% of all answers) ==")
        kinds = sorted({k for c in sel for k in c["categories"]})
        print("model".ljust(34) + " ".join(k.replace("selection:", "sel:")[:11].rjust(11) for k in kinds) + "  sel/wrong")
        for c in sel:
            print(c["model"].split("/")[-1][:33].ljust(34) + " ".join(pct(c["categories"].get(k, 0) / c["n"]).rjust(11) for k in kinds)
                  + "  " + pct(c["selection_share"]))
        print("precision/recall per label (P R)  |  macro-F1")
        for c in sel:
            print(c["model"].split("/")[-1][:33].ljust(34) + "  ".join(
                f"{d[:5]} {pct(c['prf'][d]['precision'])} {pct(c['prf'][d]['recall'])}" for d in DECISIONS) + f"  | {pct(c['prf']['macro_f1'])}")
        if len(sel[0]["by_archive_size"]) > 1:
            print("accuracy / wrongful clearance by archive size")
            for c in sel:
                print(c["model"].split("/")[-1][:33].ljust(34) + "  ".join(
                    f"{k}:{pct(v['accuracy'])}/{pct(v['wcr'])}(n={v['n']})" for k, v in c["by_archive_size"].items()))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_name")
    p.add_argument("--config", action="append", help="configs to report (default: full-enum-none and full-enum-consistency if present)")
    a = p.parse_args(argv)
    run_dir = ROOT / "runs" / a.run_name
    rows = load_rows(run_dir)
    from harness.run import load_split
    meta = json.loads((run_dir / "meta.json").read_text())
    pairs = load_split(meta.get("split") or next(iter(rows.values()))["split"])
    gold = {g["episode"]: g for _, g in pairs}
    have = {c for _, c, _ in {**rows, **derive_arms(rows)}}
    configs = a.config or [c for c in ("full-enum-none", "full-enum-consistency", "resolved-enum-none") if c in have]
    cells = diagnose(rows, gold, [c for c, _ in pairs], configs)
    out = ROOT / "analysis" / "out" / a.run_name / "diagnose.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    report(cells)
    if any(g.get("stress") for g in gold.values()):
        table = stress_table(rows, gold)
        cells = {"cells": cells, "stress": table}
        stress_report(table)
    out.write_text(json.dumps(cells, indent=1))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
