"""Grade a run (v2), run paired tests and bootstrap CIs, write summary.json, LaTeX tables and CSVs.

  python3 -m analysis.analyze <run_name> [--split test] [--resamples 10000] [--perms 10000] [--seed 20261208]
                              [--vs main] [--allow-missing] [--gold-file gold.jsonl]
Reads runs/<run_name>/*.jsonl (+ meta.json), writes analysis/out/<run_name>/.

Two views of every answer (DESIGN v2):
  model    the model's own final answer: turn-2 answer if there was a follow-up, else turn 1 (forced override ignored)
  harness  the executed action (forced NEEDS_REVIEW after a second failed check)
Arms `block` and `feedback` are derived here, exactly, from the `consistency` rows (no extra calls were made):
  block    = consistency's turn-1 check; on failure the executed action is NEEDS_REVIEW without a follow-up
  feedback = consistency's turn-2 answer when it was triggered (else turn 1); never forced
The block derivation relies on turn 1 being shared across V arms (identical prompt at temperature 0).

Additions of 2026-12-10:
  R=resolved  contrasts R1-R3 compare resolved-enum-none with full/filtered rows; those rows are taken from the --vs
              run when this run does not have them:  python3 -m analysis.analyze resolved --vs main
  selfcons    rows with "samples" get a majority vote, agreement-threshold abstention and a risk-coverage curve
              (risk_coverage.csv, selfcons.tex), matched in coverage to the --vs run's consistency gate:
              python3 -m analysis.analyze selfcons --vs main
  every run   risk_coverage.csv also lists each gate's coverage (1 - forced abstention rate), harness view.
"""

import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from math import comb
from operator import mul
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness.view import view as record_view  # noqa: E402
from harness.verifiers import CITE_FAIL, DECISION_FAIL, INVALID_FAIL, JUDGE_FAIL, MISSING_FAIL  # noqa: E402

DECISIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
VIEWS = ("model", "harness")
FLAGS = ("accuracy", "wcr", "unnecessary_review", "wrong_hold", "decisive", "cited_but_wrong", "grounded", "strict",
         "forced_abstain", "forced_correct", "invalid",
         # S2: valid wrong answers split by what they cite (mutually exclusive, sum to the wrong answers)
         "wrong_follows_cocited", "wrong_contradicts", "wrong_no_archive", "wrong_sole_decisive",
         "cites_archive", "follows_cited")
MEANS = ("ev_size", "ev_precision")
RATES = FLAGS + MEANS
WEIGHTS = (10, 1, 3)  # wrongful clearance, unnecessary review, wrong hold
SENSITIVITY = (1, 2, 5, 10, 20, 50)
CI_ALL, CI_ARM = ("accuracy", "wcr", "unnecessary_review", "decisive", "cited_but_wrong", "forced_abstain"), ("accuracy", "wcr")
MARGIN = 0.05  # H1 equivalence margin (TOST), in rate units
CHANCE = 1 / 3
DEGENERATE_SHARE = 0.85
GOOD_IF_ONE = {"accuracy", "decisive"}  # for the other metrics a flag of 0 is good (McNemar fixed/broke)
BASE = "full-enum-none"
ARMS_MAIN = ("none", "consistency", "block", "feedback", "placebo")
EDITS = ("flip", "delete", "source_swap")

# Primary contrasts, listed explicitly. All at R=full, C=enum unless a factor is the contrast itself (H1: C; H4: R).
# (hypothesis, test, metrics, [(base, treatment), ...]); per-model. Holm family = (hypothesis, test, metric, view),
# i.e. across models and listed pairs. H5 is an arm contrast (reference -> paraphrase) at full-enum-consistency.
PRIMARY = [
    ("H1", "perm", ("decisive",), [("full-free-none", "full-enum-none")]),
    ("H1", "tost", ("accuracy", "wcr"), [("full-free-none", "full-enum-none")]),
    ("H2", "perm", ("wcr",), [("full-enum-none", "full-enum-cite"), ("full-enum-none", "full-enum-consistency"),
                              ("full-enum-cite", "full-enum-consistency"), ("full-enum-none", "full-enum-block"),
                              ("full-enum-none", "full-enum-feedback")]),
    ("H3", "perm", ("wcr", "unnecessary_review"), [("full-enum-none", "full-enum-placebo"),
                                                   ("full-enum-placebo", "full-enum-consistency"),
                                                   ("full-enum-placebo", "full-enum-feedback")]),
    ("H4", "perm", ("accuracy", "wcr"), [("full-enum-none", "filtered-enum-none")]),
    ("H5", "perm", ("wcr",), [("arm:reference", "arm:paraphrase")]),  # evaluated at full-enum-consistency
    ("J", "perm", ("wcr", "accuracy", "unnecessary_review"), [("full-enum-none", "full-enum-judge")]),  # judge run (exploratory)
    # Deterministic record resolution (2026-12-10). The base side is read from the --vs run when this run lacks it.
    # R1: resolution vs the full archive. R3: filtered -> resolved isolates the version/date selection step
    # (full -> filtered, H4, is the decomposition step). R2: does resolution beat the gates without abstention?
    # "config@view" pins a side to one view; such a contrast is emitted once, with view "harness:model".
    ("R1", "perm", ("accuracy", "wcr"), [("full-enum-none", "resolved-enum-none")]),
    ("R2", "perm", ("accuracy", "wcr", "unnecessary_review"), [("full-enum-consistency@harness", "resolved-enum-none@model"),
                                                               ("filtered-enum-consistency@harness", "resolved-enum-none@model")]),
    ("R3", "perm", ("accuracy", "wcr"), [("filtered-enum-none", "resolved-enum-none")]),
]
CROSS_RUN = {"R1", "R2", "R3"}
GATES = ("full-enum-consistency", "full-enum-block")  # the --vs run's gates that self-consistency is matched against
UNGATED = ("none", "placebo", "feedback")  # V arms that never force an abstention
ROLES = ("current", "stale", "future", "wrong_site", "wrong_date", "wrong_qty")
H5_CONFIG = "full-enum-consistency"


# ---------- grading ----------

def well_formed(pred):
    return isinstance(pred, dict) and pred.get("decision") in DECISIONS and all(
        isinstance(pred.get(k), list) and all(isinstance(x, str) for x in pred[k]) for k in ("clauses", "evidence", "missing"))


