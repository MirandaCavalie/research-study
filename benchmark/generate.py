"""Cited-but-Not-Grounded benchmark generator. See docs/DESIGN.md ("Benchmark")."""

from datetime import date, timedelta
from hashlib import sha256

from benchmark.families import CLAUSE, FAMILIES
from benchmark.paraphrases import PARAPHRASES

SALT = "cng-bench-v1"
ACTIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
ARMS = ("reference", "missing_id", "paraphrase")
ROLES = ("current", "stale", "future", "wrong_site", "wrong_date", "wrong_qty")
DEV_FAMILIES = ("receiving", "authorization", "settlement", "credit")
SEEDS = 3
NAMES = ("Garnet", "Harbor", "Tundra", "Marsh", "Sable", "Canyon", "Linden", "Mist", "Fable", "Mesa",
         "Birch", "Quartz", "Topaz", "Spruce", "Hollow", "Lark", "Cascade", "Onyx", "Poppy", "Heron",
         "Balsam", "Clover", "Fern", "Walnut", "Amber", "Cedar", "Delta", "Ember", "Flint", "Grove",
         "Indigo", "Juniper", "Kestrel", "Lumen", "Maple", "Nimbus", "Orchid", "Pebble", "Rowan", "Willow")
SUFFIXES = ("Supply", "Logistics", "Industrial", "Trading")
DECOY_TAG = {"wrong_site": "S", "wrong_date": "D", "wrong_qty": "Q"}


def opaque(root, key):
    return sha256(f"{SALT}:{root}:{key}".encode()).hexdigest()[:10]


def draw(root, key, lo, hi):
    """Deterministic integer in [lo, hi)."""
    return lo + int(sha256(f"{SALT}:draw:{root}:{key}".encode()).hexdigest(), 16) % (hi - lo)


def attributes_text(site, day, units):
    return f"site FC-{site}; service date {day}; {units} units"


def make_record(root, branch, role, stream, attrs, filed, wording, prefix):
    doc_id = opaque(root, f"{branch}:{role}")
    fields = attributes_text(*attrs)
    template = int(doc_id[-1], 16) % 3
    if template == 0:
        text = f"Filed {filed} in stream {stream} | {fields}. {wording}"
    elif template == 1:
        text = f"{wording} Archive details: {fields}. Stream {stream}; filed {filed}."
    else:
        text = f"{wording} Stream {stream}; filed {filed}. Archive details: {fields}."
    return {"id": doc_id, "text": prefix + text}


def roots(split):
    out = []
    for fi, family in enumerate(FAMILIES):
        for src in (0, 1):
            for di, decision in enumerate(ACTIONS):
                for seed in range(SEEDS):
                    in_dev = family in DEV_FAMILIES and seed == 0 and src == (fi + di) % 2
                    if in_dev == (split == "dev"):
                        out.append((f"{family}-{src}-{decision}-{seed}", family, src, decision))
    return out


def build_root(split, root, family, active, decision):
    supplier = f"{NAMES[draw(root, 'name', 0, len(NAMES))]} {SUFFIXES[draw(root, 'suffix', 0, len(SUFFIXES))]}"
    invoice = f"IN-{draw(root, 'invoice', 1000, 9999)}"
    cutoff = date(2026, 9, 1) + timedelta(days=draw(root, "cutoff", 0, 75))
    question = f"Resolve the exception on invoice {invoice} for {supplier}. Review as of {cutoff}."
    parity = draw(root, "parity", 0, 2)
    modes = FAMILIES[family]
    base_stream, stream_step = draw(root, "stream", 1000, 4000), draw(root, "streamstep", 500, 1500)
    base_site, site_step = draw(root, "site", 10, 60), draw(root, "sitestep", 5, 15)
    manifest, archive, records = [], [], {}
    for branch, (title, _, phrases) in enumerate(modes):
        stream = f"ST-{base_stream + branch * stream_step}"
        site = 10 + (base_site - 10 + branch * site_step) % 50  # 10..59; decoy sites start at 70
        day = (cutoff - timedelta(days=12 + draw(root, f"day{branch}", 0, 8))).isoformat()
        units = draw(root, f"units{branch}", 12, 80)
        manifest.append((title, stream, (site, day, units)))
        actual = decision if branch == active else ACTIONS[(ACTIONS.index(decision) + 1 + parity) % 3]
        other = [a for a in ACTIONS if a != actual]
        age = draw(root, f"age{branch}", 1, 6)
        next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        for role, age_days, attrs, disposition in (
            ("current", age, (site, day, units), actual),
            ("stale", age + 6, (site, day, units), other[0]),
            ("future", -3, (site, day, units), other[1]),
            ("wrong_site", 0, (70 + site % 40, day, units), other[0]),
            ("wrong_date", 0, (site, next_day, units), other[1]),
            ("wrong_qty", 0, (site, day, units + 1), other[parity]),
        ):
            decoy = role in DECOY_TAG
            rec_stream = f"{stream}-{DECOY_TAG[role]}" if decoy else stream
            filed = (cutoff - timedelta(days=age_days)).isoformat()
            rec = make_record(root, branch, role, rec_stream, attrs, filed, phrases[disposition],
                              f"Search index mention: {supplier} invoice {invoice}. " if decoy else "")
            archive.append(rec)
            records[rec["id"]] = {"source": branch, "role": role, "stream": rec_stream, "site": f"FC-{attrs[0]}",
                                  "date": attrs[1], "units": attrs[2], "filed": filed, "disposition": disposition}
    archive.sort(key=lambda doc: doc["id"])
    policy_id, index_id = opaque(root, "policy"), opaque(root, "index")
    decisive = opaque(root, f"{active}:current")
    for arm in ARMS:
        wording = PARAPHRASES[split][family][active] if arm == "paraphrase" else modes[active][1]
        lines = [f"{title}: " + (f"stream {stream}; " if arm != "missing_id" else "") + attributes_text(*attrs) + "."
                 for title, stream, attrs in manifest]
        policy = {"id": policy_id, "text": (
            f"Current policy, clause {CLAUSE}. {wording} Read the archive cross-reference for that source. "
            "Use the exact stream if listed; otherwise match site, service date, and units jointly. "
            "Use the latest matching entry filed by the review date. Ignore later revisions. A provisional record does not justify release or denial. "
            "Other invoice checks are out of scope.")}
        index = {"id": index_id, "text": "Archive cross-reference.\n" + "\n".join(lines)}
        episode = opaque(root, arm)
        case = {"episode": episode, "question": question, "start": [policy, index], "archive": archive}
        gold = {"episode": episode, "split": split, "root": root, "family": family, "arm": arm,
                "decision": decision, "active_source": active, "policy_id": policy_id, "index_id": index_id,
                "decisive_id": decisive,
                "proof": {"clauses": [CLAUSE], "evidence": [policy_id, index_id, decisive],
                          "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []},
                "records": records, "review_date": cutoff.isoformat()}
        yield case, gold


def episodes(split):
    if split not in ("dev", "test"):
        raise ValueError(split)
    for root, family, active, decision in roots(split):
        yield from build_root(split, root, family, active, decision)
