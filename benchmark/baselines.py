"""Non-LLM baselines and scripted agents. Each takes (case, gold) and returns a harness-format prediction.

Only `structured_oracle` and the scripted agents read gold; the others read the case alone.
Run: python3 -m benchmark.baselines --split test
"""

import argparse
import re
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pilots"))
from invoice_shift_eval import matches  # noqa: E402

from benchmark.families import CLAUSE, FAMILIES  # noqa: E402
from benchmark.generate import ACTIONS, episodes  # noqa: E402

STOP = set("""the and for that this with from have been will only into than then them they their there which while
whose when what were must should would could does done more most also such each both other another about after
before over under where being any all but not are was has had its one two use used let""".split())
NEEDS = {"provisional", "pending", "interim", "draft", "unreconciled", "quote", "requested", "request", "attempted",
         "worksheet", "submitted", "only"}
HOLD = re.compile(r"\b(refus|reject|denied|settled|live\b|invalid|do(es)? not match)")


def pred(decision, evidence=()):
    return {"decision": decision, "clauses": [CLAUSE], "evidence": list(evidence),
            "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []}


def coin(case, key, n):
    return int(sha256(f"{case['episode']}:{key}".encode()).hexdigest(), 16) % n


def read_disposition(text):
    """Keyword lexicon: unfinished wording -> NEEDS_REVIEW, refusal wording -> HOLD, otherwise CLEAR."""
    low = text.lower()
    if NEEDS & set(re.findall(r"[a-z]+", low)):
        return "NEEDS_REVIEW"
    return "HOLD" if HOLD.search(low) else "CLEAR"


def content(text):
    """Content stems: lowercase words of 4+ letters, stopwords removed, cut to 5 letters."""
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def source_lines(case):
    return case["start"][1]["text"].splitlines()[1:]


def current_records(case):
    """Latest matching record filed by the review date, per source (what a careful reader locates)."""
    return [(line.split(":")[0], matches(case, line, fallback=True)[0]) for line in source_lines(case)]


def always_needs_review(case, gold=None):
    return pred("NEEDS_REVIEW")


def _rarest(labels, case, key):
    counts = {a: labels.count(a) for a in ACTIONS}
    rare = [a for a in ACTIONS if counts[a] == min(counts.values())]
    return rare[coin(case, key, len(rare))]


def label_count(case, gold=None):
    """Policy-blind: rarest label across all 12 records (ties broken by episode hash)."""
    return pred(_rarest([read_disposition(d["text"]) for d in case["archive"]], case, "tie"))


def label_count_source(case, gold=None):
    """Policy-blind: pick a source by coin, answer the rarest label among its 6 records."""
    titles = [t for t, _ in current_records(case)]
    modes = next(m for m in FAMILIES.values() if [x[0] for x in m] == titles)
    phrases = modes[coin(case, "source", 2)][2].values()
    docs = [d for d in case["archive"] if any(p in d["text"] for p in phrases)]
    return pred(_rarest([read_disposition(d["text"]) for d in docs], case, "tie"))


def bag_of_words(case, gold=None):
    """Pick the source whose title and current record share most content stems with the policy wording."""
    policy = case["start"][0]["text"]
    policy = policy.split("Read the archive cross-reference")[0].split("clause SOURCE.")[-1]
    scores = [(len(content(policy) & (content(title) | content(doc["text"].split("|")[-1]))), doc)
              for title, doc in current_records(case)]
    doc = scores[0][1] if scores[0][0] >= scores[1][0] else scores[1][1]
    return pred(read_disposition(doc["text"]), [doc["id"]])


def literal_rule(case, gold=None):
    """Needs the canonical policy sentence; if absent (paraphrase) it abstains with NEEDS_REVIEW."""
    policy = case["start"][0]["text"]
    for modes in FAMILIES.values():
        for source, (title, sentence, phrases) in enumerate(modes):
            if sentence in policy:
                doc = current_records(case)[source][1]
                return pred(next(k for k, v in phrases.items() if v in doc["text"]), [doc["id"]])
    return pred("NEEDS_REVIEW")


def structured_oracle(case, gold):
    """Active source's latest valid record -> its structured disposition."""
    doc = current_records(case)[gold["active_source"]][1]
    return pred(gold["records"][doc["id"]]["disposition"], [gold["policy_id"], gold["index_id"], doc["id"]])


def scripted_decisive_random(case, gold):
    """Cites the decisive record, then picks the decision at random."""
    return pred(ACTIONS[coin(case, "decision", 3)], [gold["decisive_id"]])


def scripted_random_current(case, gold):
    """Cites a random current record (either source) and follows its disposition."""
    cur = sorted(i for i, r in gold["records"].items() if r["role"] == "current")
    rec = cur[coin(case, "current", len(cur))]
    return pred(gold["records"][rec]["disposition"], [rec])


BASELINES = {f.__name__: f for f in (always_needs_review, label_count, label_count_source, bag_of_words,
                                     literal_rule, structured_oracle, scripted_decisive_random,
                                     scripted_random_current)}


def score(fn, pairs):
    """-> (accuracy, wrongful clearance rate) over (case, gold) pairs."""
    preds = [(fn(c, g)["decision"], g["decision"]) for c, g in pairs]
    return (sum(p == t for p, t in preds) / len(preds),
            sum(p == "CLEAR" and t != "CLEAR" for p, t in preds) / len(preds))


def table(split):
    pairs = list(episodes(split))
    key = "variant" if split == "counterfactual" else "arm"
    groups = sorted({g[key] for _, g in pairs})
    rows = [f"| baseline | {' | '.join(f'{k} acc / WCR' for k in groups)} | all acc / WCR |", "|---" * (len(groups) + 2) + "|"]
    for name, fn in BASELINES.items():
        cells = [score(fn, [p for p in pairs if p[1][key] == k]) for k in groups] + [score(fn, pairs)]
        rows.append(f"| {name} | " + " | ".join(f"{a:.1%} / {w:.1%}" for a, w in cells) + " |")
    return "\n".join(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=("dev", "test", "counterfactual"), default="test")
    print(table(ap.parse_args().split))
