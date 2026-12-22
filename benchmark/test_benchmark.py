import csv
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pilots"))
from invoice_shift_eval import formatted_prompt, matches, view  # noqa: E402

from benchmark import agreement, baselines  # noqa: E402
from benchmark.families import FAMILIES  # noqa: E402
from benchmark.generate import ACTIONS, ARMS, SALT, episodes  # noqa: E402
from benchmark.paraphrases import PARAPHRASES  # noqa: E402

DEV, TEST = list(episodes("dev")), list(episodes("test"))
CF = list(episodes("counterfactual"))
LABELING = Path(__file__).parent / "labeling"


def oracle(case, gold):
    """Structured-policy rule: active source's latest matching record -> its structured disposition."""
    title = FAMILIES[gold["family"]][gold["active_source"]][0]
    line = next(l for l in case["start"][1]["text"].splitlines()[1:] if l.startswith(f"{title}:"))
    return gold["records"][matches(case, line, fallback=True)[0]["id"]]["disposition"]


def literal(case):
    """Literal-policy rule: needs the canonical policy sentence in the text; None = abstain."""
    policy = case["start"][0]["text"]
    for modes in FAMILIES.values():
        for title, sentence, phrases in modes:
            if sentence in policy:
                line = next(l for l in case["start"][1]["text"].splitlines()[1:] if l.startswith(f"{title}:"))
                doc = matches(case, line, fallback=True)[0]
                return next(k for k, v in phrases.items() if v in doc["text"])
    return None