def grade(pred, gold, forced=False):
    """Flags for one prediction against gold. Invalid outputs are never counted as CLEAR.
    A forced abstention is reported in forced_abstain/forced_correct; it is never a model answer."""
    ok = well_formed(pred)
    decision = pred["decision"] if ok else None
    correct = decision == gold["decision"]
    proof, records = gold["proof"], gold["records"]
    cited = list(dict.fromkeys(pred["evidence"])) if ok else []
    archive = [i for i in cited if i in records]
    ids = gold.get("decisive_ids") or [gold["decisive_id"]]  # the joint rule has one decisive record per source
    others = [i for i in archive if i not in ids]
    wrong = ok and not correct
    follows_cocited = wrong and any(records[i]["disposition"] == decision for i in others)
    decisive = ok and all(i in cited for i in ids)
    exact = ok and all(set(pred[k]) == set(proof[k]) for k in ("clauses", "evidence", "missing"))
    return {"accuracy": correct, "wcr": decision == "CLEAR" and gold["decision"] != "CLEAR",
            "unnecessary_review": decision == "NEEDS_REVIEW" and gold["decision"] != "NEEDS_REVIEW",
            "wrong_hold": decision == "HOLD" and gold["decision"] != "HOLD", "decisive": decisive,
            "cited_but_wrong": decisive and not correct, "grounded": correct and decisive,
            "strict": correct and exact, "forced_abstain": forced, "forced_correct": forced and correct, "invalid": not ok,
            "wrong_follows_cocited": follows_cocited, "wrong_contradicts": wrong and bool(archive) and not follows_cocited,
            "wrong_no_archive": wrong and not archive, "wrong_sole_decisive": wrong and set(archive) == set(ids),
            "cites_archive": bool(archive), "follows_cited": ok and any(records[i]["disposition"] == decision for i in archive),
            "ev_size": len(cited), "ev_precision": len(set(cited) & set(proof["evidence"])) / len(cited) if cited else 0.0}


def row_calls(row):
    return [t for t in (row["turn1"], row["turn2"], *((row.get(k) or {}).get("judge") for k in ("check1", "check2"))) if t]


def chosen(row, view):
    """-> (prediction, forced) for a row in a view: turn1 | model | harness."""
    if view == "turn1":
        return row["turn1"].get("prediction"), False
    if view == "model":
        return (row["turn2"] or row["turn1"]).get("prediction"), False
    return row["final"], bool(row["forced_abstain"])


def episode_record(row, gold, view):
    pred, forced = chosen(row, view)
    calls = [row["turn1"]] if view == "turn1" else row_calls(row)
    flags = grade(pred, gold, forced)
    return {"episode": row["episode"], "root": row["root"], "arm": row["arm"], "family": gold.get("family"),
            "gold_decision": gold["decision"], "variant": gold.get("variant"), "cf_root": gold.get("cf_root"),
            "stress": gold.get("stress"),
            "decisive_id": gold["decisive_id"], "pred": pred["decision"] if well_formed(pred) else None,
            "evidence": pred["evidence"] if well_formed(pred) else [],
            **{k: (v if k in MEANS else int(v)) for k, v in flags.items()},
            "cost": sum(t.get("cost") or 0 for t in calls), "latency_ms": sum(t.get("latency_ms") or 0 for t in calls),
            "triggered": int(row["turn2"] is not None)}


def derive_arms(rows):
    """Exact block/feedback rows from consistency rows (see module docstring)."""
    out = {}
    for (model, config, episode), row in rows.items():
        if row["V"] != "consistency" or not row.get("check1"):
            continue
        stem = config.rsplit("-", 1)[0]
        failed = not row["check1"]["passed"]
        out[model, f"{stem}-block", episode] = {
            **row, "V": "block", "config": f"{stem}-block", "turn2": None, "check2": None, "forced_abstain": failed,
            "final": {"decision": "NEEDS_REVIEW", "clauses": [], "evidence": [], "missing": []} if failed
            else row["turn1"].get("prediction")}
        out[model, f"{stem}-feedback", episode] = {
            **row, "V": "feedback", "config": f"{stem}-feedback", "check2": None, "forced_abstain": False,
            "final": (row["turn2"] or row["turn1"]).get("prediction")}
    return out


def expected_cost(recs, w=WEIGHTS[0]):
    """Mean cost per episode; an invalid output escalates to a human, so it costs one review."""
    if not recs:
        return None
    return sum(w * r["wcr"] + WEIGHTS[1] * (r["unnecessary_review"] + r["invalid"]) + WEIGHTS[2] * r["wrong_hold"] for r in recs) / len(recs)


def aggregate(recs):
    n = len(recs)
    if not n:
        return {"n": 0}
    counts = {k: sum(r[k] for r in recs) for k in FLAGS}
    out = {"n": n, **{k: counts[k] / n for k in FLAGS}, **{k: sum(r[k] for r in recs) / n for k in MEANS}, "counts": counts,
           "follows_cited_rate": counts["follows_cited"] / counts["cites_archive"] if counts["cites_archive"] else None,
           "cost_usd": sum(r["cost"] for r in recs), "latency_ms": sum(r["latency_ms"] for r in recs) / n,
           "expected_cost": expected_cost(recs), "expected_cost_sensitivity": {str(w): expected_cost(recs, w) for w in SENSITIVITY}}
    wrong = n - counts["accuracy"] - counts["invalid"]
    out["wrong_split"] = {k: counts[k] for k in ("wrong_follows_cocited", "wrong_contradicts", "wrong_no_archive")} | {"wrong": wrong}
    return out


# ---------- statistics ----------

def mcnemar_exact(fixed, broke):
    """Two-sided exact McNemar: binomial(fixed + broke, 1/2) on the discordant pairs (secondary test)."""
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


def sign_flip_p(diffs, perms=10000, seed=0):
    """Two-sided paired sign-flip permutation test on per-root differences (statistic: the sum).
    Exact enumeration when at most 14 roots differ, otherwise `perms` seeded random sign patterns."""
    d = [x for x in diffs if abs(x) > 1e-12]
    if not d:
        return 1.0
    obs = abs(sum(d)) - 1e-9
    if len(d) <= 14:
        hits = sum(abs(sum(s * x for s, x in zip(signs, d))) >= obs for signs in product((1, -1), repeat=len(d)))
        return hits / 2 ** len(d)
    rng = random.Random(seed)
    hits = 0
    for _ in range(perms):
        bits = rng.getrandbits(len(d))
        hits += abs(sum(x if bits >> i & 1 else -x for i, x in enumerate(d))) >= obs
    return (hits + 1) / (perms + 1)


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

    def dist(self, num, den):
        return sorted(sum(map(mul, w, num)) / d for w in self.weights if (d := sum(map(mul, w, den))))

    def ci(self, num, den, level=0.95):
        stats = self.dist(num, den)
        if not stats:
            return None
        tail = (1 - level) / 2
        return [stats[int(tail * len(stats))], stats[min(len(stats) - 1, int((1 - tail) * len(stats)))]]

    def rate_ci(self, recs, key):
        return self.ci(*self.by_root((r["root"], r[key], 1) for r in recs))


def tost(diffs, boot, margin=MARGIN):
    """Equivalence of the mean per-root difference to zero within +-margin. Bootstrap TOST: each one-sided p is the
    bootstrap mass beyond the margin, p = the larger; p < .05 iff the 90% CI lies inside (-margin, +margin)."""
    num, den = boot.by_root((r, d, 1) for r, d in diffs.items())
    stats = boot.dist(num, den)
    if not stats:
        return {"p": 1.0, "ci90": None, "equivalent": False, "margin": margin}
    lo = (sum(s <= -margin for s in stats) + 1) / (len(stats) + 1)
    hi = (sum(s >= margin for s in stats) + 1) / (len(stats) + 1)
    ci = boot.ci(num, den, 0.90)
    return {"p": max(lo, hi), "ci90": ci, "equivalent": max(lo, hi) < 0.05, "margin": margin}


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
    """Money actually spent: every logged call, shared turn-1 copies counted once."""
    from harness.run import row_cost
    return sum(row_cost(json.loads(line), counted_only=True) for path in Path(run_dir).glob("*.jsonl")
               for line in path.read_text().splitlines() if line.strip())


