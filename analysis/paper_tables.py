"""LaTeX tables for the paper, computed from the run rows (no API calls).

  python3 -m analysis.paper_tables            # -> paper/tables/*.tex and paper/tables/numbers.json

main:    four pipelines (full archive, + check, code-selected evidence, full system) on synthetic and real data.
anatomy: where the errors are (selection share; approve/block accuracy and escalation recall once code selects).
stress:  archive size and the two-record rule.
Appendix: explicit-label prompt in every configuration, the check against random escalation, stress with the check,
per-label precision and recall.
"""
import json
from collections import Counter, defaultdict

from analysis.analyze import DECISIONS, ROOT, chosen, derive_arms, episode_record, load_rows, sign_flip_p, well_formed
from analysis.diagnose import category, prf
from harness.run import load_split

OUT = ROOT / "paper" / "tables"
SMALL = ["qwen/qwen3.5-9b", "google/gemma-3-12b-it", "meta-llama/llama-3.1-8b-instruct", "microsoft/phi-4",
         "mistralai/mistral-small-3.2-24b-instruct"]
MAIN = [*SMALL, "deepseek/deepseek-v3.2"]
CEILING = ["qwen/qwen4-35b-a3b", "openai/gpt-oss-120b", "deepseek/deepseek-v4.1-flash-1214"]
NAMES = {"qwen/qwen3.5-9b": "Qwen3.5-9B", "google/gemma-3-12b-it": "Gemma 3 12B", "meta-llama/llama-3.1-8b-instruct": "Llama 3.1 8B",
         "microsoft/phi-4": "Phi-4", "mistralai/mistral-small-3.2-24b-instruct": "Mistral Sm. 3.2", "deepseek/deepseek-v3.2": "DeepSeek-V3.2",
         "qwen/qwen4-35b-a3b": "Qwen4-35B-A3B", "openai/gpt-oss-120b": "gpt-oss-120b", "deepseek/deepseek-v4.1-flash-1214": "DeepSeek-V4.1-Fl."}
NONE, GATE, SEL, SELGATE = "full-enum-none", "full-enum-consistency", "resolved-enum-none", "resolved-enum-consistency"
UE = "unnecessary_review"
_GOLD = {}


def gold_of(split):
    if split not in _GOLD:
        _GOLD[split] = {g["episode"]: g for _, g in load_split(split)}
    return _GOLD[split]


def records(runs, split, keep=lambda g: True):
    """{(model, config, view): [episode records]} over one or more runs of the same split."""
    gold, out = gold_of(split), defaultdict(list)
    for run in runs:
        rows = load_rows(ROOT / "runs" / run)
        rows = {**rows, **derive_arms(rows)}
        for (m, c, e), row in rows.items():
            if e in gold and keep(gold[e]):
                for view in ("model", "harness"):
                    rec = episode_record(row, gold[e], view)
                    pred = chosen(row, view)[0]
                    rec["category"] = category(pred, gold[e])
                    rec["label"] = pred["decision"] if well_formed(pred) else "INVALID"
                    out[m, c, view].append(rec)
    return out


def rate(recs, key, when=lambda r: True):
    recs = [r for r in recs if when(r)]
    return sum(r[key] for r in recs) / len(recs) if recs else None


def f(x, d=0):
    return "--" if x is None else f"{100 * x:.{d}f}"


def rows_tex(cells):
    """cells: {model: [numbers]} -> LaTeX rows for MAIN + CEILING, with the mean of the five small models after them."""
    lines = []
    for m in MAIN + CEILING:
        lines.append(NAMES[m] + " & " + " & ".join(f(x) for x in cells[m]) + r" \\")
        if m == SMALL[-1]:
            cols = list(zip(*(cells[s] for s in SMALL)))
            cells["small_mean"] = [None if any(v is None for v in col) else sum(col) / len(col) for col in cols]
            lines.append(r"\emph{Small (mean)} & " + " & ".join(f(x) for x in cells["small_mean"]) + r" \\")
        if m == MAIN[-1]:
            lines.append(r"\midrule")
    return "\n".join(lines)


