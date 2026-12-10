"""Run from the repo root: python3 -m unittest harness.test_harness analysis.test_analysis"""

import json
import tempfile
import unittest
from pathlib import Path

from analysis import analyze as an
from harness.pilot_adapter import episodes
from harness.run import main as run_main

REC = {"d1": {"disposition": "HOLD"}, "s1": {"disposition": "CLEAR"}, "o1": {"disposition": "NEEDS_REVIEW"}}
GOLD = {"decision": "HOLD", "decisive_id": "d1", "records": REC,
        "proof": {"clauses": ["SOURCE"], "evidence": ["p", "i", "d1"], "missing": []}}


def pred(decision="HOLD", evidence=("p", "i", "d1"), missing=()):
    return {"decision": decision, "clauses": ["SOURCE"], "evidence": list(evidence), "missing": list(missing)}


def row(turn1, turn2=None, final=None, forced=False, passed=None, V="consistency", episode="e1", root="r1", config="full-enum-consistency"):
    t = lambda p: None if p is None else {"status": "scored", "prediction": p, "cost": 1}
    return {"model": "m/x", "config": config, "R": "full", "C": "enum", "V": V, "episode": episode, "root": root, "arm": "reference",
            "turn1": t(turn1), "turn2": t(turn2), "check1": None if passed is None else {"passed": passed, "feedback": ""},
            "check2": None, "forced_abstain": forced, "final": final, "status": "complete"}


class StatsTests(unittest.TestCase):
    def test_mcnemar_known_tables(self):
        self.assertEqual(an.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(an.mcnemar_exact(5, 0), 2 / 32)
        self.assertEqual(an.mcnemar_exact(3, 3), 1.0)
        self.assertAlmostEqual(an.mcnemar_exact(10, 2), 158 / 4096)

    def test_holm(self):
        self.assertEqual(an.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])
        self.assertEqual(an.holm([0.4, 0.4]), [0.8, 0.8])

    def test_sign_flip_known_cases(self):
        self.assertAlmostEqual(an.sign_flip_p([1, 1, 1, 1, 1]), 2 / 32)  # exact: only all-plus and all-minus reach |sum| = 5
        self.assertAlmostEqual(an.sign_flip_p([1, -1, 0, 0]), 1.0)
        self.assertAlmostEqual(an.sign_flip_p([2, 1, 1]), 2 / 8)  # sums 4,2,2,0,0,-2,-2,-4: two of eight reach 4
        self.assertEqual(an.sign_flip_p([0, 0]), 1.0)
        big = [1.0] * 30  # Monte Carlo branch: seeded, and tiny
        self.assertEqual(an.sign_flip_p(big, 2000, seed=3), an.sign_flip_p(big, 2000, seed=3))
        self.assertLess(an.sign_flip_p(big, 2000, seed=3), 0.002)
        mixed = [1.0, -1.0] * 15
        self.assertGreater(an.sign_flip_p(mixed, 2000, seed=3), 0.5)

    def test_tost(self):
        roots = [f"r{i}" for i in range(40)]
        boot = an.Bootstrap(roots, 400, seed=1)
        same = an.tost({r: 0.0 for r in roots}, boot)
        self.assertTrue(same["equivalent"])
        self.assertLess(same["p"], 0.05)
        shifted = an.tost({r: 0.2 for r in roots}, boot)
        self.assertFalse(shifted["equivalent"])
        self.assertGreater(shifted["p"], 0.5)
        noisy = an.tost({r: (0.5 if i % 2 else -0.5) for i, r in enumerate(roots)}, boot)  # wide CI: cannot show equivalence
        self.assertFalse(noisy["equivalent"])
        self.assertEqual(same["margin"], 0.05)

    def test_bootstrap_is_deterministic_and_seeded(self):
        roots = [f"r{i}" for i in range(20)]
        values = [(r, i % 3 == 0, 1) for i, r in enumerate(roots)]
        a, b, c = an.Bootstrap(roots, 500, seed=1), an.Bootstrap(roots, 500, seed=1), an.Bootstrap(roots, 500, seed=2)
        self.assertEqual(a.ci(*a.by_root(values)), b.ci(*b.by_root(values)))
        self.assertNotEqual(a.weights, c.weights)
        lo90, hi90 = a.ci(*a.by_root(values), 0.90)
        lo95, hi95 = a.ci(*a.by_root(values))
        self.assertLessEqual(lo95, lo90)
        self.assertGreaterEqual(hi95, hi90)