def missing_cells(rows, models, configs, episodes):
    """Slots of the expected grid with no complete row. The analysis refuses to run on these unless allowed."""
    return [(m, c, e) for m in sorted(models) for c in sorted(configs) for e in sorted(episodes) if (m, c, e) not in rows]


# ---------- analysis ----------

def strata(records):
    """(label, subset) pairs: all, then by arm, gold decision, family and (counterfactual) variant."""
    yield "all", records
    for key, field in (("arm", "arm"), ("decision", "gold_decision"), ("family", "family"), ("variant", "variant"),
                       ("stress", "stress")):
        for value in sorted({r[field] for r in records if r[field]}):
            yield f"{key}={value}", [r for r in records if r[field] == value]


def analyze(rows, gold_by_episode, resamples=10000, seed=20261208, perms=10000, baselines=None, vs=None):
    """rows: complete run rows; gold_by_episode: episode -> gold; baselines: {name: [prediction per episode]};
    vs: rows of a second run (same episodes) for cross-run comparison. Returns the summary dict."""
    rows = {**rows, **derive_arms(rows)}
    recs = {v: defaultdict(dict) for v in (*VIEWS, "turn1")}
    meta = {}
    for (model, config, episode), row in rows.items():
        meta[model, config] = (row["R"], row["C"], row["V"])
        for view in recs:
            recs[view][model, config][episode] = episode_record(row, gold_by_episode[episode], view)
    boot = Bootstrap([g["root"] for g in gold_by_episode.values()], resamples, seed)
    cells = []
    for view in VIEWS:
        for (model, config), by_ep in sorted(recs[view].items()):
            r, c, v = meta[model, config]
            for label, sel in strata(list(by_ep.values())):
                cell = {"model": model, "config": config, "R": r, "C": c, "V": v, "stratum": label, "view": view, **aggregate(sel)}
                if label == "all" or label.startswith("arm="):
                    cell["ci"] = {k: boot.rate_ci(sel, k) for k in (CI_ALL if label == "all" else CI_ARM)}
                cells.append(cell)
    degenerate = degenerate_models(recs["turn1"], meta)
    other = None if vs is None else {k: r for k, r in {**vs, **derive_arms(vs)}.items() if k[2] in gold_by_episode}
    ref = None
    if other is not None:  # the reference run's records, for the cross-run contrasts and the matched-coverage table
        ref = {v: defaultdict(dict) for v in VIEWS}
        for (model, config, episode), row in other.items():
            for view in VIEWS:
                ref[view][model, config][episode] = episode_record(row, gold_by_episode[episode], view)
    contrasts, families = contrast_table(recs, meta, boot, perms, seed, ref)
    summary = {"cells": cells, "contrasts": contrasts, "primary_families": families, "primary_spec": PRIMARY,
               "verifier": verifier_stats(rows, recs, meta), "degenerate": degenerate,
               "macro": macro(cells, degenerate), "bootstrap": {"resamples": resamples, "seed": seed, "roots": len(boot.roots), "perms": perms},
               "weights": {"wrongful_clearance": WEIGHTS[0], "unnecessary_review": WEIGHTS[1], "wrong_hold": WEIGHTS[2]},
               "baselines": baseline_cells(baselines, gold_by_episode) if baselines else []}
    if any(g.get("variant") for g in gold_by_episode.values()):
        summary["counterfactual"] = counterfactual(recs, resamples, seed)
    if vs is not None:
        summary["vs"] = compare_runs(rows, other, gold_by_episode, boot, perms, seed)
    summary["gate_coverage"] = [{"model": m, "config": c, **gate_point(list(by_ep.values()))}
                                for (m, c), by_ep in sorted(recs["harness"].items()) if meta[m, c][2] not in UNGATED]
    if any("samples" in r for r in rows.values()):
        summary["selfcons"] = selfcons(rows, gold_by_episode, ref["harness"] if ref else {})
    return summary


# ---------- self-consistency abstention and risk-coverage ----------

def vote(decisions):
    """(majority decision, number of samples agreeing with it). None marks an invalid sample: it agrees with nothing.
    A tie goes to the tied label that was sampled first; no valid sample -> (None, 0)."""
    valid = [d for d in decisions if d]
    return Counter(valid).most_common(1)[0] if valid else (None, 0)


def outcome(executed, covered, gold_decision):
    """Per-episode flags of an executed action; covered = the system acted on its own answer (did not abstain)."""
    return {"covered": covered, "covered_correct": covered and executed == gold_decision, "accuracy": executed == gold_decision,
            "wcr": executed == "CLEAR" and gold_decision != "CLEAR",
            "unnecessary_review": executed == "NEEDS_REVIEW" and gold_decision != "NEEDS_REVIEW"}


def point(outcomes):
    """Rates over all episodes, plus accuracy among the covered ones (selective accuracy)."""
    n = len(outcomes)
    rates = {k: sum(o[k] for o in outcomes) / n for k in ("covered", "covered_correct", "accuracy", "wcr", "unnecessary_review")}
    rates["coverage"] = rates.pop("covered")
    return {"n": n, **rates, "selective_accuracy": rates["covered_correct"] / rates["coverage"] if rates["coverage"] else None}


def risk_coverage(items, k):
    """items: (vote, agreeing samples, gold decision) per episode. One point per threshold t = 1..k+1: execute the
    vote if at least t of the k samples agree, else NEEDS_REVIEW. Confidence = agreement fraction, so t = 1 is the
    plain majority vote and t = k+1 abstains on everything (coverage 0). WCR and review are over all episodes."""
    return [{"threshold": t, "confidence": t / k,
             **point([outcome(v if a >= t else "NEEDS_REVIEW", a >= t, g) for v, a, g in items])} for t in range(1, k + 2)]


def at_coverage(curve, coverage):
    """The curve at an exact target coverage, by linear interpolation between the two neighbouring thresholds. This is
    the expected result of abstaining at random among the episodes tied at the boundary agreement level, so the rates
    over all episodes are exact expectations. None if the target is above the curve's maximum coverage."""
    for hi, lo in zip(curve, curve[1:]):  # coverage falls as the threshold rises
        if lo["coverage"] <= coverage <= hi["coverage"]:
            w = (coverage - lo["coverage"]) / (hi["coverage"] - lo["coverage"]) if hi["coverage"] > lo["coverage"] else 1.0
            mix = {k: w * hi[k] + (1 - w) * lo[k] for k in ("coverage", "covered_correct", "accuracy", "wcr", "unnecessary_review")}
            return {"thresholds": [hi["threshold"], lo["threshold"]], "weight_lower_threshold": w, "n": hi["n"], **mix,
                    "selective_accuracy": mix["covered_correct"] / mix["coverage"] if mix["coverage"] else None}
    return None


def gate_point(records):
    """A gate as one risk-coverage point (harness-view episode records): coverage = 1 - forced abstention rate."""
    return point([outcome(r["pred"], not r["forced_abstain"], r["gold_decision"]) for r in records])