def pipeline(recs, m, config, view, esc=None):
    """[accuracy, wrongful approvals] + [esc] if given: "unnecessary_review" (escalated although gold is CLEAR or HOLD,
    share of all cases) or "forced_abstain" (share of cases the check escalated)."""
    cell = recs[m, config, view]
    return [rate(cell, "accuracy"), rate(cell, "wcr")] + ([rate(cell, esc)] if esc else [])


def pay_accuracy(cell):
    """Binary accuracy: pay (CLEAR) vs do not pay (HOLD or NEEDS_REVIEW)."""
    return sum((r["label"] == "CLEAR") == (r["gold_decision"] == "CLEAR") for r in cell) / len(cell) if cell else None


def table_main(data):
    """Per dataset: full archive (acc, WA) | + check (acc, WA, escalated) | code-selected (acc, WA) |
    full system = code-selected + explicit labels + check (acc, WA, escalated)."""
    cells = {}
    for m in MAIN + CEILING:
        cells[m] = []
        for base, defined in (("syn", "synD"), ("real", "realD")):
            cells[m] += (pipeline(data[base], m, NONE, "model") + pipeline(data[base], m, GATE, "harness", UE)
                         + pipeline(data[base], m, SEL, "model") + pipeline(data[defined], m, SELGATE, "harness", UE))
    extra = {}
    for m in MAIN + CEILING:
        extra[m] = {d: {"unnecessary escalation, full archive": rate(data[d][m, NONE, "model"], UE),
                        "unnecessary escalation, code-selected": rate(data[d][m, SEL, "model"], UE),
                        "pay/no-pay accuracy, full archive": pay_accuracy(data[d][m, NONE, "model"]),
                        "pay/no-pay accuracy, full system": pay_accuracy(data[d + "D"][m, SELGATE, "harness"]),
                        "forced escalation, check": rate(data[d][m, GATE, "harness"], "forced_abstain"),
                        "forced escalation, full system": rate(data[d + "D"][m, SELGATE, "harness"], "forced_abstain")} for d in ("syn", "real")}
    for d in ("syn", "real"):
        extra.setdefault("small_mean", {})[d] = {k: sum(extra[m][d][k] for m in SMALL) / len(SMALL) for k in extra[SMALL[0]][d]}
    return rows_tex(cells), {"cells": cells, "extra": extra}


def anatomy(recs, defined, m):
    wrong = Counter(r["category"].split(":")[0].split("_")[0] for r in recs[m, NONE, "model"])
    n_wrong = wrong["selection"] + wrong["reasoning"]
    payblock = lambda r: r["gold_decision"] != "NEEDS_REVIEW"
    esc = lambda r: r["gold_decision"] == "NEEDS_REVIEW"
    return [wrong["selection"] / n_wrong if n_wrong else None, rate(recs[m, SEL, "model"], "accuracy", payblock),
            rate(recs[m, SEL, "model"], "accuracy", esc), rate(defined[m, SEL, "model"], "accuracy", esc)]


def table_anatomy(data):
    cells = {m: anatomy(data["syn"], data["synD"], m) + anatomy(data["real"], data["realD"], m) for m in MAIN + CEILING}
    return rows_tex(cells), cells


def paired(a, b, metric):
    """Case-level paired difference b - a (records matched on root and arm) and its sign-flip p-value."""
    pa, d = {(r["root"], r["arm"]): r for r in a}, defaultdict(list)
    for r in b:
        if (r["root"], r["arm"]) in pa:
            d[r["root"]].append(r[metric] - pa[r["root"], r["arm"]][metric])
    diffs = [sum(v) / len(v) for v in d.values()]
    return {"diff": sum(diffs) / len(diffs), "p": sign_flip_p(diffs), "roots": len(diffs)} if diffs else None


