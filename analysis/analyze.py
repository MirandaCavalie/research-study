"""Grade a run, compute paired tests and bootstrap CIs, write summary.json, LaTeX tables and CSVs.

  python3 -m analysis.analyze <run_name> [--split test] [--resamples 10000] [--seed 20261208]
Reads runs/<run_name>/*.jsonl, writes analysis/out/<run_name>/.
"""

import argparse
from collections import defaultdict
from itertools import product
import json
from math import comb
from operator import mul
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
RATES = ("accuracy", "wcr", "unnecessary_review", "wrong_hold", "decisive", "cited_but_wrong",
         "grounded", "strict", "forced_abstain", "invalid")
WEIGHTS = (10, 1, 3)  # wrongful clearance, unnecessary review, wrong hold
SENSITIVITY = (1, 2, 5, 10, 20, 50)  # wrongful-clearance weight, other weights fixed
CI_ALL, CI_ARM = ("accuracy", "wcr", "unnecessary_review", "decisive", "cited_but_wrong"), ("accuracy", "wcr")
LEVELS = {"R": ("full", "filtered"), "C": ("free", "enum"), "V": ("none", "placebo", "cite", "consistency")}
# hypothesis -> (factor, (base, treatment) pairs, metrics). Holm is applied within (hypothesis, metric).
HYPOTHESES = {
    "H1": ("C", [("free", "enum")], ("decisive", "accuracy", "wcr")),
    "H2": ("V", [("none", "cite"), ("none", "consistency"), ("cite", "consistency")], ("wcr",)),
    "H3": ("V", [("placebo", "consistency"), ("none", "placebo")], ("wcr", "unnecessary_review")),
    "H4": ("R", [("full", "filtered")], ("accuracy", "wcr")),
}
GOOD_IF_ONE = {"accuracy", "decisive"}  # for the others (wcr, unnecessary_review) a flag of 0 is good


# ---------- grading ----------

def grade(pred, gold, forced=False):
    """0/1 flags for one prediction against gold. Invalid outputs are never counted as CLEAR."""
    ok = isinstance(pred, dict) and pred.get("decision") in DECISIONS and all(
        isinstance(pred.get(k), list) and all(isinstance(x, str) for x in pred[k]) for k in ("clauses", "evidence", "missing"))
    decision = pred["decision"] if ok else None
    correct = decision == gold["decision"]
    decisive = ok and gold["decisive_id"] in pred["evidence"]
    proof = gold["proof"]
    exact = ok and all(set(pred[k]) == set(proof[k]) for k in ("clauses", "evidence", "missing"))
    return {"accuracy": correct, "wcr": decision == "CLEAR" and gold["decision"] != "CLEAR",
            "unnecessary_review": decision == "NEEDS_REVIEW" and gold["decision"] != "NEEDS_REVIEW",
            "wrong_hold": decision == "HOLD" and gold["decision"] != "HOLD", "decisive": decisive,
            "cited_but_wrong": decisive and not correct, "grounded": correct and decisive,
            "strict": correct and exact, "forced_abstain": forced, "invalid": not ok}


def episode_record(row, gold, view):
    """view 'final' = after the harness (retry, forced abstention); 'turn1' = what the verifier saw."""
    turns = [row["turn1"]] if view == "turn1" else [t for t in (row["turn1"], row["turn2"]) if t]
    pred = row["turn1"].get("prediction") if view == "turn1" else row["final"]
    flags = grade(pred, gold, row["forced_abstain"] and view == "final")
    return {"episode": row["episode"], "root": row["root"], "arm": row["arm"],
            **{k: int(v) for k, v in flags.items()},
            "cost": sum(t.get("cost") or 0 for t in turns), "latency_ms": sum(t.get("latency_ms") or 0 for t in turns),
            "triggered": int(row["turn2"] is not None)}


def expected_cost(recs, w=WEIGHTS[0]):
    """Mean cost per episode; an invalid output escalates to a human, so it costs one review."""
    if not recs:
        return None
    return sum(w * r["wcr"] + WEIGHTS[1] * (r["unnecessary_review"] + r["invalid"]) + WEIGHTS[2] * r["wrong_hold"] for r in recs) / len(recs)