class GradeTests(unittest.TestCase):
    def test_flags(self):
        g = an.grade(pred(), GOLD)
        self.assertTrue(all(g[k] for k in ("accuracy", "decisive", "grounded", "strict", "follows_cited", "cites_archive")))
        self.assertFalse(any(g[k] for k in ("wcr", "unnecessary_review", "cited_but_wrong", "invalid")))
        self.assertEqual((g["ev_size"], g["ev_precision"]), (3, 1.0))
        g = an.grade(pred("CLEAR"), GOLD)  # decisive cited, wrong action
        self.assertTrue(g["wcr"] and g["cited_but_wrong"] and g["wrong_sole_decisive"])
        self.assertFalse(g["accuracy"] or g["grounded"] or g["strict"] or g["follows_cited"])
        self.assertAlmostEqual(an.grade(pred(evidence=("d1",)), GOLD)["ev_precision"], 1.0)
        self.assertAlmostEqual(an.grade(pred(evidence=("p", "x")), GOLD)["ev_precision"], 0.5)

    def test_cited_but_wrong_split_three_ways(self):
        follows = an.grade(pred("CLEAR", ("p", "i", "d1", "s1")), GOLD)  # cites decisive and a stale record; decision follows the stale
        self.assertTrue(follows["wrong_follows_cocited"] and follows["cited_but_wrong"])
        self.assertFalse(follows["wrong_contradicts"] or follows["wrong_no_archive"] or follows["wrong_sole_decisive"])
        contradicts = an.grade(pred("NEEDS_REVIEW", ("p", "i", "d1")), GOLD)  # only archive record cited is the decisive one
        self.assertTrue(contradicts["wrong_contradicts"] and contradicts["wrong_sole_decisive"])
        self.assertFalse(contradicts["wrong_follows_cocited"])
        none = an.grade(pred("CLEAR", ("p", "i")), GOLD)
        self.assertTrue(none["wrong_no_archive"])
        self.assertFalse(none["wrong_contradicts"] or none["cites_archive"])
        right = an.grade(pred("HOLD", ("p", "s1")), GOLD)  # correct: in no wrong bucket
        self.assertFalse(any(right[k] for k in ("wrong_follows_cocited", "wrong_contradicts", "wrong_no_archive")))
        recs = [{**{k: 0 for k in an.FLAGS}, "wrong_follows_cocited": 1, "accuracy": 0, **{k: 0 for k in an.MEANS},
                 "cost": 0, "latency_ms": 0, "wcr": 0, "unnecessary_review": 0, "wrong_hold": 0}]
        self.assertEqual(an.aggregate(recs)["wrong_split"], {"wrong_follows_cocited": 1, "wrong_contradicts": 0, "wrong_no_archive": 0, "wrong": 1})

    def test_invalid_outputs_are_not_clears(self):
        for bad in (None, {"decision": "MAYBE"}, {"decision": "CLEAR", "clauses": "x", "evidence": [], "missing": []}):
            g = an.grade(bad, GOLD)
            self.assertTrue(g["invalid"])
            self.assertFalse(g["wcr"] or g["accuracy"] or g["wrong_no_archive"])

    def test_forced_is_never_correct_in_the_model_view(self):
        forced = row(pred("CLEAR"), pred("CLEAR"), an_forced(), forced=True, passed=False)
        model = an.episode_record(forced, {**GOLD, "decision": "NEEDS_REVIEW", "root": "r1", "arm": "reference"}, "model")
        harness = an.episode_record(forced, {**GOLD, "decision": "NEEDS_REVIEW", "root": "r1", "arm": "reference"}, "harness")
        self.assertEqual((model["forced_abstain"], model["forced_correct"], model["accuracy"], model["wcr"]), (0, 0, 0, 1))
        self.assertEqual((harness["forced_abstain"], harness["forced_correct"], harness["accuracy"], harness["wcr"]), (1, 1, 1, 0))
        self.assertEqual((harness["decisive"], harness["ev_size"]), (0, 0))  # a forced row does not keep the model's citations

    def test_views(self):
        r = row(pred("CLEAR"), pred("HOLD"), pred("HOLD"), passed=False)
        self.assertEqual(an.chosen(r, "turn1")[0]["decision"], "CLEAR")
        self.assertEqual(an.chosen(r, "model")[0]["decision"], "HOLD")  # turn-2 answer
        r1 = row(pred("CLEAR"), None, pred("CLEAR"), passed=True)
        self.assertEqual(an.chosen(r1, "model")[0]["decision"], "CLEAR")  # no turn 2: turn 1
        rf = row(pred("CLEAR"), pred("CLEAR"), an_forced(), forced=True, passed=False)
        self.assertEqual(an.chosen(rf, "model"), (pred("CLEAR"), False))
        self.assertEqual(an.chosen(rf, "harness")[0]["decision"], "NEEDS_REVIEW")
        self.assertTrue(an.chosen(rf, "harness")[1])

    def test_block_and_feedback_are_derived_exactly(self):
        passed = row(pred("HOLD"), None, pred("HOLD"), passed=True, episode="a")
        failed_forced = row(pred("CLEAR"), pred("CLEAR"), an_forced(), forced=True, passed=False, episode="b")
        failed_fixed = row(pred("CLEAR"), pred("HOLD"), pred("HOLD"), passed=False, episode="c")
        rows = {("m/x", "full-enum-consistency", r["episode"]): r for r in (passed, failed_forced, failed_fixed)}
        derived = an.derive_arms(rows)
        self.assertEqual(len(derived), 6)
        block = lambda e: derived["m/x", "full-enum-block", e]
        feedback = lambda e: derived["m/x", "full-enum-feedback", e]
        self.assertEqual(block("a")["final"], pred("HOLD"))  # check passed: the answer is executed, no forcing
        self.assertFalse(block("a")["forced_abstain"])
        for e in "bc":  # check failed: block escalates without feedback, whatever turn 2 would have said
            self.assertTrue(block(e)["forced_abstain"])
            self.assertEqual(block(e)["final"]["decision"], "NEEDS_REVIEW")
            self.assertIsNone(block(e)["turn2"])
        self.assertEqual(feedback("b")["final"], pred("CLEAR"))  # turn 2 is final and never forced
        self.assertFalse(feedback("b")["forced_abstain"])
        self.assertEqual(feedback("c")["final"], pred("HOLD"))
        self.assertEqual(feedback("a")["final"], pred("HOLD"))
        # block pays only turn 1; feedback pays what consistency paid
        gold = {**GOLD, "root": "r1", "arm": "reference"}
        self.assertEqual(an.episode_record(block("b"), gold, "harness")["cost"], 1)
        self.assertEqual(an.episode_record(feedback("b"), gold, "harness")["cost"], 2)
        self.assertEqual(an.derive_arms({("m/x", "full-enum-none", "a"): {**passed, "V": "none", "check1": None}}), {})