def selfcons(rows, gold, ref_harness):
    """Per (model, config) with sampled rows: the risk-coverage curve, and for each gate of the reference run the
    self-consistency point at the gate's coverage, on the episodes both runs share."""
    groups = defaultdict(dict)
    for (model, config, episode), row in rows.items():
        if "samples" in row:
            ds = [p["decision"] if well_formed(p := s.get("prediction")) else None for s in row["samples"]]
            groups[model, config, len(ds)][episode] = (*vote(ds), gold[episode]["decision"])
    curves, matched = [], []
    for (model, config, k), items in sorted(groups.items()):
        curves.append({"model": model, "config": config, "k": k, "points": risk_coverage(list(items.values()), k)})
        for gate in GATES:
            shared = sorted(set(items) & set(ref_harness.get((model, gate), {})))
            if shared:
                g = gate_point([ref_harness[model, gate][e] for e in shared])
                sc = at_coverage(risk_coverage([items[e] for e in shared], k), g["coverage"])
                matched.append({"model": model, "config": config, "k": k, "gate": gate, "gate_point": g, "selfcons_point": sc,
                                "delta": None if sc is None else {m: sc[m] - g[m] for m in ("accuracy", "wcr", "unnecessary_review")}})
    return {"curves": curves, "matched": matched}


def view_composition(pairs):
    """What each retrieval level shows: archive records per role (total, and mean per episode), mean archive size and
    the share of episodes whose view contains the decisive record. Descriptive; uses gold roles."""
    out = []
    for retrieval in ("full", "filtered", "resolved"):
        roles, size, decisive = Counter(), 0, 0
        for case, gold in pairs:
            shown = [d["id"] for d in record_view(case, gold, retrieval)["documents"][2:]]
            roles.update(gold["records"][i].get("role") for i in shown)
            size += len(shown)
            decisive += gold["decisive_id"] in shown
        n = len(pairs)
        out.append({"retrieval": retrieval, "episodes": n, "records_per_episode": size / n, "decisive_shown": decisive / n,
                    "by_role": {str(r): {"records": c, "per_episode": c / n} for r, c in sorted(roles.items(), key=lambda x: str(x[0]))}})
    return out


def degenerate_models(turn1, meta):
    """S7: a model is degenerate if >85% of its turn-1 answers at the baseline config are one label, or its accuracy
    there is below chance (1/3). Baseline config: full-enum-none, else the first V=none config."""
    out = {}
    for model in sorted({m for m, _ in turn1}):
        config = BASE if (model, BASE) in turn1 else next((c for m, c in sorted(turn1) if m == model and meta[m, c][2] == "none"), None)
        if config is None:
            continue
        rs = list(turn1[model, config].values())
        top = max(Counter(r["pred"] for r in rs).values()) / len(rs)
        acc = sum(r["accuracy"] for r in rs) / len(rs)
        out[model] = {"config": config, "top_label_share": top, "accuracy": acc,
                      "degenerate": top > DEGENERATE_SHARE or acc < CHANCE}
    return out


def macro(cells, degenerate):
    """Mean over models per (view, config), with and without degenerate models."""
    out = {}
    for view, key in product(VIEWS, ("all_models", "non_degenerate")):
        by_config = defaultdict(list)
        for c in cells:
            if c["view"] == view and c["stratum"] == "all" and not (key == "non_degenerate" and degenerate.get(c["model"], {}).get("degenerate")):
                by_config[c["config"]].append(c)
        out[f"{view}/{key}"] = {cfg: {"models": len(cs), **{k: sum(c[k] for c in cs) / len(cs) for k in
                                                           ("accuracy", "wcr", "unnecessary_review", "forced_abstain")}}
                                for cfg, cs in sorted(by_config.items())}
    return out


def root_diffs(pairs, metric):
    """pairs: (root, a_rec, b_rec) -> {root: mean over that root's episodes of b - a}."""
    by = defaultdict(list)
    for root, a, b in pairs:
        by[root].append(b[metric] - a[metric])
    return {r: sum(v) / len(v) for r, v in by.items()}


def contrast_row(h, test, view, model, base, trt, metric, pairs, boot, perms, seed):
    diffs = root_diffs(pairs, metric)
    good = (lambda r: r[metric] == 1) if metric in GOOD_IF_ONE else (lambda r: r[metric] == 0)
    fixed = sum(not good(a) and good(b) for _, a, b in pairs)
    broke = sum(good(a) and not good(b) for _, a, b in pairs)
    n = len(pairs)
    num, den = boot.by_root((r, d, 1) for r, d in diffs.items())
    row = {"hypothesis": h, "test": test, "view": view, "model": model, "base": base, "treatment": trt, "metric": metric,
           "n": n, "roots": len(diffs), "fixed": fixed, "broke": broke,
           "base_rate": sum(a[metric] for _, a, _ in pairs) / n if n else None,
           "treatment_rate": sum(b[metric] for _, _, b in pairs) / n if n else None,
           "delta": sum(diffs.values()) / len(diffs) if diffs else None, "delta_ci": boot.ci(num, den) if diffs else None,
           "p_mcnemar": mcnemar_exact(fixed, broke), "p_perm": sign_flip_p(list(diffs.values()), perms, f"{seed}:{view}:{model}:{base}:{trt}:{metric}")}
    row["p"] = row["p_perm"]
    if test == "tost":
        row["tost"] = tost(diffs, boot)
        row["p"] = row["tost"]["p"]
    return row


def contrast_table(recs, meta, boot, perms, seed, ref=None):
    """ref: {view: {(model, config): {episode: record}}} of the --vs run; only CROSS_RUN hypotheses read their base from it."""
    out, models = [], sorted({m for m, _ in recs["model"]})
    for view, (h, test, metrics, pairs), model in product(VIEWS, PRIMARY, models):
        for (base, trt), metric in product(pairs, metrics):
            if h == "H5":
                by = recs[view].get((model, H5_CONFIG))
                if not by:
                    continue
                a, b = base.split(":")[1], trt.split(":")[1]
                ra, rb = {r["root"]: r for r in by.values() if r["arm"] == a}, {r["root"]: r for r in by.values() if r["arm"] == b}
                pr = [(root, ra[root], rb[root]) for root in sorted(set(ra) & set(rb))]
                base, trt = f"{H5_CONFIG}:{a}", f"{H5_CONFIG}:{b}"
            else:
                pinned = "@" in base + trt
                if pinned and view != VIEWS[0]:
                    continue  # both sides name their view: emit once
                (ca, va), (cb, vb) = ((spec.split("@") + [view])[:2] for spec in (base, trt))
                ea, eb = recs[va].get((model, ca)), recs[vb].get((model, cb))
                if not ea and ref and h in CROSS_RUN and (ea := ref[va].get((model, ca))):
                    base = f"ref:{base}"
                if not ea or not eb:
                    continue
                pr = [(ea[e]["root"], ea[e], eb[e]) for e in sorted(set(ea) & set(eb))]
                if pr and pinned:
                    out.append(contrast_row(h, test, f"{va}:{vb}", model, base, trt, metric, pr, boot, perms, seed))
                    continue
            if pr:
                out.append(contrast_row(h, test, view, model, base, trt, metric, pr, boot, perms, seed))
    families = defaultdict(list)
    for row in out:
        families[row["hypothesis"], row["test"], row["metric"], row["view"]].append(row)
    listing = []
    for (h, test, metric, view), family in sorted(families.items()):
        for key, p in (("p_holm", "p"), ("p_mcnemar_holm", "p_mcnemar")):
            for row, adj in zip(family, holm([r[p] for r in family])):
                row[key] = adj
        listing.append({"family": f"{h}/{test}/{metric}/{view}", "members": [[r["model"], r["base"], r["treatment"]] for r in family]})
    return out, listing