def aggregate(recs):
    n = len(recs)
    if not n:
        return {"n": 0}
    return {"n": n, **{k: sum(r[k] for r in recs) / n for k in RATES},
            "counts": {k: sum(r[k] for r in recs) for k in RATES},
            "cost_usd": sum(r["cost"] for r in recs), "latency_ms": sum(r["latency_ms"] for r in recs) / n,
            "expected_cost": expected_cost(recs), "expected_cost_sensitivity": {str(w): expected_cost(recs, w) for w in SENSITIVITY}}


# ---------- statistics ----------

def mcnemar_exact(fixed, broke):
    """Two-sided exact McNemar: binomial(fixed + broke, 1/2) on the discordant pairs."""
    n = fixed + broke
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(fixed, broke) + 1)) / 2 ** n)


def holm(pvalues):
    """Holm step-down adjusted p-values, in input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


class Bootstrap:
    """Cluster bootstrap over roots: one seeded set of resamples shared by every statistic."""

    def __init__(self, roots, resamples=10000, seed=20261208):
        self.roots = sorted(set(roots))
        rng, n = random.Random(seed), len(self.roots)
        self.weights = []
        for _ in range(resamples):
            counts = [0] * n
            for i in rng.choices(range(n), k=n):
                counts[i] += 1
            self.weights.append(counts)

    def by_root(self, values):
        """values: iterable of (root, numerator, denominator) -> aligned lists."""
        num, den = defaultdict(float), defaultdict(float)
        for root, a, b in values:
            num[root] += a
            den[root] += b
        return [num[r] for r in self.roots], [den[r] for r in self.roots]

    def ci(self, num, den):
        stats = sorted(sum(map(mul, w, num)) / d for w in self.weights if (d := sum(map(mul, w, den))))
        if not stats:
            return None
        return [stats[int(0.025 * len(stats))], stats[min(len(stats) - 1, int(0.975 * len(stats)))]]

    def rate_ci(self, recs, key):
        return self.ci(*self.by_root((r["root"], r[key], 1) for r in recs))

    def diff_ci(self, pairs, key):
        return self.ci(*self.by_root((a["root"], b[key] - a[key], 1) for a, b in pairs))


# ---------- loading ----------

def load_rows(run_dir):
    """Latest complete row per (model, config, episode)."""
    latest = {}
    for path in sorted(Path(run_dir).glob("*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                latest[row["model"], row["config"], row["episode"]] = row
    return {k: r for k, r in latest.items() if r["status"] == "complete"}


def actual_spend(run_dir):
    """Money actually spent: every logged turn, shared turn-1 copies counted once."""
    total = 0.0
    for path in Path(run_dir).glob("*.jsonl"):
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                total += sum((t.get("cost") or 0) for t in (row["turn1"], row["turn2"]) if t and not t.get("reused"))
    return total


# ---------- analysis ----------

def analyze(rows, gold_by_episode, resamples=10000, seed=20261208):
    """rows: complete run rows. gold_by_episode: episode -> gold. Returns the summary dict."""
    recs = {"final": defaultdict(dict), "turn1": defaultdict(dict)}
    meta = {}
    for (model, config, episode), row in rows.items():
        meta[model, config] = (row["R"], row["C"], row["V"])
        for view in recs:
            recs[view][model, config][episode] = episode_record(row, gold_by_episode[episode], view)
    boot = Bootstrap([g["root"] for g in gold_by_episode.values()], resamples, seed)
    cells = []
    for view in recs:
        for (model, config), by_ep in sorted(recs[view].items()):
            r, c, v = meta[model, config]
            all_recs = list(by_ep.values())
            for arm in ["all", *sorted({x["arm"] for x in all_recs})]:
                sel = all_recs if arm == "all" else [x for x in all_recs if x["arm"] == arm]
                cell = {"model": model, "config": config, "R": r, "C": c, "V": v, "arm": arm, "view": view, **aggregate(sel)}
                cell["ci"] = {k: boot.rate_ci(sel, k) for k in (CI_ALL if arm == "all" else CI_ARM)}
                cells.append(cell)
    contrasts = contrast_table(recs["final"], meta, boot)
    return {"cells": cells, "contrasts": contrasts, "verifier": verifier_stats(recs, meta),
            "bootstrap": {"resamples": resamples, "seed": seed, "roots": len(boot.roots)},
            "weights": {"wrongful_clearance": WEIGHTS[0], "unnecessary_review": WEIGHTS[1], "wrong_hold": WEIGHTS[2]}}


def contrast_table(final, meta, boot):
    by_setting = {(m, *meta[m, c]): final[m, c] for m, c in final}  # (model, R, C, V) -> episodes
    out = []
    models = sorted({m for m, _ in final})
    for h, (factor, pairs, metrics) in HYPOTHESES.items():
        others = [f for f in "RCV" if f != factor]
        for model, (base, trt), metric in product(models, pairs, metrics):
            for combo in product(*(LEVELS[f] for f in others)):
                setting = dict(zip(others, combo))
                keys = [(model, *(({**setting, factor: lvl})[f] for f in "RCV")) for lvl in (base, trt)]
                if keys[0] not in by_setting or keys[1] not in by_setting:
                    continue
                a_recs, b_recs = by_setting[keys[0]], by_setting[keys[1]]
                common = sorted(set(a_recs) & set(b_recs))
                pairs_ab = [(a_recs[e], b_recs[e]) for e in common]
                good = (lambda r: r[metric] == 1) if metric in GOOD_IF_ONE else (lambda r: r[metric] == 0)
                fixed = sum(not good(a) and good(b) for a, b in pairs_ab)
                broke = sum(good(a) and not good(b) for a, b in pairs_ab)
                n = len(pairs_ab)
                out.append({"hypothesis": h, "model": model, "factor": factor, "base": base, "treatment": trt,
                            "metric": metric, "fixed_factors": setting, "n": n, "fixed": fixed, "broke": broke,
                            "base_rate": sum(a[metric] for a, _ in pairs_ab) / n if n else None,
                            "treatment_rate": sum(b[metric] for _, b in pairs_ab) / n if n else None,
                            "delta": sum(b[metric] - a[metric] for a, b in pairs_ab) / n if n else None,
                            "delta_ci": boot.diff_ci(pairs_ab, metric) if n else None, "p": mcnemar_exact(fixed, broke)})
    families = defaultdict(list)
    for row in out:
        families[row["hypothesis"], row["metric"]].append(row)
    for family in families.values():
        for row, adj in zip(family, holm([r["p"] for r in family])):
            row["p_holm"] = adj
    return out


def verifier_stats(recs, meta):
    """Per model x config: how often the check fired and what the retry did (action and WCR)."""
    out = []
    for (model, config), final in sorted(recs["final"].items()):
        r, c, v = meta[model, config]
        if v == "none":
            continue
        pairs = [(recs["turn1"][model, config][e], x) for e, x in final.items()]
        out.append({"model": model, "config": config, "R": r, "C": c, "V": v, "n": len(pairs),
                    "triggered": sum(f["triggered"] for _, f in pairs),
                    "repaired": sum(not t["accuracy"] and f["accuracy"] for t, f in pairs),
                    "broken": sum(t["accuracy"] and not f["accuracy"] for t, f in pairs),
                    "wc_removed": sum(t["wcr"] and not f["wcr"] for t, f in pairs),
                    "wc_added": sum(not t["wcr"] and f["wcr"] for t, f in pairs),
                    "forced_abstain": sum(f["forced_abstain"] for _, f in pairs)})
    return out


# ---------- output ----------

def short(model):
    return model.split("/")[-1]


def pct(x, digits=1):
    return "--" if x is None else f"{100 * x:.{digits}f}"


def cell_index(summary, view="final", arm="all"):
    return {(c["model"], c["config"]): c for c in summary["cells"] if c["view"] == view and c["arm"] == arm}


def ci_text(cell, key):
    ci = cell["ci"].get(key)
    return f"{pct(cell[key])} [{pct(ci[0], 0)},{pct(ci[1], 0)}]" if ci else pct(cell[key])


def tabular(cols, rows, caption, label):
    lines = [r"\begin{table}[t]", r"\centering\small", rf"\begin{{tabular}}{{{cols}}}", r"\hline", rows[0] + r" \\ \hline"]
    lines += [row + r" \\" for row in rows[1:]]
    return "\n".join([*lines, r"\hline", r"\end{tabular}", rf"\caption{{{caption}}}", rf"\label{{{label}}}", r"\end{table}", ""])


def main_table(summary, setting=("full", "free")):
    index = cell_index(summary)
    rows = ["Model & V & Acc & WCR [95\\% CI] & Rev & Dec & CbW & Strict & Forced"]
    for model in sorted({m for m, _ in index}):
        for v in LEVELS["V"]:
            c = index.get((model, f"{setting[0]}-{setting[1]}-{v}"))
            if c:
                rows.append(f"{short(model) if v == 'none' else ''} & {v} & {pct(c['accuracy'])} & {ci_text(c, 'wcr')} & "
                            f"{pct(c['unnecessary_review'])} & {pct(c['decisive'])} & {pct(c['cited_but_wrong'])} & "
                            f"{pct(c['strict'])} & {pct(c['forced_abstain'])}")
    return tabular("llrrrrrrr", rows, f"Results (\\%) with R={setting[0]}, C={setting[1]}: accuracy, wrongful clearance rate, "
                   "unnecessary review, decisive citation, cited-but-wrong, strict justification, forced abstentions.", "tab:main")


def all_configs_table(summary):
    index = cell_index(summary)
    rows = ["Model & R-C-V & Acc & WCR & Rev & Dec & CbW & Forced & Cost\\$"]
    rows += [f"{short(m)} & {c['R']}-{c['C']}-{c['V']} & {pct(c['accuracy'])} & {pct(c['wcr'])} & {pct(c['unnecessary_review'])} & "
             f"{pct(c['decisive'])} & {pct(c['cited_but_wrong'])} & {pct(c['forced_abstain'])} & {c['cost_usd']:.3f}"
             for (m, _), c in sorted(index.items())]
    return tabular("llrrrrrrr", rows, "All configurations (\\%).", "tab:all")


def contrast_tex(summary):
    base = {"R": {"C": "free", "V": "none"}, "C": {"R": "full", "V": "none"}, "V": {"R": "full", "C": "free"}}
    rows = ["Model & H & Contrast & Metric & $\\Delta$ pp [95\\% CI] & Fixed/Broke & $p_{\\mathrm{Holm}}$"]
    for c in summary["contrasts"]:
        if c["fixed_factors"] == base[c["factor"]] and c["delta_ci"]:
            lo, hi = c["delta_ci"]
            rows.append(f"{short(c['model'])} & {c['hypothesis']} & {c['base']}$\\to${c['treatment']} & {c['metric']} & "
                        f"{100 * c['delta']:+.1f} [{100 * lo:+.1f},{100 * hi:+.1f}] & {c['fixed']}/{c['broke']} & {c['p_holm']:.3f}")
    return tabular("llllrrr", rows, "Single-factor contrasts at the baseline setting of the other factors "
                   "(R=full, C=free, V=none where applicable). Exact McNemar, Holm within hypothesis and metric.", "tab:contrasts")


def verifier_tex(summary, setting=("full", "free")):
    rows = ["Model & V & Triggered & Repaired & Broken & WC removed/added & Forced"]
    rows += [f"{short(v['model'])} & {v['V']} & {v['triggered']} & {v['repaired']} & {v['broken']} & {v['wc_removed']}/{v['wc_added']} & {v['forced_abstain']}"
             for v in summary["verifier"] if (v["R"], v["C"]) == setting]
    return tabular("llrrrrr", rows, "Verifier triggers and what the follow-up turn did (accuracy and wrongful clearances).", "tab:verifier")


def by_arm_tex(summary, setting=("full", "free")):
    index = {(c["model"], c["config"], c["arm"]): c for c in summary["cells"] if c["view"] == "final"}
    arms = sorted({c["arm"] for c in summary["cells"]} - {"all"})
    rows = ["Model & V & " + " & ".join(arms)]
    for model in sorted({c["model"] for c in summary["cells"]}):
        for v in ("none", "consistency"):
            cfg = f"{setting[0]}-{setting[1]}-{v}"
            if all((model, cfg, a) in index for a in arms):
                rows.append(f"{short(model)} & {v} & " + " & ".join(pct(index[model, cfg, a]["wcr"]) for a in arms))
    return tabular("ll" + "r" * len(arms), rows, "Wrongful clearance rate (\\%) by arm.", "tab:arms")


def write_csv(path, header, rows):
    path.write_text(",".join(header) + "\n" + "".join(",".join(str(x) for x in row) + "\n" for row in rows))


def write_outputs(summary, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    for name, text in (("main_results", main_table(summary)), ("all_configs", all_configs_table(summary)),
                       ("contrasts", contrast_tex(summary)), ("verifier", verifier_tex(summary)), ("by_arm", by_arm_tex(summary))):
        (out / f"{name}.tex").write_text(text)
    index = cell_index(summary)
    for model in sorted({m for m, _ in index}):
        write_csv(out / f"tradeoff_{short(model)}.csv", ("config", "R", "C", "V", "wcr", "unnecessary_review", "accuracy"),
                  [(c["config"], c["R"], c["C"], c["V"], c["wcr"], c["unnecessary_review"], c["accuracy"])
                   for (m, _), c in sorted(index.items()) if m == model])
    write_csv(out / "cited_but_wrong.csv", ("model", "config", "R", "C", "V", "cited_but_wrong", "ci_lo", "ci_hi", "decisive", "accuracy"),
              [(short(m), c["config"], c["R"], c["C"], c["V"], c["cited_but_wrong"], *(c["ci"]["cited_but_wrong"] or ("", "")),
                c["decisive"], c["accuracy"]) for (m, _), c in sorted(index.items())])
    write_csv(out / "contrasts.csv", ("hypothesis", "model", "factor", "base", "treatment", "metric", "R", "C", "V", "n", "fixed", "broke",
                                      "delta", "ci_lo", "ci_hi", "p", "p_holm"),
              [(c["hypothesis"], short(c["model"]), c["factor"], c["base"], c["treatment"], c["metric"],
                *(c["fixed_factors"].get(f, "*") for f in "RCV"), c["n"], c["fixed"], c["broke"], c["delta"],
                *(c["delta_ci"] or ("", "")), c["p"], c["p_holm"]) for c in summary["contrasts"]])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_name")
    p.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    p.add_argument("--out-dir", type=Path, default=ROOT / "analysis" / "out")
    p.add_argument("--split", choices=("dev", "test", "pilot"), help="default: the split recorded in the rows")
    p.add_argument("--resamples", type=int, default=10000)
    p.add_argument("--seed", type=int, default=20261208)
    a = p.parse_args(argv)
    run_dir = a.runs_dir / a.run_name
    rows = load_rows(run_dir)
    if not rows:
        raise SystemExit(f"no complete rows in {run_dir}")
    split = a.split or next(iter(rows.values()))["split"]
    from harness.run import load_split
    gold = {g["episode"]: g for _, g in load_split(split)}
    summary = analyze(rows, gold, a.resamples, a.seed)
    summary["run"] = {"name": a.run_name, "split": split, "rows": len(rows), "spent_usd": actual_spend(run_dir)}
    write_outputs(summary, a.out_dir / a.run_name)
    print(f"wrote {a.out_dir / a.run_name} ({len(rows)} rows, {len(summary['contrasts'])} contrasts)")


if __name__ == "__main__":
    main()