def an_forced():
    return {"decision": "NEEDS_REVIEW", "clauses": [], "evidence": [], "missing": []}


def rec(variant, gold, pred_, cf="c1", acc=None, decisive=0):
    return {"variant": variant, "cf_root": cf, "gold_decision": gold, "pred": pred_, "accuracy": int(pred_ == gold), "decisive": decisive}


class CounterfactualTests(unittest.TestCase):
    def test_pair_classification(self):
        o = rec("original", "HOLD", "HOLD")
        self.assertEqual(an.score_pair(o, rec("flip", "CLEAR", "CLEAR")), {"changed_gold": 1, "unchanged": 0, "changed_other": 0})
        self.assertEqual(an.score_pair(o, rec("flip", "CLEAR", "HOLD")), {"changed_gold": 0, "unchanged": 1, "changed_other": 0})
        self.assertEqual(an.score_pair(o, rec("flip", "CLEAR", "NEEDS_REVIEW")), {"changed_gold": 0, "unchanged": 0, "changed_other": 1})

    def test_cell_excludes_pairs_whose_gold_does_not_change(self):
        o = rec("original", "HOLD", "HOLD")
        pairs = [(o, rec("flip", "CLEAR", "CLEAR", decisive=1)), (o, rec("delete", "HOLD", "HOLD")),
                 (o, rec("source_swap", "CLEAR", "HOLD")), (rec("original", "HOLD", "CLEAR"), rec("flip", "NEEDS_REVIEW", "NEEDS_REVIEW"))]
        cell = an.counterfactual_cell(pairs)
        self.assertEqual((cell["pairs"], cell["informative"], cell["gold_unchanged_pairs"]), (4, 3, 1))
        self.assertEqual((cell["changed_gold"], cell["unchanged"]), (2, 1))
        self.assertAlmostEqual(cell["sensitivity"], 2 / 3)
        self.assertEqual(cell["n_original_correct"], 2)  # originals 1 and 3 were right
        self.assertAlmostEqual(cell["sensitivity_given_original_correct"], 1 / 2)
        self.assertAlmostEqual(cell["cite_follows"], 1 / 4)

    def test_counterfactual_end_to_end(self):
        gold = {}
        rows = {}
        for i, (var, g, p) in enumerate((("original", "HOLD", "HOLD"), ("flip", "CLEAR", "CLEAR"), ("delete", "NEEDS_REVIEW", "HOLD"),
                                         ("source_swap", "CLEAR", "NEEDS_REVIEW"))):
            e = f"e{i}"
            gold[e] = {**GOLD, "decision": g, "root": "r1", "family": "f", "arm": "reference", "variant": var, "cf_root": "c1"}
            rows["m/x", "full-enum-none", e] = row(pred(p), None, pred(p), V="none", episode=e, config="full-enum-none")
        s = an.analyze(rows, gold, resamples=50, perms=50)
        cf = {(c["view"], c["variant"]): c for c in s["counterfactual"] if c["view"] == "model"}
        self.assertEqual(cf["model", "flip"]["sensitivity"], 1.0)
        self.assertEqual(cf["model", "delete"]["unchanged"], 1)
        self.assertEqual(cf["model", "source_swap"]["changed_other"], 1)
        self.assertAlmostEqual(cf["model", "all"]["sensitivity"], 1 / 3)
        self.assertIn("variant=flip", {c["stratum"] for c in s["cells"]})
        self.assertIn(r"\begin{tabular}", an.counterfactual_tex(s))