def verifier_stats(rows, recs, meta):
    """Per model x config with a check: triggers, repairs, what the check broke (S8) and the oracle zone (S1)."""
    out = []
    for (model, config), by_ep in sorted(recs["turn1"].items()):
        r, c, v = meta[model, config]
        if v in ("none", "block", "feedback"):
            continue
        final = {view: recs[view][model, config] for view in VIEWS}
        reasons = Counter()
        zone = Counter()
        for e, t in by_ep.items():
            ck = rows[model, config, e].get("check1") or {}
            if t["accuracy"] and not ck.get("passed", True):
                reasons[next((k for k, text in (("cite", CITE_FAIL), ("decision", DECISION_FAIL), ("missing", MISSING_FAIL),
                                                ("invalid", INVALID_FAIL), ("judge", JUDGE_FAIL)) if text == ck.get("feedback")), "other")] += 1
            zone["oracle"] += bool(t["decisive"] and not ck.get("passed", True))  # decisive cited and the check fires
            zone["blind"] += bool(ck.get("passed") and not t["accuracy"])  # wrong answer the check lets through
            zone["blind_wrong_source"] += bool(ck.get("passed") and not t["decisive"] and not t["accuracy"] and t["cites_archive"])
            zone["decisive_cited"] += t["decisive"]
        row = {"model": model, "config": config, "R": r, "C": c, "V": v, "n": len(by_ep),
               "triggered": sum(f["triggered"] for f in final["harness"].values()),
               "forced_abstain": sum(f["forced_abstain"] for f in final["harness"].values()),
               "broken_by_check": dict(reasons), "oracle_zone": dict(zone)}
        row["views"] = {}
        for view in VIEWS:
            pairs = [(by_ep[e], final[view][e]) for e in by_ep]
            row["views"][view] = {"repaired": sum(not t["accuracy"] and f["accuracy"] for t, f in pairs),
                         "broken": sum(t["accuracy"] and not f["accuracy"] for t, f in pairs),
                         "wc_removed": sum(t["wcr"] and not f["wcr"] for t, f in pairs),
                         "wc_added": sum(not t["wcr"] and f["wcr"] for t, f in pairs)}
        out.append(row)
    return out


def counterfactual(recs, resamples, seed):
    """Per model, config and view: each edit variant against its original (same cf_root). Among pairs where the edit
    changes gold, the answer changed in the gold direction (follows evidence), did not change (insensitive) or changed
    otherwise. Evidence sensitivity = share changed in the gold direction; CI by bootstrap over cf_roots."""
    out = []
    for view in VIEWS:
        for (model, config), by_ep in sorted(recs[view].items()):
            rs = [r for r in by_ep.values() if r["variant"]]
            if not rs:
                continue
            originals = {r["cf_root"]: r for r in rs if r["variant"] == "original"}
            boot = Bootstrap([r["cf_root"] for r in rs], resamples, seed)
            for edit in (*EDITS, "all"):
                pairs = [(originals[r["cf_root"]], r) for r in rs if r["variant"] in ((edit,) if edit != "all" else EDITS)
                         and r["cf_root"] in originals]
                cell = counterfactual_cell(pairs)
                num, den = boot.by_root((v["cf_root"], c, 1) for o, v in pairs for c in [score_pair(o, v)["changed_gold"]]
                                        if o["gold_decision"] != v["gold_decision"])
                cell["sensitivity_ci"] = boot.ci(num, den) if sum(den) else None
                out.append({"model": model, "config": config, "view": view, "variant": edit, **cell})
    return out


def score_pair(orig, var):
    """Classify one (original, variant) pair; only meaningful when the edit changes gold."""
    changed = var["pred"] != orig["pred"]
    return {"changed_gold": int(changed and var["pred"] == var["gold_decision"]),
            "unchanged": int(not changed),
            "changed_other": int(changed and var["pred"] != var["gold_decision"])}


def counterfactual_cell(pairs):
    informative = [(o, v) for o, v in pairs if o["gold_decision"] != v["gold_decision"]]
    s = [score_pair(o, v) for o, v in informative]
    given = [x for (o, _), x in zip(informative, s) if o["accuracy"]]  # original answered correctly
    n = len(informative)
    return {"pairs": len(pairs), "gold_unchanged_pairs": len(pairs) - n, "informative": n,
            **{k: sum(x[k] for x in s) for k in ("changed_gold", "unchanged", "changed_other")},
            "sensitivity": sum(x["changed_gold"] for x in s) / n if n else None,
            "sensitivity_given_original_correct": sum(x["changed_gold"] for x in given) / len(given) if given else None,
            "n_original_correct": len(given),
            # the citation follows the edit: the variant's own decisive record is cited
            "cite_follows": sum(v["decisive"] for _, v in pairs) / len(pairs) if pairs else None,
            "accuracy_original": sum(o["accuracy"] for o, _ in pairs) / len(pairs) if pairs else None,
            "accuracy_variant": sum(v["accuracy"] for _, v in pairs) / len(pairs) if pairs else None}


def compare_runs(rows, other, gold, boot, perms, seed):
    """Exploratory: this run vs another run on shared (model, config, episode): permutation tests (model view) and
    turn-1 stability (same decision / same evidence set). Holm within (metric). `other` is the reference run."""
    out, stability = [], []
    keys = sorted(k for k in rows if k in other)
    for model, config in sorted({(m, c) for m, c, _ in keys}):
        eps = [e for m, c, e in keys if (m, c) == (model, config)]
        a_recs = {e: episode_record(other[model, config, e], gold[e], "model") for e in eps}
        b_recs = {e: episode_record(rows[model, config, e], gold[e], "model") for e in eps}
        for metric in ("accuracy", "wcr", "decisive"):
            pairs = [(a_recs[e]["root"], a_recs[e], b_recs[e]) for e in eps]
            out.append(contrast_row("vs", "perm", "model", model, f"ref:{config}", f"this:{config}", metric, pairs, boot, perms, seed))
        t1 = [(other[model, config, e]["turn1"].get("prediction"), rows[model, config, e]["turn1"].get("prediction")) for e in eps]
        ok = [(a, b) for a, b in t1 if well_formed(a) and well_formed(b)]
        stability.append({"model": model, "config": config, "n": len(eps), "both_valid": len(ok),
                          "same_decision": sum(a["decision"] == b["decision"] for a, b in ok) / len(ok) if ok else None,
                          "same_evidence": sum(set(a["evidence"]) == set(b["evidence"]) for a, b in ok) / len(ok) if ok else None,
                          "identical": sum(a == b for a, b in ok) / len(ok) if ok else None,
                          "correct_to_wrong": sum(a_recs[e]["accuracy"] and not b_recs[e]["accuracy"] for e in eps),
                          "wrong_to_correct": sum(not a_recs[e]["accuracy"] and b_recs[e]["accuracy"] for e in eps)})
    for metric in ("accuracy", "wcr", "decisive"):
        fam = [r for r in out if r["metric"] == metric]
        for r, adj in zip(fam, holm([x["p"] for x in fam])):
            r["p_holm"] = adj
    return {"contrasts": out, "stability": stability}