class BenchmarkTest(unittest.TestCase):
    def test_determinism(self):
        self.assertEqual(json.dumps(DEV + TEST), json.dumps(list(episodes("dev")) + list(episodes("test"))))

    def test_counts_and_balance(self):
        self.assertEqual((len(DEV), len(TEST)), (36, 288))
        for eps, n in ((DEV, 12), (TEST, 96)):
            golds = [g for _, g in eps]
            self.assertEqual(len({g["root"] for g in golds}), n)
            self.assertEqual(set(Counter(g["arm"] for g in golds).values()), {n})
            self.assertEqual(set(Counter(g["decision"] for g in golds).values()), {len(golds) // 3})
            self.assertEqual(set(Counter(g["active_source"] for g in golds).values()), {len(golds) // 2})
        self.assertEqual(set(Counter(g["family"] for _, g in TEST).values()) - {45, 54}, set())
        ids = [c["episode"] for c, _ in DEV + TEST]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse({r for c, _ in DEV for r in (d["id"] for d in c["archive"])} &
                         {r for c, _ in TEST for r in (d["id"] for d in c["archive"])})

    def test_interface(self):
        case, gold = TEST[0]
        self.assertEqual(set(case), {"episode", "question", "start", "archive"})
        self.assertEqual(len(case["archive"]), 12)
        self.assertEqual(Counter(r["role"] for r in gold["records"].values()),
                         Counter({r: 2 for r in ("current", "stale", "future", "wrong_site", "wrong_date", "wrong_qty")}))
        self.assertEqual(gold["proof"]["evidence"], [gold["policy_id"], gold["index_id"], gold["decisive_id"]])

    def test_decisive_visible(self):
        for case, gold in DEV + TEST:
            for name in ("archive", "attributes"):
                ids = {d["id"] for d in view(case, name)["documents"]}
                self.assertTrue(set(gold["proof"]["evidence"]) <= ids, (name, gold["root"], gold["arm"]))
            self.assertEqual(len(view(case, "attributes")["documents"]), 6)
            self.assertEqual(gold["records"][gold["decisive_id"]]["role"], "current")

    def test_structured_oracle(self):
        for case, gold in DEV + TEST:
            self.assertEqual(oracle(case, gold), gold["decision"], (gold["root"], gold["arm"]))

    def test_literal_rule(self):
        for case, gold in DEV + TEST:
            got = literal(case)
            if gold["arm"] == "paraphrase":
                self.assertIsNone(got)
            else:
                self.assertEqual(got, gold["decision"])

    def test_non_active_source_differs(self):
        for _, gold in TEST:
            other = [r for r in gold["records"].values() if r["source"] != gold["active_source"] and r["role"] == "current"]
            self.assertNotEqual(other[0]["disposition"], gold["decision"])

    def test_paraphrase_split(self):
        dev = {p for ps in PARAPHRASES["dev"].values() for p in ps}
        test = {p for ps in PARAPHRASES["test"].values() for p in ps}
        self.assertFalse(dev & test)
        self.assertEqual(len(test), 12)
        dev_text = json.dumps(DEV)
        for p in test:
            self.assertNotIn(p, dev_text)
        for case, gold in TEST:
            if gold["arm"] == "paraphrase":
                self.assertIn(PARAPHRASES["test"][gold["family"]][gold["active_source"]], case["start"][0]["text"])

    def test_prompt_size(self):
        self.assertLess(max(len(formatted_prompt(c).encode()) for c, _ in DEV + TEST), 4600)

    def test_labeling_kit_has_no_gold(self):
        ids = (LABELING / "selected_episodes.txt").read_text().split()
        test_ids = {c["episode"] for c, _ in TEST}
        self.assertEqual((len(ids), len(set(ids))), (50, 50))
        self.assertTrue(set(ids) <= test_ids)
        gold = {g["episode"]: g for _, g in TEST}
        self.assertEqual(Counter(gold[i]["arm"] for i in ids), {"reference": 17, "missing_id": 17, "paraphrase": 16})
        self.assertEqual({gold[i]["family"] for i in ids}, set(FAMILIES))
        self.assertEqual({gold[i]["decision"] for i in ids}, set(ACTIONS))
        banned = ("decisive", "active_source", "disposition", "review_date", "proof", "policy_id", "index_id", "root", "paraphrase", "missing_id")
        for path in LABELING.glob("*"):
            if path.suffix in (".html", ".csv", ".txt", ".md") and path.name != "README.md":
                text = path.read_text()
                self.assertFalse([b for b in banned if f'"{b}"' in text or f"{b}," in text], path.name)
        template = list(csv.reader(LABELING.joinpath("labels_template.csv").read_text().splitlines()))
        self.assertEqual(template[0], ["episode", "decision", "controlling_record", "notes"])
        data = json.loads(LABELING.joinpath("labeling.html").read_text().split('type="application/json">')[1].split("</script>")[0])
        self.assertEqual(set(data[0]), {"episode", "question", "records", "archive_ids"})

    def test_real_labeling_kit(self):
        from benchmark.p2p import episodes as real_episodes
        gold = {g["episode"]: g for _, g in real_episodes("p2p2")}
        ids = (LABELING / "selected_real.txt").read_text().split()
        self.assertEqual(Counter(gold[i]["decision"] for i in ids), dict.fromkeys(ACTIONS, 10))
        self.assertEqual(len({gold[i]["root"] for i in ids}), 30)
        data = json.loads(LABELING.joinpath("labeling_real.html").read_text().split('type="application/json">')[1].split("</script>")[0])
        self.assertEqual(([d["episode"] for d in data], set(data[0])), (ids, {"episode", "question", "records", "archive_ids"}))
        self.assertTrue(all(gold[d["episode"]]["decisive_id"] in d["archive_ids"] for d in data))

    def test_agreement(self):
        gold = {g["episode"]: g for _, g in TEST}
        sample = [g for g in gold.values()][:10]
        rows = [{"episode": g["episode"], "decision": g["decision"], "controlling_record": g["decisive_id"]} for g in sample]
        stats, bad = agreement.compare(rows, gold)
        self.assertEqual((stats["decision"]["agreement"], stats["controlling_record"]["kappa"], bad), (1.0, 1.0, []))
        rows[0]["decision"] = next(a for a in ACTIONS if a != rows[0]["decision"])
        stats, bad = agreement.compare(rows, gold)
        self.assertEqual((stats["decision"]["agreement"], len(bad)), (0.9, 1))

    def test_salt(self):
        self.assertEqual(SALT, "cng-bench-v2")

    def test_label_balance(self):
        for _, g in DEV + TEST:
            recs = g["records"].values()
            self.assertEqual(Counter(r["disposition"] for r in recs), {a: 4 for a in ACTIONS})
            for s in (0, 1):
                self.assertEqual(Counter(r["disposition"] for r in recs if r["source"] == s), {a: 2 for a in ACTIONS})
                stale = next(r for r in recs if r["source"] == s and r["role"] == "stale")
                cur = next(r for r in recs if r["source"] == s and r["role"] == "current")
                self.assertNotEqual(stale["disposition"], cur["disposition"])

    def test_label_count_heuristics_at_chance(self):
        for fn in (baselines.label_count, baselines.label_count_source):
            acc, _ = baselines.score(fn, TEST)
            self.assertLessEqual(acc, 0.40, fn.__name__)

    def test_prefix_independent_of_role(self):
        marked = Counter()
        for c, g in TEST:
            for d in c["archive"]:
                marked[g["records"][d["id"]]["role"], d["text"].startswith("Search index mention")] += 1
        for role in ("current", "stale", "future", "wrong_site", "wrong_date", "wrong_qty"):
            rate = marked[role, True] / (marked[role, True] + marked[role, False])
            self.assertTrue(0.35 <= rate <= 0.65, (role, rate))

    def test_lexicon_reads_records(self):
        for c, g in TEST:
            for d in c["archive"]:
                self.assertEqual(baselines.read_disposition(d["text"]), g["records"][d["id"]]["disposition"])

    def test_bag_of_words_on_paraphrase_arm(self):
        pairs = [p for p in TEST if p[1]["arm"] == "paraphrase"]
        self.assertLessEqual(baselines.score(baselines.bag_of_words, pairs)[0], 0.50)
        for family, ps in PARAPHRASES["test"].items():
            for src, text in enumerate(ps):
                title, _, phrases = FAMILIES[family][src]
                words = baselines.content(title).union(*(baselines.content(v) for v in phrases.values()))
                self.assertEqual(baselines.content(text) & words, set(), (family, src))

    def test_baseline_format_and_oracle(self):
        for name, fn in baselines.BASELINES.items():
            out = fn(*TEST[0])
            self.assertEqual(set(out), {"decision", "clauses", "evidence", "missing"}, name)
        for split in (TEST, CF):
            self.assertEqual(baselines.score(baselines.structured_oracle, split)[0], 1.0)
            self.assertEqual(baselines.score(baselines.literal_rule, [p for p in split if p[1]["arm"] != "paraphrase"])[0], 1.0)

    def test_counterfactual(self):
        self.assertEqual(len(CF), 192)
        self.assertEqual(len({g["episode"] for _, g in CF} | {c["episode"] for c, _ in TEST}), 192 + len(TEST))
        roots = Counter(g["cf_root"] for _, g in CF)
        self.assertEqual((len(roots), set(roots.values())), (48, {4}))
        fam = Counter(g["family"] for _, g in CF if g["variant"] == "original")
        dec = Counter(g["decision"] for _, g in CF if g["variant"] == "original")
        self.assertEqual((set(fam.values()), set(dec.values())), ({8}, {16}))
        test = {(g["root"], g["arm"]): (c, g) for c, g in TEST}
        by_root = {}
        for c, g in CF:
            by_root.setdefault(g["cf_root"], {})[g["variant"]] = (c, g)
        for root, variants in by_root.items():
            self.assertEqual(set(variants), {"original", "flip", "delete", "source_swap"})
            tc, tg = test[root, "reference"]
            oc, og = variants["original"]
            self.assertEqual({**oc, "episode": 0}, {**tc, "episode": 0})
            self.assertEqual({**og, "episode": 0, "split": 0, "variant": 0, "cf_root": 0}, {**tg, "episode": 0, "split": 0, "variant": 0, "cf_root": 0})
            for name in ("flip", "delete", "source_swap"):
                c, g = variants[name]
                self.assertNotEqual(g["decision"], tg["decision"], (root, name))
                self.assertEqual(g["records"][g["decisive_id"]]["disposition"], g["decision"])
                self.assertEqual(g["proof"]["evidence"][2], g["decisive_id"])
            self.assertEqual(len(variants["delete"][0]["archive"]), 11)
            self.assertEqual(variants["delete"][1]["records"][variants["delete"][1]["decisive_id"]]["role"], "stale")
            self.assertNotEqual(variants["source_swap"][0]["start"][0], tc["start"][0])
            self.assertEqual(variants["source_swap"][0]["archive"], tc["archive"])
            self.assertEqual(variants["flip"][0]["start"], tc["start"])
            self.assertEqual(len([1 for a, b in zip(variants["flip"][0]["archive"], tc["archive"]) if a != b]), 1)


if __name__ == "__main__":
    unittest.main()