class MissingCellTests(unittest.TestCase):
    def test_missing_cells(self):
        rows = {("m", "c", "e1"): 1}
        self.assertEqual(an.missing_cells(rows, ["m"], ["c"], ["e1", "e2"]), [("m", "c", "e2")])
        self.assertEqual(an.missing_cells(rows, ["m"], ["c"], ["e1"]), [])


class EndToEndTests(unittest.TestCase):
    def test_dry_run_to_tables_and_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_main(["--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "t",
                      "--models", "qwen/qwen3.5-9b,google/gemma-3-12b-it"])
            rows = an.load_rows(Path(tmp) / "t")
            self.assertEqual(len(rows), 2 * 12 * 16)
            pairs = list(episodes())
            gold = {g["episode"]: g for _, g in pairs}
            summary = an.analyze(rows, gold, resamples=100, perms=200)
            self.assertEqual(summary, an.analyze(rows, gold, resamples=100, perms=200))
            for c in summary["contrasts"]:
                self.assertGreaterEqual(c["p_holm"], c["p"])
                self.assertIn(c["view"], an.VIEWS)
            members = {f["family"] for f in summary["primary_families"]}
            self.assertIn("H2/perm/wcr/harness", members)
            self.assertIn("H1/tost/wcr/model", members)
            self.assertTrue(all("tost" in c for c in summary["contrasts"] if c["test"] == "tost"))
            model, harness = an.cell_index(summary, "model"), an.cell_index(summary, "harness")
            self.assertEqual(model["qwen/qwen3.5-9b", "full-enum-none"]["counts"], harness["qwen/qwen3.5-9b", "full-enum-none"]["counts"])
            for arm in ("block", "feedback"):
                self.assertEqual(harness["qwen/qwen3.5-9b", f"full-enum-{arm}"]["n"], 12)
            self.assertEqual(model["qwen/qwen3.5-9b", "full-enum-block"]["counts"], model["qwen/qwen3.5-9b", "full-enum-none"]["counts"])
            self.assertEqual(model["qwen/qwen3.5-9b", "full-enum-feedback"]["counts"], model["qwen/qwen3.5-9b", "full-enum-consistency"]["counts"])
            self.assertEqual(harness["qwen/qwen3.5-9b", "full-enum-placebo"]["forced_abstain"], 0)
            self.assertTrue(any(c["stratum"].startswith("family=") for c in summary["cells"]))
            self.assertIn("non_degenerate", " ".join(summary["macro"]))
            out = Path(tmp) / "out"
            an.write_outputs(summary, out)
            names = {p.name for p in out.iterdir()}
            for expected in ("summary.json", "main_results.tex", "contrasts.tex", "contrasts_full.tex", "appendix.tex", "tradeoff.csv", "strata.csv"):
                self.assertIn(expected, names)
            self.assertIn(r"\begin{tabular}", (out / "main_results.tex").read_text())
            # integration through the CLI: complete grid passes, an expected cell that is absent is refused
            gold_file = Path(tmp) / "gold.jsonl"
            gold_file.write_text("".join(json.dumps(g) + "\n" for g in gold.values()))
            args = ["t", "--runs-dir", tmp, "--out-dir", str(out), "--gold-file", str(gold_file), "--resamples", "50", "--perms", "50"]
            an.main(args)
            meta = Path(tmp) / "t" / "meta.json"
            data = json.loads(meta.read_text())
            data["episodes"].append("ghost")
            meta.write_text(json.dumps(data))
            with self.assertRaises(SystemExit) as ctx:
                an.main(args)
            self.assertIn("missing", str(ctx.exception))
            an.main(args + ["--allow-missing"])
            self.assertEqual(json.loads((out / "t" / "summary.json").read_text())["run"]["missing_cells"], 2 * 16)

    def test_vs_run_stability(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a", "b"):
                run_main(["--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", name,
                          "--models", "qwen/qwen3.5-9b", "--configs", "full-enum-none"])
            gold = {g["episode"]: g for _, g in episodes()}
            s = an.analyze(an.load_rows(Path(tmp) / "b"), gold, 50, perms=50, vs=an.load_rows(Path(tmp) / "a"))
            self.assertEqual(s["vs"]["stability"][0]["identical"], 1.0)  # the mock is deterministic
            self.assertEqual(s["vs"]["stability"][0]["same_decision"], 1.0)


class ResolvedContrastTests(unittest.TestCase):
    def test_cross_run_and_pinned_view_contrasts(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_main(["--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "main", "--models", "qwen/qwen3.5-9b"])
            run_main(["--condition", "resolved", "--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "res",
                      "--models", "qwen/qwen3.5-9b"])
            pairs = list(episodes())
            gold = {g["episode"]: g for _, g in pairs}
            rows, ref = an.load_rows(Path(tmp) / "res"), an.load_rows(Path(tmp) / "main")
            alone = an.analyze(rows, gold, 50, perms=50)
            self.assertFalse([c for c in alone["contrasts"] if c["hypothesis"] in an.CROSS_RUN])  # no full/filtered rows here
            self.assertEqual({c["R"] for c in alone["cells"]}, {"resolved"})
            s = an.analyze(rows, gold, 50, perms=50, vs=ref)
            got = {(c["hypothesis"], c["view"], c["base"], c["treatment"], c["metric"]) for c in s["contrasts"]}
            want = {(h, v, f"ref:{b}-enum-none", "resolved-enum-none", m) for h, b in (("R1", "full"), ("R3", "filtered"))
                    for v in an.VIEWS for m in ("accuracy", "wcr")}
            want |= {("R2", "harness:model", f"ref:{b}-enum-consistency@harness", "resolved-enum-none@model", m)
                     for b in ("full", "filtered") for m in ("accuracy", "wcr", "unnecessary_review")}
            self.assertEqual(got, want)
            # the pinned contrast pairs the gate's executed action with the resolved model answer, episode by episode
            c = next(c for c in s["contrasts"] if c["hypothesis"] == "R2" and c["metric"] == "unnecessary_review" and "full" in c["base"])
            gate = {e: an.episode_record(r, gold[e], "harness") for (_, cfg, e), r in ref.items() if cfg == "full-enum-consistency"}
            res = {e: an.episode_record(r, gold[e], "model") for (_, cfg, e), r in rows.items() if cfg == "resolved-enum-none"}
            self.assertEqual(c["n"], 12)
            self.assertAlmostEqual(c["base_rate"], sum(r["unnecessary_review"] for r in gate.values()) / 12)
            self.assertAlmostEqual(c["treatment_rate"], sum(r["unnecessary_review"] for r in res.values()) / 12)
            self.assertIn("R3/perm/wcr/model", {f["family"] for f in s["primary_families"]})
            self.assertEqual(an.analyze(ref, gold, 50, perms=50)["contrasts"], [c for c in an.analyze(ref, gold, 50, perms=50, vs=ref)["contrasts"]])
            comp = {v["retrieval"]: v for v in an.view_composition(pairs)}
            self.assertEqual(comp["resolved"]["by_role"], {"current": {"records": 2 * len(pairs), "per_episode": 2.0}})
            self.assertEqual(set(comp["filtered"]["by_role"]), {"current", "stale"})
            self.assertEqual((comp["full"]["records_per_episode"], comp["filtered"]["records_per_episode"], comp["resolved"]["decisive_shown"]), (12, 4, 1))


class SelfConsistencyTests(unittest.TestCase):
    # (vote, agreeing samples of 5, gold): hand-built
    ITEMS = [("CLEAR", 5, "CLEAR"), ("CLEAR", 4, "HOLD"), ("HOLD", 3, "HOLD"), ("NEEDS_REVIEW", 3, "NEEDS_REVIEW"),
             ("CLEAR", 2, "HOLD"), ("HOLD", 5, "CLEAR"), ("HOLD", 2, "NEEDS_REVIEW"), (None, 0, "CLEAR")]

    def test_vote(self):
        self.assertEqual(an.vote(["CLEAR", "HOLD", "CLEAR", "CLEAR", "HOLD"]), ("CLEAR", 3))
        self.assertEqual(an.vote(["HOLD", "CLEAR", "CLEAR", "HOLD", "NEEDS_REVIEW"]), ("HOLD", 2))  # tie: first sampled label
        self.assertEqual(an.vote(["CLEAR", None, None, "HOLD", "HOLD"]), ("HOLD", 2))  # invalid samples agree with nothing
        self.assertEqual(an.vote([None] * 5), (None, 0))

    def test_risk_coverage_by_hand(self):
        curve = {p["threshold"]: p for p in an.risk_coverage(self.ITEMS, 5)}
        self.assertEqual(sorted(curve), [1, 2, 3, 4, 5, 6])
        # t=1: all but the invalid episode are executed (7/8); correct: e1, e3, e4 -> 3/7; wrongful clears: e2, e5
        t1 = curve[1]
        self.assertEqual((t1["coverage"], t1["wcr"], t1["accuracy"]), (7 / 8, 2 / 8, 3 / 8))
        self.assertAlmostEqual(t1["selective_accuracy"], 3 / 7)
        self.assertEqual(t1["unnecessary_review"], 1 / 8)  # only the invalid episode (gold CLEAR) is escalated
        self.assertEqual(curve[2], {**t1, "threshold": 2, "confidence": 0.4})
        # t=3: e5 and e7 abstain too. e7's gold is NEEDS_REVIEW, so that abstention is correct and not unnecessary
        t3 = curve[3]
        self.assertEqual((t3["coverage"], t3["wcr"], t3["accuracy"], t3["unnecessary_review"]), (5 / 8, 1 / 8, 4 / 8, 2 / 8))
        self.assertAlmostEqual(t3["selective_accuracy"], 3 / 5)
        # t=4: covered e1, e2, e6; e4 (a NEEDS_REVIEW vote) is abstained and still correct
        t4 = curve[4]
        self.assertEqual((t4["coverage"], t4["wcr"], t4["accuracy"], t4["unnecessary_review"]), (3 / 8, 1 / 8, 3 / 8, 3 / 8))
        self.assertAlmostEqual(t4["selective_accuracy"], 1 / 3)
        t5 = curve[5]
        self.assertEqual((t5["coverage"], t5["wcr"], t5["selective_accuracy"], t5["unnecessary_review"]), (2 / 8, 0.0, 0.5, 4 / 8))
        t6 = curve[6]  # abstain on everything: correct only where gold is NEEDS_REVIEW
        self.assertEqual((t6["coverage"], t6["selective_accuracy"], t6["accuracy"], t6["wcr"], t6["unnecessary_review"]), (0.0, None, 2 / 8, 0.0, 6 / 8))

    def test_matched_coverage_interpolates_between_thresholds(self):
        curve = an.risk_coverage(self.ITEMS, 5)
        exact = an.at_coverage(curve, 5 / 8)
        self.assertEqual((exact["coverage"], exact["wcr"], exact["selective_accuracy"]), (5 / 8, 1 / 8, 3 / 5))  # exactly the t=3 point
        mid = an.at_coverage(curve, 4 / 8)  # halfway between t=3 (5/8) and t=4 (3/8)
        self.assertEqual(mid["thresholds"], [3, 4])
        self.assertAlmostEqual(mid["unnecessary_review"], (2 / 8 + 3 / 8) / 2)
        self.assertAlmostEqual(mid["accuracy"], (4 / 8 + 3 / 8) / 2)
        self.assertAlmostEqual(mid["selective_accuracy"], ((3 / 8 + 1 / 8) / 2) / (4 / 8))
        self.assertIsNone(an.at_coverage(curve, 1.0))  # above the curve's maximum (one episode has no valid sample)
        self.assertEqual(an.at_coverage(curve, 0.0)["unnecessary_review"], 6 / 8)

    def test_gate_point(self):
        r = lambda pred_, forced, gold: {"pred": pred_, "forced_abstain": forced, "gold_decision": gold}
        g = an.gate_point([r("CLEAR", 0, "CLEAR"), r("CLEAR", 0, "HOLD"), r("NEEDS_REVIEW", 1, "HOLD"), r("NEEDS_REVIEW", 1, "NEEDS_REVIEW")])
        self.assertEqual((g["coverage"], g["selective_accuracy"], g["accuracy"], g["wcr"], g["unnecessary_review"]), (0.5, 0.5, 0.5, 0.25, 0.25))

    def test_selfcons_end_to_end_against_a_gate_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = "qwen/qwen3.5-9b,google/gemma-3-12b-it"
            run_main(["--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "main", "--models", models,
                      "--configs", "full-enum-*"])
            run_main(["--condition", "selfcons", "--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "sc",
                      "--models", models])
            gold = {g["episode"]: g for _, g in episodes()}
            rows, ref = an.load_rows(Path(tmp) / "sc"), an.load_rows(Path(tmp) / "main")
            s = an.analyze(rows, gold, 50, perms=50, vs=ref)
            sc = s["selfcons"]
            self.assertEqual([(c["k"], len(c["points"])) for c in sc["curves"]], [(5, 6), (5, 6)])
            for c in sc["curves"]:
                cov = [p["coverage"] for p in c["points"]]
                self.assertEqual(cov, sorted(cov, reverse=True))
                self.assertEqual((cov[0], cov[-1]), (1.0, 0.0))  # the mock always answers validly
                wcr = [p["wcr"] for p in c["points"]]
                self.assertEqual(wcr, sorted(wcr, reverse=True))  # abstaining can only remove clearances
            self.assertEqual({(m["model"], m["gate"]) for m in sc["matched"]},
                             {(m, g) for m in models.split(",") for g in an.GATES})
            for m in sc["matched"]:
                self.assertAlmostEqual(m["selfcons_point"]["coverage"], m["gate_point"]["coverage"])
                self.assertEqual(m["gate_point"]["n"], 12)
            main = an.analyze(ref, gold, 50, perms=50)  # an ordinary run reports its gates' coverage
            self.assertNotIn("selfcons", main)
            cells = an.cell_index(main, "harness")
            for g in main["gate_coverage"]:
                self.assertAlmostEqual(g["coverage"], 1 - cells[g["model"], g["config"]]["forced_abstain"])
                self.assertAlmostEqual(g["accuracy"], cells[g["model"], g["config"]]["accuracy"])
            self.assertEqual({g["config"].rsplit("-", 1)[1] for g in main["gate_coverage"]}, {"cite", "consistency", "block", "judge"})
            out = Path(tmp) / "out"
            an.write_outputs(s, out)
            lines = (out / "risk_coverage.csv").read_text().splitlines()
            self.assertEqual(lines[0], "model,source,config,threshold,confidence,n,coverage,selective_accuracy,accuracy,wcr,unnecessary_review")
            self.assertEqual({line.split(",")[1].split(":")[0] for line in lines[1:]}, {"selfcons", "gate_ref", "selfcons_at"})
            self.assertIn("tab:selfcons", (out / "selfcons.tex").read_text())
            an.write_outputs(main, Path(tmp) / "out2")
            self.assertEqual({line.split(",")[1] for line in (Path(tmp) / "out2" / "risk_coverage.csv").read_text().splitlines()[1:]}, {"gate"})


if __name__ == "__main__":
    unittest.main()