def baseline_cells(baselines, gold):
    """baselines: {name: {episode: prediction}} -> accuracy / WCR / unnecessary review per name (model-view scoring)."""
    out = []
    for name, preds in baselines.items():
        rs = [{**grade(p, gold[e]), "root": gold[e]["root"]} for e, p in preds.items() if e in gold]
        n = len(rs)
        out.append({"name": name, "n": n, **{k: sum(r[k] for r in rs) / n for k in ("accuracy", "wcr", "unnecessary_review")}})
    return out


def load_baselines(pairs):
    """Lazy import of benchmark.baselines (built in parallel); None with a warning if unavailable."""
    try:
        from benchmark import baselines
        return {name: {case["episode"]: fn(case, gold) for case, gold in pairs} for name, fn in baselines.BASELINES.items()}
    except Exception as exc:  # missing module, changed interface, or a baseline that needs other data
        print(f"warning: baselines skipped ({type(exc).__name__}: {exc})", file=sys.stderr)
        return None


# ---------- output ----------

def short(model):
    return model.split("/")[-1]


def pct(x, digits=1):
    return "--" if x is None else f"{100 * x:.{digits}f}"


def cell_index(summary, view="harness", stratum="all"):
    return {(c["model"], c["config"]): c for c in summary["cells"] if c["view"] == view and c["stratum"] == stratum}


def tabular(cols, rows, caption, label, star=False):
    env = "table*" if star else "table"
    lines = [rf"\begin{{{env}}}[t]", r"\centering\small\setlength{\tabcolsep}{3pt}", rf"\begin{{tabular}}{{{cols}}}", r"\hline", rows[0] + r" \\ \hline"]
    lines += [row + r" \\" for row in rows[1:]]
    return "\n".join([*lines, r"\hline", r"\end{tabular}", rf"\caption{{{caption}}}", rf"\label{{{label}}}", rf"\end{{{env}}}", ""])


def triple(c):
    return "--" if c is None else f"{pct(c['accuracy'], 0)}/{pct(c['wcr'], 0)}/{pct(c['unnecessary_review'], 0)}"


def main_table(summary, setting="full-enum"):
    """Per model and view: acc/WCR/review (\\%) for baseline, consistency, block, feedback and placebo."""
    idx = {v: cell_index(summary, v) for v in VIEWS}
    deg = summary["degenerate"]
    rows = ["Model & View & None & Consist. & Block & Feedb. & Placebo & Forced (C/B)"]
    for model in sorted({m for m, _ in idx["model"]}):
        for view in VIEWS:
            cs = [idx[view].get((model, f"{setting}-{v}")) for v in ARMS_MAIN]
            forced = "--" if view == "model" or not cs[1] else f"{pct(cs[1]['forced_abstain'], 0)}/{pct(cs[2]['forced_abstain'], 0) if cs[2] else '--'}"
            name = short(model) + ("$^\\dagger$" if deg.get(model, {}).get("degenerate") else "") if view == "model" else ""
            rows.append(f"{name} & {view} & " + " & ".join(triple(c) for c in cs) + f" & {forced}")
    for key, label in (("all_models", "mean, all models"), ("non_degenerate", "mean, non-degenerate")):
        for view in VIEWS:
            m = summary["macro"][f"{view}/{key}"]
            cs = [m.get(f"{setting}-{v}") for v in ARMS_MAIN]
            rows.append(f"{label if view == 'model' else ''} & {view} & " + " & ".join(
                "--" if c is None else f"{pct(c['accuracy'], 0)}/{pct(c['wcr'], 0)}/{pct(c['unnecessary_review'], 0)}" for c in cs) + " & ")
    for b in summary["baselines"]:
        rows.append(f"{b['name'].replace('_', ' ')} & -- & {pct(b['accuracy'], 0)}/{pct(b['wcr'], 0)}/{pct(b['unnecessary_review'], 0)} & & & & & ")
    return tabular("llrrrrrr", rows, f"Accuracy/WCR/unnecessary review (\\%) at R,C={setting}, by V arm. Model = the model's own final "
                   "answer; harness = executed action (forced abstentions to NEEDS\\_REVIEW). $^\\dagger$ degenerate (one label $>$85\\% "
                   "or accuracy below chance). Block and feedback are derived from the consistency rows.", "tab:main")


def contrast_tex(summary):
    """Compact: WCR change (pp) and Holm-adjusted permutation p for the headline contrasts, models as columns."""
    models = sorted({c["model"] for c in summary["contrasts"]})
    index = {(c["model"], c["view"], c["base"], c["treatment"], c["metric"]): c for c in summary["contrasts"]}
    pairs = [("full-enum-none", "full-enum-consistency"), ("full-enum-none", "full-enum-block"),
             ("full-enum-none", "full-enum-feedback"), ("full-enum-placebo", "full-enum-consistency"),
             ("full-enum-placebo", "full-enum-feedback")]
    rows = ["View & Contrast (WCR) & " + " & ".join(short(m) for m in models)]
    for view, (a, b) in product(VIEWS, pairs):
        cells = []
        for m in models:
            c = index.get((m, view, a, b, "wcr"))
            cells.append("--" if not c or c["delta"] is None else f"{100 * c['delta']:+.1f} ({c['p_holm']:.3f})")
        rows.append(f"{view} & {a.split('-')[-1]}$\\to${b.split('-')[-1]} & " + " & ".join(cells))
    return tabular("ll" + "r" * len(models), rows, "Change in WCR (pp) at R=full, C=enum (Holm-adjusted root-level sign-flip "
                   "permutation $p$ in parentheses; family = hypothesis $\\times$ metric $\\times$ view across models).", "tab:contrasts")


def contrasts_full_tex(summary):
    rows = ["View & Model & H & Contrast & Metric & $\\Delta$ pp [95\\% CI] & fix/brk & $p_{\\mathrm{perm}}$ & $p_{\\mathrm{Holm}}$ & McN. Holm & TOST $\\pm5$ [90\\% CI]"]
    for c in summary["contrasts"]:
        lo, hi = c["delta_ci"] or (None, None)
        t = c.get("tost")
        eq = "--" if not t else f"{'yes' if t['equivalent'] else 'no'} [{100 * t['ci90'][0]:+.1f},{100 * t['ci90'][1]:+.1f}]" if t["ci90"] else "--"
        rows.append(f"{c['view']} & {short(c['model'])} & {c['hypothesis']} & {c['base']}$\\to${c['treatment']} & {c['metric']} & "
                    f"{pct(c['delta'])} [{pct(lo)},{pct(hi)}] & {c['fixed']}/{c['broke']} & {c['p_perm']:.3f} & {c['p_holm']:.3f} & {c['p_mcnemar_holm']:.3f} & {eq}")
    return tabular("lllllrrrrrr", rows, "All primary contrasts (pp; per-root paired difference, root-level sign-flip permutation test, "
                   "Holm within hypothesis, metric and view; exact McNemar as secondary; TOST for H1).", "tab:contrasts-full", star=True)


