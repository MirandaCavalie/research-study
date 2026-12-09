"""Audit the strict justification scorer on the v4/v5 pilot traces (offline, no API calls).

Usage: python3 pilots/scorer_audit.py   (run from the repo root or pilots/)
"""

from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from invoice_shift_cases import episodes  # noqa: E402

TRACES = {
    "v4 free citations": HERE / "results/invoice_shift_dev_v4_attributes_trace.jsonl",
    "v5 enum citations": HERE / "results/invoice_shift_dev_v5_citation_choices_trace.jsonl",
}


def audit(path):
    gold = {g["episode"]: g for _, g, _ in episodes()}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r["status"] == "scored"]
    failed_fields, wrong, wrong_cited, right, right_cited = Counter(), Counter(), Counter(), Counter(), Counter()
    for r in rows:
        g, p, model = gold[r["episode"]], r["prediction"], r["model"].split("/")[1]
        proof = g["proofs"][0]
        decisive = proof["evidence"][-1] in set(p.get("evidence") or [])
        if p["decision"] == g["decision"]:
            right[model] += 1
            right_cited[model] += decisive
            failed = tuple(k for k in ("clauses", "evidence", "missing") if set(p.get(k) or []) != set(proof[k]))
            failed_fields[failed or ("none",)] += 1
        else:
            wrong[model] += 1
            wrong_cited[model] += decisive
    return {"strict_failures_on_correct_actions": {"+".join(k): v for k, v in failed_fields.items()},
            "correct_actions_citing_decisive": {m: f"{right_cited[m]}/{right[m]}" for m in right},
            "wrong_actions_citing_decisive": {m: f"{wrong_cited[m]}/{wrong[m]}" for m in wrong},
            "wrong_actions_citing_decisive_total": f"{sum(wrong_cited.values())}/{sum(wrong.values())}"}


if __name__ == "__main__":
    print(json.dumps({name: audit(path) for name, path in TRACES.items()}, indent=2))
