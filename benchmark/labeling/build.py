"""Build the human-labeling kits (no gold in the output): 50 synthetic test episodes, stratified,
and 30 real-history episodes (p2p2), 10 per decision."""

import csv
import json
from hashlib import sha256
from pathlib import Path

from benchmark.generate import ACTIONS, ARMS, FAMILIES, episodes
from benchmark.p2p import episodes as real_episodes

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


def select_real():
    """Deterministic: per decision, 10 distinct PO lines; the first 5 with the reference wording, the next 5 paraphrased."""
    by_root = {}
    for case, gold in real_episodes("p2p2"):
        by_root.setdefault((gold["decision"], gold["root"]), {})[gold["arm"]] = (case, gold)
    chosen = []
    for decision in ACTIONS:
        roots = sorted((r for d, r in by_root if d == decision), key=lambda r: rank("real", r))[:10]
        chosen += [by_root[decision, r]["reference" if k < 5 else "paraphrase"] for k, r in enumerate(roots)]
    return sorted(chosen, key=lambda cg: rank("order", cg[0]["episode"]))


def render(case):
    return {"episode": case["episode"], "question": case["question"],
            "records": [{"id": d["id"], "text": d["text"]} for d in [*case["start"], *case["archive"]]],
            "archive_ids": [d["id"] for d in case["archive"]]}


def write(chosen, html_name, ids_name, csv_name, page=lambda html: html):
    items = [render(case) for case, _ in chosen]
    ids = [i["episode"] for i in items]
    (OUT / ids_name).write_text("\n".join(ids) + "\n")
    with (OUT / csv_name).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["episode", "decision", "controlling_record", "notes"])
        w.writerows([i, "", "", ""] for i in ids)
    html = (OUT / "template.html").read_text().replace("__DATA__", json.dumps(items).replace("<", "\\u003c"))
    (OUT / html_name).write_text(page(html))


def build():
    chosen, real = select(), select_real()
    assert (len(chosen), len(real)) == (50, 30)
    write(chosen, "labeling.html", "selected_episodes.txt", "labels_template.csv")
    # own storage key and file name, so a reviewer who opens both pages does not mix the answers
    write(real, "labeling_real.html", "selected_real.txt", "labels_real_template.csv",
          lambda html: html.replace('"cng-labels-v1"', '"cng-labels-real-v1"').replace('"labels.csv"', '"labels_real.csv"'))
    return chosen


if __name__ == "__main__":
    build()
