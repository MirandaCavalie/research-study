"""Build the human-labeling kit: 50 test episodes, stratified, no gold in the output."""

import csv
import json
from hashlib import sha256
from pathlib import Path

from benchmark.generate import ACTIONS, ARMS, FAMILIES, episodes

OUT = Path(__file__).parent
QUOTA = {"reference": 17, "missing_id": 17, "paraphrase": 16}  # 50 of the 54 family x decision x arm cells


def rank(*parts):
    return sha256(("cng-label-v1:" + ":".join(parts)).encode()).hexdigest()


def select():
    """Deterministic: per arm, keep QUOTA cells of family x decision; one episode per cell."""
    by_cell = {}
    for case, gold in episodes("test"):
        by_cell.setdefault((gold["arm"], gold["family"], gold["decision"]), []).append((case, gold))
    chosen = []
    for arm in ARMS:
        cells = sorted(((f, d) for f in FAMILIES for d in ACTIONS), key=lambda c: rank(arm, *c))[:QUOTA[arm]]
        for f, d in cells:
            chosen.append(min(by_cell[arm, f, d], key=lambda cg: rank(cg[0]["episode"])))
    return sorted(chosen, key=lambda cg: rank("order", cg[0]["episode"]))  # shuffled presentation order


def render(case):
    return {"episode": case["episode"], "question": case["question"],
            "records": [{"id": d["id"], "text": d["text"]} for d in [*case["start"], *case["archive"]]],
            "archive_ids": [d["id"] for d in case["archive"]]}


def build():
    chosen = select()
    assert len(chosen) == 50
    items = [render(case) for case, _ in chosen]
    ids = [i["episode"] for i in items]
    (OUT / "selected_episodes.txt").write_text("\n".join(ids) + "\n")
    with (OUT / "labels_template.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["episode", "decision", "controlling_record", "notes"])
        w.writerows([i, "", "", ""] for i in ids)
    html = (OUT / "template.html").read_text().replace("__DATA__", json.dumps(items).replace("<", "\\u003c"))
    (OUT / "labeling.html").write_text(html)
    return chosen


if __name__ == "__main__":
    build()