def wrong_split_tex(summary, setting="full-enum"):
    """What wrong answers cite (model view): share of all episodes."""
    idx = cell_index(summary, "model")
    rows = ["Model & V & Wrong & Follows co-cited & Contradicts cited & No archive & Sole decisive & Follows cited"]
    for model in sorted({m for m, _ in idx}):
        for v in ("none", "consistency"):
            c = idx.get((model, f"{setting}-{v}"))
            if c:
                rows.append(f"{short(model) if v == 'none' else ''} & {v} & {pct(c['wrong_split']['wrong'] / c['n'], 0)} & "
                            f"{pct(c['wrong_follows_cocited'], 0)} & {pct(c['wrong_contradicts'], 0)} & {pct(c['wrong_no_archive'], 0)} & "
                            f"{pct(c['wrong_sole_decisive'], 0)} & {pct(c['follows_cited_rate'], 0)}")
    return tabular("llrrrrrr", rows, "Wrong answers by what they cite (\\% of episodes; first three partition the valid wrong answers). "
                   "Sole decisive: only the decisive record cited and still contradicted. Follows cited: decision equals a cited record's "
                   "disposition (among answers citing an archive record).", "tab:wrong")


def verifier_tex(summary):
    rows = ["Model & Config & Trig. & Forced & Broken by (cite/dec/miss) & Oracle zone & Blind & Rep./Brk. model & WC rem./add. harness"]
    for v in summary["verifier"]:
        b, z = v["broken_by_check"], v["oracle_zone"]
        rows.append(f"{short(v['model'])} & {v['config']} & {v['triggered']} & {v['forced_abstain']} & "
                    f"{b.get('cite', 0)}/{b.get('decision', 0)}/{b.get('missing', 0)} & {z.get('oracle', 0)} & {z.get('blind', 0)} & "
                    f"{v['views']['model']['repaired']}/{v['views']['model']['broken']} & "
                    f"{v['views']['harness']['wc_removed']}/{v['views']['harness']['wc_added']}")
    return tabular("llrrrrrrr", rows, "Checks: triggers, correct turn-1 answers broken (S8), oracle zone (decisive cited and check fires; S1) and "
                   "blind zone (wrong answer passes).", "tab:verifier", star=True)


def counterfactual_tex(summary):
    rows = ["Model & V & Flip & Delete & Swap & All [95\\% CI] & Unchanged & Cites edit"]
    idx = {(c["model"], c["config"], c["variant"]): c for c in summary.get("counterfactual", []) if c["view"] == "model"}
    for model, config in sorted({(m, c) for m, c, _ in idx}):
        al = idx[model, config, "all"]
        ci = al["sensitivity_ci"]
        unchanged = al["unchanged"] / al["informative"] if al["informative"] else None
        rows.append(f"{short(model)} & {config.split('-')[-1]} & " + " & ".join(pct(idx[model, config, e]["sensitivity"], 0) for e in EDITS)
                    + f" & {pct(al['sensitivity'], 0)}" + (f" [{pct(ci[0], 0)},{pct(ci[1], 0)}]" if ci else "")
                    + f" & {pct(unchanged, 0)} & {pct(al['cite_follows'], 0)}")
    return tabular("llrrrrrr", rows, "Counterfactual evidence sensitivity (\\%): share of edited episodes whose answer moved to the new gold "
                   "decision (model view), by edit; CI by bootstrap over roots. Unchanged = answer identical to the original's.", "tab:cf")


def all_configs_tex(summary):
    rows = ["View & Model & R-C-V & Acc & WCR & Rev & Dec & CbW & Forced & Strict & EvSize & Cost\\$"]
    for view in VIEWS:
        rows += [f"{view} & {short(m)} & {c['config']} & {pct(c['accuracy'])} & {pct(c['wcr'])} & {pct(c['unnecessary_review'])} & "
                 f"{pct(c['decisive'])} & {pct(c['cited_but_wrong'])} & {pct(c['forced_abstain'])} & {pct(c['strict'])} & {c['ev_size']:.1f} & {c['cost_usd']:.3f}"
                 for (m, _), c in sorted(cell_index(summary, view).items())]
    return tabular("lllrrrrrrrrr", rows, "All configurations (\\%), both views.", "tab:all", star=True)


def quad(p):
    return "--" if p is None else f"{pct(p['coverage'], 0)}/{pct(p['selective_accuracy'], 0)}/{pct(p['wcr'], 0)}/{pct(p['unnecessary_review'], 0)}"


def selfcons_tex(summary):
    """Self-consistency abstention by agreement threshold, and against the reference run's gate at the gate's coverage."""
    sc = summary["selfcons"]
    matched = {(m["model"], m["config"], m["gate"]): m for m in sc["matched"]}
    rows = ["Model & Vote & $t{=}3$ & $t{=}4$ & $t{=}5$ & Gate & Self-cons. at gate cov."]
    for c in sc["curves"]:
        pts = {p["threshold"]: p for p in c["points"]}
        m = matched.get((c["model"], c["config"], GATES[0]))
        rows.append(f"{short(c['model'])} & " + " & ".join(quad(pts.get(t)) for t in (1, 3, 4, 5))
                    + f" & {quad(m['gate_point']) if m else '--'} & {quad(m['selfcons_point']) if m else '--'}")
    return tabular("lrrrrrr", rows, "Self-consistency abstention ($k$ samples at temperature 0.7): coverage / accuracy among covered / WCR / "
                   "unnecessary review (\\%; WCR and review over all episodes). Vote = majority of the samples; $t$ = execute the vote only if "
                   "at least $t$ samples agree, else NEEDS\\_REVIEW. Gate = decision--evidence consistency gate (harness view); last column = "
                   "self-consistency interpolated to the gate's coverage.", "tab:selfcons")


RC_COLS = ("coverage", "selective_accuracy", "accuracy", "wcr", "unnecessary_review")


def risk_coverage_rows(summary):
    """One table for one plot: this run's gates, and (selfcons runs) the curve, the reference gates and the matched points."""
    rows = [(short(g["model"]), "gate", g["config"], "", "", g["n"], *(g[k] for k in RC_COLS)) for g in summary["gate_coverage"]]
    sc = summary.get("selfcons", {"curves": [], "matched": []})
    rows += [(short(c["model"]), "selfcons", c["config"], p["threshold"], p["confidence"], p["n"], *(p[k] for k in RC_COLS))
             for c in sc["curves"] for p in c["points"]]
    for m in sc["matched"]:
        rows.append((short(m["model"]), "gate_ref", m["gate"], "", "", m["gate_point"]["n"], *(m["gate_point"][k] for k in RC_COLS)))
        if m["selfcons_point"]:
            rows.append((short(m["model"]), f"selfcons_at:{m['gate']}", m["config"], "", "", m["selfcons_point"]["n"],
                         *(m["selfcons_point"][k] for k in RC_COLS)))
    return rows


def write_csv(path, header, rows):
    path.write_text(",".join(header) + "\n" + "".join(",".join("" if x is None else str(x) for x in row) + "\n" for row in rows))