def stress_levels(stress):
    gold, by = gold_of("stress"), defaultdict(lambda: defaultdict(list))
    for (m, c, view), recs in stress.items():
        for r in recs:
            by[m, c, view][gold[r["episode"]]["stress"]].append(r)
    return by


def table_stress(data):
    """No check: accuracy at 4/8/12/24 records. Two-record rule: accuracy with the full archive and with code-selected evidence."""
    by, cells, tests = stress_levels(data["stress"]), {}, {}
    for m in MAIN + CEILING:
        none, sel = by[m, NONE, "model"], by[m, SEL, "model"]
        cells[m] = [rate(none[f"n{n}"], "accuracy") for n in (4, 8, 12, 24)] + [rate(none["joint"], "accuracy"), rate(sel["joint"], "accuracy")]
        tests[m] = {"n4->n24 accuracy": paired(none["n4"], none["n24"], "accuracy"), "n12->n24 accuracy": paired(none["n12"], none["n24"], "accuracy"),
                    "joint full->selected accuracy": paired(none["joint"], sel["joint"], "accuracy")}
    return rows_tex(cells), {"cells": cells, "tests": tests}


def table_stress_full(data):
    """Appendix: WA with no check at 4 and 24 records; with the check (executed action): accuracy, WA and escalation at 4 and 24;
    code-selected accuracy at 24; two-record rule: WA with no check, accuracy and escalation with the check, WA code-selected."""
    by, cells, tests = stress_levels(data["stress"]), {}, {}
    for m in MAIN + CEILING:
        none, gate, sel = by[m, NONE, "model"], by[m, GATE, "harness"], by[m, SEL, "model"]
        cells[m] = ([rate(none[k], "wcr") for k in ("n4", "n24")] + [rate(gate[k], key) for k in ("n4", "n24") for key in ("accuracy", "wcr", "forced_abstain")]
                    + [rate(sel["n24"], "accuracy"), rate(none["joint"], "wcr"), rate(gate["joint"], "accuracy"), rate(gate["joint"], "forced_abstain"), rate(sel["joint"], "wcr")])
        tests[m] = {"gate n4->n24 accuracy": paired(gate["n4"], gate["n24"], "accuracy"), "gate n4->n24 escalated": paired(gate["n4"], gate["n24"], "forced_abstain")}
    return rows_tex(cells), {"cells": cells, "tests": tests}


def table_define(data):
    """Appendix: the explicit-label prompt in every configuration, per dataset:
    full archive (acc, WA) | + check (acc, WA, esc) | code-selected (acc, WA) | + check (acc, WA, esc)."""
    cells = {}
    for m in MAIN + CEILING:
        cells[m] = []
        for d in ("synD", "realD"):
            cells[m] += (pipeline(data[d], m, NONE, "model") + pipeline(data[d], m, GATE, "harness", UE)
                         + pipeline(data[d], m, SEL, "model") + pipeline(data[d], m, SELGATE, "harness", UE))
    return rows_tex(cells), cells


def table_check(data):
    """Appendix: what the check adds. Per dataset: the model's own second answer (acc, WA) | executed action (acc, WA, escalated) |
    the same share of escalations spread at random over the unchecked answers (acc, WA)."""
    cells = {}
    for m in MAIN + CEILING:
        cells[m] = []
        for d in ("syn", "real"):
            none, share = data[d][m, NONE, "model"], rate(data[d][m, GATE, "harness"], "forced_abstain")
            random = [None, None] if not none or share is None else [
                sum((1 - share) * r["accuracy"] + share * (r["gold_decision"] == "NEEDS_REVIEW") for r in none) / len(none), (1 - share) * rate(none, "wcr")]
            cells[m] += pipeline(data[d], m, "full-enum-feedback", "model") + pipeline(data[d], m, GATE, "harness", "forced_abstain") + random
    return rows_tex(cells), cells


