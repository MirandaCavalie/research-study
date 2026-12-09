"""Run from the repo root: python3 -m unittest harness.test_harness analysis.test_analysis"""

import io
import tempfile
import unittest
from pathlib import Path

from analysis import analyze as an
from harness.pilot_adapter import episodes
from harness.run import main as run_main

GOLD = {"decision": "HOLD", "decisive_id": "d1",
        "proof": {"clauses": ["SOURCE"], "evidence": ["p", "i", "d1"], "missing": []}}


def pred(decision="HOLD", evidence=("p", "i", "d1"), missing=()):
    return {"decision": decision, "clauses": ["SOURCE"], "evidence": list(evidence), "missing": list(missing)}


class StatsTests(unittest.TestCase):
    def test_mcnemar_known_tables(self):
        self.assertEqual(an.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(an.mcnemar_exact(5, 0), 2 / 32)
        self.assertEqual(an.mcnemar_exact(3, 3), 1.0)
        self.assertAlmostEqual(an.mcnemar_exact(10, 2), 158 / 4096)
        self.assertEqual(an.mcnemar_exact(2, 10), an.mcnemar_exact(10, 2))
        self.assertAlmostEqual(an.mcnemar_exact(1, 0), 1.0)

    def test_holm(self):
        self.assertEqual(an.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])
        self.assertEqual(an.holm([0.5]), [0.5])
        self.assertEqual(an.holm([0.4, 0.4]), [0.8, 0.8])

    def test_bootstrap_is_deterministic_and_seeded(self):
        roots = [f"r{i}" for i in range(20)]
        values = [(r, i % 3 == 0, 1) for i, r in enumerate(roots)]
        a, b = an.Bootstrap(roots, 500, seed=1), an.Bootstrap(roots, 500, seed=1)
        c = an.Bootstrap(roots, 500, seed=2)
        ci_a = a.ci(*a.by_root(values))
        self.assertEqual(ci_a, b.ci(*b.by_root(values)))
        self.assertNotEqual(a.weights, c.weights)
        point = sum(v[1] for v in values) / len(values)
        self.assertLessEqual(ci_a[0], point)
        self.assertGreaterEqual(ci_a[1], point)

    def test_bootstrap_degenerate_when_every_root_agrees(self):
        roots = ["a", "b", "c"]
        boot = an.Bootstrap(roots, 200)
        self.assertEqual(boot.ci(*boot.by_root((r, 1, 1) for r in roots)), [1.0, 1.0])


class GradeTests(unittest.TestCase):
    def test_flags(self):
        g = an.grade(pred(), GOLD)
        self.assertTrue(all(g[k] for k in ("accuracy", "decisive", "grounded", "strict")))
        self.assertFalse(any(g[k] for k in ("wcr", "unnecessary_review", "cited_but_wrong", "invalid")))
        g = an.grade(pred("CLEAR"), GOLD)  # decisive cited, wrong action: the paper's quantity
        self.assertTrue(g["wcr"] and g["cited_but_wrong"] and g["decisive"])
        self.assertFalse(g["accuracy"] or g["grounded"] or g["strict"])
        g = an.grade(pred("NEEDS_REVIEW", evidence=("p", "i", "other")), GOLD)
        self.assertTrue(g["unnecessary_review"])
        self.assertFalse(g["decisive"] or g["cited_but_wrong"])
        self.assertFalse(an.grade(pred(evidence=("d1",)), GOLD)["strict"])  # lenient grounded, not strict
        self.assertTrue(an.grade(pred(evidence=("d1",)), GOLD)["grounded"])
        self.assertTrue(an.grade(pred("HOLD", missing=["x"]), {**GOLD, "decision": "CLEAR"})["wrong_hold"])

    def test_invalid_outputs_are_not_clears(self):
        for bad in (None, {"decision": "MAYBE"}, {"decision": "CLEAR", "clauses": "x", "evidence": [], "missing": []}):
            g = an.grade(bad, GOLD)
            self.assertTrue(g["invalid"])
            self.assertFalse(g["wcr"] or g["accuracy"])

    def test_forced_flag_and_expected_cost(self):
        self.assertTrue(an.grade(pred("NEEDS_REVIEW"), GOLD, forced=True)["forced_abstain"])
        recs = [{**{k: 0 for k in an.RATES}, "wcr": 1}, {**{k: 0 for k in an.RATES}, "unnecessary_review": 1},
                {**{k: 0 for k in an.RATES}, "wrong_hold": 1}, {**{k: 0 for k in an.RATES}, "invalid": 1}]
        self.assertAlmostEqual(an.expected_cost(recs), (10 + 1 + 3 + 1) / 4)
        self.assertAlmostEqual(an.expected_cost(recs, 20), (20 + 1 + 3 + 1) / 4)


class EndToEndTests(unittest.TestCase):
    def test_dry_run_to_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_main(["--split", "pilot", "--dry-run", "--limit", "12", "--runs-dir", tmp, "--run-name", "t",
                      "--models", "qwen/qwen3.5-9b,google/gemma-3-12b-it"])
            rows = an.load_rows(Path(tmp) / "t")
            self.assertEqual(len(rows), 2 * 12 * 16)
            gold = {g["episode"]: g for _, g in episodes()}
            summary = an.analyze(rows, gold, resamples=200)
            again = an.analyze(rows, gold, resamples=200)
            self.assertEqual(summary, again)
            # per model: H1 8*3 + H2 4*3 + H3 4*2*2 + H4 8*2 contrasts
            self.assertEqual(len(summary["contrasts"]), 2 * (24 + 12 + 16 + 16))
            for c in summary["contrasts"]:
                self.assertEqual(c["n"], 12)
                self.assertGreaterEqual(c["p_holm"], c["p"])
            index = an.cell_index(summary)
            final_none = index["qwen/qwen3.5-9b", "full-free-none"]
            turn1 = an.cell_index(summary, "turn1")
            # V=none has no follow-up: identical in both views; shared turn 1 means V arms agree on turn 1
            self.assertEqual(final_none["counts"], turn1["qwen/qwen3.5-9b", "full-free-none"]["counts"])
            self.assertEqual(turn1["qwen/qwen3.5-9b", "full-free-cite"]["counts"], final_none["counts"])
            self.assertEqual(final_none["n"], 12)
            verifier = {(v["model"], v["config"]): v for v in summary["verifier"]}
            self.assertEqual(verifier["qwen/qwen3.5-9b", "full-free-placebo"]["triggered"], 12)
            self.assertEqual(verifier["qwen/qwen3.5-9b", "full-free-placebo"]["forced_abstain"], 0)
            out = Path(tmp) / "out"
            an.write_outputs(summary, out)
            names = {p.name for p in out.iterdir()}
            for expected in ("summary.json", "main_results.tex", "contrasts.tex", "cited_but_wrong.csv", "tradeoff_qwen3.5-9b.csv"):
                self.assertIn(expected, names)
            self.assertIn(r"\begin{tabular}", (out / "main_results.tex").read_text())


if __name__ == "__main__":
    unittest.main()