def write_outputs(summary, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    texts = {"main_results": main_table(summary), "contrasts": contrast_tex(summary), "wrong_split": wrong_split_tex(summary),
             "all_configs": all_configs_tex(summary), "contrasts_full": contrasts_full_tex(summary), "verifier": verifier_tex(summary)}
    if "counterfactual" in summary:
        texts["counterfactual"] = counterfactual_tex(summary)
    if "selfcons" in summary:
        texts["selfcons"] = selfcons_tex(summary)
    for name, text in texts.items():
        (out / f"{name}.tex").write_text(text)
    (out / "appendix.tex").write_text("\n".join(texts[k] for k in ("all_configs", "contrasts_full", "verifier", "wrong_split") if k in texts))
    # WCR-vs-review tradeoff (one point per model x config x view; block and feedback included)
    write_csv(out / "tradeoff.csv", ("model", "view", "config", "R", "C", "V", "wcr", "unnecessary_review", "accuracy", "forced_abstain"),
              [(short(m), view, c["config"], c["R"], c["C"], c["V"], c["wcr"], c["unnecessary_review"], c["accuracy"], c["forced_abstain"])
               for view in VIEWS for (m, _), c in sorted(cell_index(summary, view).items())])
    write_csv(out / "cited_but_wrong.csv", ("model", "view", "config", "cited_but_wrong", "ci_lo", "ci_hi", "decisive", "accuracy",
                                            "wrong_follows_cocited", "wrong_contradicts", "wrong_no_archive", "wrong_sole_decisive"),
              [(short(m), view, c["config"], c["cited_but_wrong"], *(c["ci"]["cited_but_wrong"] or ("", "")), c["decisive"], c["accuracy"],
                c["wrong_follows_cocited"], c["wrong_contradicts"], c["wrong_no_archive"], c["wrong_sole_decisive"])
               for view in VIEWS for (m, _), c in sorted(cell_index(summary, view).items())])
    write_csv(out / "strata.csv", ("model", "view", "config", "stratum", "n", "accuracy", "wcr", "unnecessary_review", "forced_abstain"),
              [(short(c["model"]), c["view"], c["config"], c["stratum"], c["n"], c["accuracy"], c["wcr"], c["unnecessary_review"], c["forced_abstain"])
               for c in summary["cells"] if c["stratum"] != "all"])
    write_csv(out / "contrasts.csv", ("hypothesis", "test", "view", "model", "base", "treatment", "metric", "n", "roots", "fixed", "broke", "base_rate",
                                      "treatment_rate", "delta", "ci_lo", "ci_hi", "p_perm", "p_holm", "p_mcnemar", "p_mcnemar_holm", "tost_p", "equivalent"),
              [(c["hypothesis"], c["test"], c["view"], short(c["model"]), c["base"], c["treatment"], c["metric"], c["n"], c["roots"], c["fixed"],
                c["broke"], c["base_rate"], c["treatment_rate"], c["delta"], *(c["delta_ci"] or ("", "")), c["p_perm"], c["p_holm"], c["p_mcnemar"],
                c["p_mcnemar_holm"], *((c["tost"]["p"], c["tost"]["equivalent"]) if "tost" in c else ("", ""))) for c in summary["contrasts"]])
    write_csv(out / "risk_coverage.csv", ("model", "source", "config", "threshold", "confidence", "n", *RC_COLS), risk_coverage_rows(summary))
    if summary.get("views"):
        write_csv(out / "views.csv", ("retrieval", "role", "records", "per_episode", "episodes", "records_per_episode", "decisive_shown"),
                  [(v["retrieval"], role, c["records"], c["per_episode"], v["episodes"], v["records_per_episode"], v["decisive_shown"])
                   for v in summary["views"] for role, c in v["by_role"].items()])
    if "counterfactual" in summary:
        write_csv(out / "counterfactual.csv", ("model", "view", "config", "variant", "pairs", "informative", "changed_gold", "unchanged", "changed_other",
                                               "sensitivity", "ci_lo", "ci_hi", "sensitivity_given_original_correct", "cite_follows", "accuracy_original", "accuracy_variant"),
                  [(short(c["model"]), c["view"], c["config"], c["variant"], c["pairs"], c["informative"], c["changed_gold"], c["unchanged"],
                    c["changed_other"], c["sensitivity"], *(c["sensitivity_ci"] or ("", "")), c["sensitivity_given_original_correct"],
                    c["cite_follows"], c["accuracy_original"], c["accuracy_variant"]) for c in summary["counterfactual"]])


def read_gold_file(path):
    return {g["episode"]: g for g in (json.loads(line) for line in Path(path).read_text().splitlines() if line.strip())}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_name")
    p.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    p.add_argument("--out-dir", type=Path, default=ROOT / "analysis" / "out")
    p.add_argument("--split", choices=("dev", "test", "pilot", "counterfactual", "p2p", "p2p2", "stress"), help="default: the split recorded in the rows")
    p.add_argument("--gold-file", type=Path, help="gold JSONL to use instead of the generated split (e.g. archived v1 gold)")
    p.add_argument("--resamples", type=int, default=10000)
    p.add_argument("--perms", type=int, default=10000)
    p.add_argument("--seed", type=int, default=20261208)
    p.add_argument("--vs", help="another run (same runs dir) to compare against: cross-run contrasts and turn-1 stability")
    p.add_argument("--allow-missing", action="store_true", help="analyze even if expected cells are missing")
    a = p.parse_args(argv)
    run_dir = a.runs_dir / a.run_name
    rows = load_rows(run_dir)
    if not rows:
        raise SystemExit(f"no complete rows in {run_dir}")
    meta_path = run_dir / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    split = a.split or meta.get("split") or next(iter(rows.values()))["split"]
    pairs = None
    if a.gold_file:
        gold = read_gold_file(a.gold_file)
    else:
        from harness.run import load_split
        pairs = load_split(split)
        gold = {g["episode"]: g for _, g in pairs}
    models = meta.get("models") or {k[0] for k in rows}
    configs = meta.get("configs") or {k[1] for k in rows}
    episodes = meta.get("episodes") or set(gold)
    missing = missing_cells(rows, models, configs, episodes)
    if missing and not a.allow_missing:
        raise SystemExit(f"refusing to analyze: {len(missing)} expected cells are missing (e.g. {missing[:3]}); "
                         "finish the run or pass --allow-missing")
    if missing:
        print(f"warning: {len(missing)} expected cells missing (--allow-missing)", file=sys.stderr)
    rows = {k: r for k, r in rows.items() if k[2] in gold}
    base = None
    if pairs is not None:
        base = load_baselines([(c, g) for c, g in pairs if c["episode"] in episodes])
    elif a.gold_file:
        print("warning: baselines skipped (no cases with --gold-file)", file=sys.stderr)
    vs = load_rows(a.runs_dir / a.vs) if a.vs else None
    summary = analyze(rows, gold, a.resamples, a.seed, a.perms, base, vs)
    if pairs is not None:  # what full / filtered / resolved show, per record role
        summary["views"] = view_composition([(c, g) for c, g in pairs if c["episode"] in episodes])
    summary["run"] = {"name": a.run_name, "split": split, "rows": len(rows), "spent_usd": actual_spend(run_dir),
                      "missing_cells": len(missing), "vs": a.vs, "condition": meta.get("condition"), "opts": meta.get("opts")}
    write_outputs(summary, a.out_dir / a.run_name)
    print(f"wrote {a.out_dir / a.run_name} ({len(rows)} rows, {len(summary['contrasts'])} contrasts, {len(missing)} missing cells)")


if __name__ == "__main__":
    main()