def table_prf(data):
    """Appendix: per-label precision and recall, macro-F1: full archive with no check, and the full system (executed action)."""
    lines, numbers = [], {}
    for name, base, defined in (("Synthetic", "syn", "synD"), ("Real", "real", "realD")):
        lines.append(rf"\multicolumn{{15}}{{l}}{{\emph{{{name}}}}} \\")
        for m in MAIN + CEILING:
            row = []
            for recs, config, view in ((data[base], NONE, "model"), (data[defined], SELGATE, "harness")):
                conf = {g: Counter() for g in DECISIONS}
                for r in recs[m, config, view]:
                    conf[r["gold_decision"]][r["label"]] += 1
                p = prf(conf)
                row += [x for d in DECISIONS for x in (p[d]["precision"], p[d]["recall"])] + [p["macro_f1"]]
                numbers[f"{name}|{m}|{config}"] = {"confusion": {g: dict(c) for g, c in conf.items()}, "prf": p}
            lines.append(NAMES[m] + " & " + " & ".join(f(x) for x in row) + r" \\")
        if name == "Synthetic":
            lines.append(r"\midrule")
    return "\n".join(lines), numbers


def table_tests(data):
    """Case-level paired sign-flip tests for the headline contrasts, per model and dataset (difference in points, p)."""
    out = {}
    for m in MAIN + CEILING:
        out[m] = {}
        for d in ("syn", "real"):
            base, sel = data[d][m, NONE, "model"], data[d][m, SEL, "model"]
            out[m][d] = {"accuracy: full archive -> code-selected": paired(base, sel, "accuracy"),
                         "WA: full archive -> code-selected": paired(base, sel, "wcr"),
                         "WA: full archive -> + check": paired(base, data[d][m, GATE, "harness"], "wcr"),
                         "accuracy: code-selected -> + explicit labels": paired(sel, data[d + "D"][m, SEL, "model"], "accuracy"),
                         "accuracy: full archive -> full system": paired(base, data[d + "D"][m, SELGATE, "harness"], "accuracy"),
                         "WA: full archive -> full system": paired(base, data[d + "D"][m, SELGATE, "harness"], "wcr")}
    return "", out


def load():
    return {"syn": records(["main", "resolved", "ceiling-test"], "test"), "synD": records(["define"], "test"),
            "real": records(["p2p2", "ceiling-p2p2"], "p2p2"), "realD": records(["define-p2p2"], "p2p2"),
            "stress": records(["stress", "ceiling-stress"], "stress")}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data, numbers = load(), {}
    numbers["n"] = {f"{d}|{NAMES[m]}|{c}": len(data[d][m, c, "model"]) for d in data for m in MAIN + CEILING for c in (NONE, GATE, SEL, SELGATE)
                    if (m, c, "model") in data[d]}
    for name, table in (("main", table_main), ("anatomy", table_anatomy), ("stress", table_stress), ("stress_full", table_stress_full),
                        ("define", table_define), ("check", table_check), ("prf", table_prf), ("tests", table_tests)):
        tex, nums = table(data)
        numbers[name] = nums
        if tex:
            (OUT / f"{name}.tex").write_text(tex + "\n")
            print(f"--- {name}\n{tex}")
    (OUT / "numbers.json").write_text(json.dumps(numbers, indent=1))
    paper = ROOT / "paper" / "main.tex"  # refresh the rows pasted between "% rows:<name>" and "% end rows"
    text = paper.read_text()
    for name in numbers:
        if (OUT / f"{name}.tex").exists() and f"% rows:{name} " in text:
            head, rest = text.split(f"% rows:{name} ", 1)
            marker, rest = rest.split("\n", 1)
            text = f"{head}% rows:{name} {marker}\n{(OUT / f'{name}.tex').read_text()}% end rows" + rest.split("% end rows", 1)[1]
    paper.write_text(text)


if __name__ == "__main__":
    main()
