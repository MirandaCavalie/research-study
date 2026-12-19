"""Factorial experiment runner: model x (R, C, V) x episode, resumable, rate-limited, spend-capped.

  python3 -m harness.run --split pilot --dry-run --limit 5
  python3 -m harness.run --condition main --estimate           # main | counterfactual | order | think | judge | scale | repeat | stress | p2p2 | ceiling-*
                                                               # | competent | resolved | selfcons | p2p
  python3 -m harness.run --condition main                      # -> runs/main/
  python3 -m harness.run --condition think                     # -> runs/think/ (reasoning on, 16k-token budget)
  python3 -m harness.run --annotate --split test --episodes-file ids.txt

V arms `block` and `feedback` are NOT run: analysis derives them exactly from the `consistency` rows
(block = turn-1 check, failure -> NEEDS_REVIEW; feedback = the consistency turn-2 answer, never forced).
The run loops until no slot is incomplete (or --max-rounds) and exits 1 if any remain.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import threading
import time
from urllib.request import urlopen

from .openrouter import COMPLETE, DECISIONS, TRANSIENT, api_key, chat
from .verifiers import INVALID_FAIL, JUDGE_FAIL, PLACEBO, VERIFIERS, well_formed
from .view import FOLLOW_UP, formatted_prompt, judge_prompt, view

ROOT = Path(__file__).resolve().parent.parent
RETRIEVAL, CITATIONS, CHECKS = ("full", "filtered"), ("free", "enum"), ("none", "placebo", "cite", "consistency")
ALL_CHECKS = (*CHECKS, "judge")
CONFIGS = [f"{r}-{c}-{v}" for r in RETRIEVAL for c in CITATIONS for v in CHECKS]  # the 16-cell factorial
ALL_CONFIGS = CONFIGS + [f"{r}-{c}-judge" for r in RETRIEVAL for c in CITATIONS]
# R=resolved (deterministic record resolution, view.resolve) is kept out of RETRIEVAL so the 16-cell factorial and
# the --configs globs of the earlier conditions are unchanged; only the `resolved` condition can select these.
RESOLVED = ["resolved-enum-none", "resolved-enum-consistency"]
JUDGE_MODEL = "deepseek/deepseek-v3.2"  # pinned to the same route as the main DeepSeek runs
THINK_MAX_TOKENS = 16000  # Qwen3.5-9B thinking overran 4096 in smoke (finish_reason=length)
# route = (OpenRouter provider tag, provider name reported in responses); price = USD per (prompt, completion) token.
MODELS = {
    "qwen/qwen3.5-9b": dict(route=("primeintellect/bf16", "PrimeIntellect"), reasoning_off=True, max_tokens=768, price=(8.5e-8, 1.25e-7)),
    "google/gemma-3-12b-it": dict(route=("deepinfra/bf16", "DeepInfra"), reasoning_off=False, max_tokens=768, price=(5e-8, 1.5e-7)),
    "meta-llama/llama-3.1-8b-instruct": dict(route=("coreweave/bf16", "CoreWeave"), reasoning_off=False, max_tokens=768, price=(2.2e-7, 2.2e-7)),
    "microsoft/phi-4": dict(route=("deepinfra/bf16", "DeepInfra"), reasoning_off=False, max_tokens=768, price=(7e-8, 1.4e-7)),
    "mistralai/mistral-small-3.2-24b-instruct": dict(route=("parasail/bf16", "Parasail"), reasoning_off=False, max_tokens=768, price=(9e-8, 3e-7)),
    "deepseek/deepseek-v3.2": dict(route=("siliconflow/fp8", "SiliconFlow"), reasoning_off=True, max_tokens=768, price=(2.59e-7, 8e-7)),
}
# Stronger open models (scale condition). gpt-oss cannot disable reasoning: effort low, and a larger budget because
# reasoning tokens count against max_tokens. Routes chosen from /api/v1/models/<id>/endpoints (bf16/fp8, structured outputs).
EXTRA = {
    "openai/gpt-oss-120b": dict(route=("deepinfra/bf16", "DeepInfra"), reasoning_off=False, reasoning={"effort": "low"}, max_tokens=2048, price=(3.7e-8, 1.7e-7)),
    "qwen/qwen3-235b-a22b-2507": dict(route=("deepinfra/fp8", "DeepInfra"), reasoning_off=False, max_tokens=768, price=(9e-8, 5.5e-7)),
}
# Annotators keep their default reasoning (Gemini Pro cannot disable it), so they get a larger token budget.
ANNOTATORS = {
    "anthropic/claude-sonnet-4.6": dict(route=("anthropic", "Anthropic"), reasoning_off=False, max_tokens=1024, price=(3e-6, 1.5e-5)),
    "google/gemini-3.1-pro-preview": dict(route=("google-ai-studio", "Google AI Studio"), reasoning_off=False, max_tokens=4096, price=(2e-6, 1.2e-5)),
}
# Competent-regime models for the counterfactual re-test (reasoning on, high effort via the `competent` condition).
STRONG = {
    "qwen/qwen3.5-397b-a17b": dict(route=("parasail/fp8", "Parasail"), reasoning_off=False, max_tokens=768, price=(5e-7, 3.6e-6)),  # DeepInfra returned 429 in smoke
}
# Ceiling models (2026-12-19): the newest open-weight releases, reasoning off like the six main models.
CEILING = {
    "deepseek/deepseek-v4.1-flash-1214": dict(route=("siliconflow/fp8", "SiliconFlow"), reasoning_off=True, max_tokens=768, price=(7e-8, 3e-7)),
    "qwen/qwen4-35b-a3b": dict(route=("coreweave/bf16", "CoreWeave"), reasoning_off=True, max_tokens=768, price=(6e-8, 3.6e-7)),
}
SPECS = {**MODELS, **EXTRA, **ANNOTATORS, **STRONG, **CEILING}
SMALL = [m for m in MODELS if m != "deepseek/deepseek-v3.2"]
EN = ["full-enum-none", "full-enum-consistency"]
# condition -> default split, models, configs, harness options, episode subset. Each writes its own runs/<condition>/.
CONDITIONS = {
    "main": dict(split="test", models=list(MODELS), configs=CONFIGS),
    "counterfactual": dict(split="counterfactual", models=list(MODELS), configs=EN),
    "order": dict(split="test", models=SMALL, configs=EN, opts={"order": True}),
    "think": dict(split="test", models=["qwen/qwen3.5-9b", "deepseek/deepseek-v3.2"], configs=EN, opts={"think": True}),
    # none is run in the same directory so judge-vs-none shares turn 1 exactly
    "judge": dict(split="test", models=SMALL, configs=["full-enum-none", "full-enum-judge"]),
    "scale": dict(split="test", models=list(EXTRA), configs=EN),
    "repeat": dict(split="test", models=list(MODELS), configs=["full-enum-none"], subset="reference"),
    # Does the decision track the evidence once the model is competent? Reasoning on, high effort. Gemini last (costly).
    "competent": dict(split="counterfactual", models=["deepseek/deepseek-v3.2", "openai/gpt-oss-120b",
                      "qwen/qwen3.5-397b-a17b", "google/gemini-3.1-pro-preview"], configs=EN,
                      opts={"think": True, "effort": "high"}),
    # Let code pick the record: the model sees only the latest matching record per cross-reference entry.
    "resolved": dict(split="test", models=list(MODELS), configs=RESOLVED),
    # Self-consistency abstention baseline: k samples per episode at temperature > 0, one row (see run_samples).
    # Real purchase-to-pay histories (BPI Challenge 2019). The cross-reference lists a stream only, so R=filtered
    # (which matches site/date/units) does not apply; full vs resolved, with and without the consistency check.
    "p2p": dict(split="p2p", models=list(MODELS), configs=[*EN, *RESOLVED]),
    # Dataset revisions after mentor feedback (2026-12-19). stress: archive size 4/8/12/24 and the two-record
    # (joint) rule on the test roots. p2p2: the p2p roots with a second real source (invoice verification log).
    "stress": dict(split="stress", models=list(MODELS), configs=[*EN, "resolved-enum-none"]),
    "p2p2": dict(split="p2p2", models=list(MODELS), configs=[*EN, *RESOLVED]),
    "ceiling-stress": dict(split="stress", models=[*CEILING, "openai/gpt-oss-120b"], configs=[*EN, "resolved-enum-none"]),
    # Explicit label definitions in the prompt (2026-12-19): does spelling out NEEDS_REVIEW remove the hold-instead-of-escalate error?
    "define": dict(split="test", models=[*MODELS, *CEILING, "openai/gpt-oss-120b"], configs=[*EN, *RESOLVED], opts={"define": True}),
    "define-p2p2": dict(split="p2p2", models=[*MODELS, *CEILING, "openai/gpt-oss-120b"], configs=[*EN, *RESOLVED], opts={"define": True}),
    "ceiling-test": dict(split="test", models=[*CEILING, "openai/gpt-oss-120b"], configs=[*EN, *RESOLVED]),
    "ceiling-p2p2": dict(split="p2p2", models=[*CEILING, "openai/gpt-oss-120b"], configs=[*EN, *RESOLVED]),
    "selfcons": dict(split="test", models=list(MODELS), configs=["full-enum-none"], opts={"samples": 5, "temperature": 0.7}),
}


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, cap, spent=0.0):
        self.cap, self.spent, self.lock = cap, spent, threading.Lock()

    def add(self, cost):
        with self.lock:
            self.spent += cost or 0

    def check(self):
        if self.spent >= self.cap:
            raise BudgetExceeded(f"spend cap ${self.cap:.2f} reached")


class Store:
    """Append-only JSONL per model; the latest row per (config, episode) wins."""

    def __init__(self, directory):
        self.dir, self.lock = Path(directory), threading.Lock()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.latest, self.spent = {}, 0.0
        for path in self.dir.glob("*.jsonl"):
            for line in path.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.latest[row["model"], row["config"], row["episode"]] = row
                    self.spent += row_cost(row, counted_only=True)

    def path(self, model):
        return self.dir / (model.replace("/", "__") + ".jsonl")

    def write(self, row):
        with self.lock, self.path(row["model"]).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")
            self.latest[row["model"], row["config"], row["episode"]] = row

    def done(self, model, config, episode):
        row = self.latest.get((model, config, episode))
        return row is not None and row["status"] == "complete"


def row_cost(row, counted_only=False):
    """Cost of a row's calls (turns and judge calls); counted_only skips turn 1 copies reused from another row."""
    calls = [row.get("turn1"), row.get("turn2"), *((row.get(k) or {}).get("judge") for k in ("check1", "check2")),
             *(row.get("samples") or [])]
    return sum((t.get("cost") or 0) for t in calls if t and not (counted_only and t.get("reused")))


def mock_chat(model, messages, enum, **opts):
    """Deterministic fake model: decision and citations are hashed from the conversation. No network."""
    seed = sha256(json.dumps([model, messages, sorted(opts.items())]).encode()).digest()
    if opts.get("judge"):
        prediction = {"verdict": "SUPPORTED" if seed[0] % 2 else "NOT_SUPPORTED"}
    else:
        ids = re.findall(r"^\[([^\]\n]+)\] ", messages[0]["content"], re.M)
        pool = ids if enum is not None else ids + ["not-a-visible-id"]
        prediction = {"decision": DECISIONS[seed[0] % 3], "clauses": ["SOURCE"],
                      "evidence": [ids[0], ids[1], pool[seed[1] % len(pool)]],
                      "missing": ["final_source_record"] if seed[2] % 4 == 0 else []}
    raw = json.dumps(prediction)
    row = {"model": model, "route": "mock", "status": "scored", "provider": "mock", "raw": raw,
           "prediction": prediction, "latency_ms": 1, "cost": 1e-5,
           "prompt_tokens": sum(len(m["content"]) for m in messages) // 4, "completion_tokens": len(raw) // 4}
    return {**row, "reasoning_tokens": 50} if opts.get("think") else row


def live_chat(key, budget, limits):
    def call(model, messages, enum, **opts):
        spec = SPECS[model]
        kw = dict(reasoning_off=spec["reasoning_off"], reasoning=spec.get("reasoning"), max_tokens=spec["max_tokens"])
        if opts.get("think"):
            kw.update(reasoning_off=False, reasoning={"enabled": True, "effort": opts.get("effort", "low")},
                      max_tokens=THINK_MAX_TOKENS)
        with limits[spec["route"][1]]:
            budget.check()
            row = chat(key, model, spec["route"], messages, enum=enum, order=opts.get("order", False),
                       judge=opts.get("judge", False), temperature=opts.get("temperature", 0), **kw)
        budget.add(row.get("cost"))
        return row
    return call


def run_check(v, bundle, gold, prediction, chat_fn):
    """-> {"passed", "feedback"[, "judge": call]}; {"status": s, "judge": call} if the judge call itself failed."""
    if v == "placebo":
        return {"passed": False, "feedback": PLACEBO}  # always triggers the second turn; carries no information
    if not well_formed(prediction):
        return {"passed": False, "feedback": INVALID_FAIL}
    if v == "judge":
        call = chat_fn(JUDGE_MODEL, [{"role": "user", "content": judge_prompt(bundle, prediction)}], None, judge=True)
        if call["status"] not in COMPLETE:
            return {"status": call["status"], "judge": call}
        ok = (call.get("prediction") or {}).get("verdict") == "SUPPORTED"  # an unparseable verdict fails closed
        return {"passed": ok, "feedback": "" if ok else JUDGE_FAIL, "judge": call}
    extra = {"rule": gold["rule"]} if v == "consistency" and gold.get("rule") else {}
    ok, feedback = VERIFIERS[v](bundle, gold["records"], gold["review_date"], prediction, **extra)
    return {"passed": ok, "feedback": feedback}


FORCED = {"decision": "NEEDS_REVIEW", "clauses": [], "evidence": [], "missing": []}  # the harness cites nothing


def run_samples(model, messages, enum, row, store, chat_fn, opts, dead):
    """Self-consistency: opts["samples"] calls on the same prompt, stored in one row as row["samples"]. turn1/final
    mirror sample 0 (marked reused so it is not paid twice), so the row also reads as an ordinary V=none row.
    Resumable per sample: a retry keeps the samples that completed and calls only the rest."""
    old = (store.latest.get((model, row["config"], row["episode"])) or {}).get("samples") or []
    samples = []
    for i in range(opts["samples"]):
        kept = old[i] if i < len(old) and old[i]["status"] in COMPLETE else None
        samples.append({**kept, "reused": True} if kept else chat_fn(model, messages, enum, **opts, sample=i))
        if samples[-1]["status"] not in COMPLETE:
            break
    last = samples[-1]["status"]
    row = {**row, "turn1": {**samples[0], "reused": True}, "samples": samples}
    if last not in COMPLETE:
        store.write({**row, "status": last})
        if last not in TRANSIENT:
            dead.add(model)
        return
    store.write({**row, "final": samples[0].get("prediction"), "status": "complete"})


def run_unit(model, case, gold, retrieval, citations, checks, store, chat_fn, split, dead=None, opts=None):
    """One (model, R, C, episode): a single turn 1 shared by all selected V arms (temperature 0 makes
    turn 1 identical across V, so V contrasts are paired exactly), then each arm's check and follow-up.
    opts: harness options passed to chat_fn (order, think); recorded in the row."""
    dead, opts = set() if dead is None else dead, opts or {}
    bundle = view(case, gold, retrieval)
    prompt = formatted_prompt(case, bundle, order=bool(opts.get("order")), define=bool(opts.get("define")))
    messages = [{"role": "user", "content": prompt}]
    enum = [doc["id"] for doc in bundle["documents"]] if citations == "enum" else None
    base = {"model": model, "split": split, "R": retrieval, "C": citations, "episode": case["episode"],
            "root": gold["root"], "arm": gold["arm"], **({"opts": opts} if opts else {})}
    pending = [v for v in checks if not store.done(model, f"{retrieval}-{citations}-{v}", case["episode"])]
    if not pending or model in dead:
        return
    if opts.get("samples"):  # self-consistency (main() guarantees the only arm is V=none)
        return run_samples(model, messages, enum, {**base, "config": f"{retrieval}-{citations}-none", "V": "none",
                           "check1": None, "turn2": None, "check2": None, "forced_abstain": False, "final": None},
                           store, chat_fn, opts, dead)
    prior = next((r["turn1"] for v in ALL_CHECKS if (r := store.latest.get((model, f"{retrieval}-{citations}-{v}", case["episode"])))
                  and r["turn1"]["status"] in COMPLETE), None)
    turn1 = {**prior, "reused": True} if prior else chat_fn(model, messages, enum, **opts)
    for v in pending:
        row = {**base, "config": f"{retrieval}-{citations}-{v}", "V": v, "turn1": turn1, "check1": None,
               "turn2": None, "check2": None, "forced_abstain": False, "final": None}
        turn1 = {**turn1, "reused": True}  # later arms share (and do not re-pay for) this turn 1
        if turn1["status"] not in COMPLETE:
            store.write({**row, "status": turn1["status"]})
            if turn1["status"] not in TRANSIENT:
                dead.add(model)  # e.g. 401/404: stop hammering a broken route
            continue
        final = turn1.get("prediction")
        if v != "none":
            row["check1"] = check = run_check(v, bundle, gold, final, chat_fn)
            if "status" in check:  # judge call failed: retry the slot later
                store.write({**row, "status": check["status"]})
                continue
            if not check["passed"]:
                follow_up = check["feedback"] if v == "placebo" else check["feedback"] + FOLLOW_UP
                messages2 = [*messages, {"role": "assistant", "content": turn1.get("raw") or "(no answer)"},
                             {"role": "user", "content": follow_up}]
                turn2 = chat_fn(model, messages2, enum, **opts)
                row["turn2"] = turn2
                if turn2["status"] not in COMPLETE:
                    store.write({**row, "status": turn2["status"]})
                    continue
                final = turn2.get("prediction")
                if v != "placebo":
                    row["check2"] = check2 = run_check(v, bundle, gold, final, chat_fn)
                    if "status" in check2:
                        store.write({**row, "status": check2["status"]})
                        continue
                    if not check2["passed"]:  # second failure: the harness escalates to a human
                        final, row["forced_abstain"] = dict(FORCED), True
        store.write({**row, "final": final, "status": "complete"})


def run_all(units, store, chat_fn, budget, workers=16, log=sys.stderr, dead=None):
    """units: list of dicts of run_unit kwargs. Stops cleanly when the spend cap is hit."""
    stop, count, lock = threading.Event(), [0], threading.Lock()
    dead = set() if dead is None else dead

    def work(unit):
        if stop.is_set():
            return
        try:
            run_unit(**unit, store=store, chat_fn=chat_fn, dead=dead)
        except BudgetExceeded as exc:
            if not stop.is_set():
                print(f"STOP: {exc}", file=log, flush=True)
            stop.set()
        with lock:
            count[0] += 1
            if count[0] % 25 == 0 or count[0] == len(units):
                print(f"{count[0]}/{len(units)} units, spent ${budget.spent:.4f}", file=log, flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(work, units))
    return stop.is_set()


def incomplete_units(units, store):
    return [u for u in units if any(not store.done(u["model"], f"{u['retrieval']}-{u['citations']}-{v}", u["case"]["episode"])
                                    for v in u["checks"])]


def write_meta(run_dir, **new):
    """runs/<name>/meta.json: the expected grid (union over invocations), so analysis can refuse missing cells."""
    path = Path(run_dir) / "meta.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    merged = {**old, **{k: v for k, v in new.items() if not isinstance(v, list)}}
    for k, v in new.items():
        if isinstance(v, list):
            merged[k] = sorted(set(old.get(k, [])) | set(v))
    path.write_text(json.dumps(merged, indent=1))


def load_split(split):
    if split == "pilot":
        from .pilot_adapter import episodes
    elif split in ("p2p", "p2p2"):
        from benchmark.p2p import episodes  # real-history splits; read the exported JSONL
    elif split == "stress":
        from benchmark.stress import episodes
    else:
        from benchmark.generate import episodes  # lazy: only dev/test need the benchmark
    return list(episodes(split))


def live_price(model, tag):
    try:
        with urlopen(f"https://openrouter.ai/api/v1/models/{model}/endpoints", timeout=20) as r:
            for e in json.load(r)["data"]["endpoints"]:
                if e["tag"] == tag:
                    return float(e["pricing"]["prompt"]), float(e["pricing"]["completion"]), "live"
    except Exception:
        pass
    return *SPECS[model]["price"], "embedded"


def estimate(cases, models, configs, out=sys.stdout, think=False, name="run", samples=1):
    """Call count and cost. Turn 1 is shared across V, so calls = units + follow-ups. Placebo always
    follows up; cite/consistency/judge follow up only on a failed check (expected 50%, bound 100%).
    The judge adds one short call per check. think assumes ~1500 completion tokens per turn (max 4096).
    samples: self-consistency draws per episode; every call is paid in full (no prompt-cache discount assumed)."""
    combos = sorted({tuple(c.split("-")[:2]) for c in configs})
    arms = {rc: [c.split("-")[2] for c in configs if c.startswith("-".join(rc) + "-")] for rc in combos}
    total = [0.0] * 4
    comp_tokens = (1500, THINK_MAX_TOKENS) if think else (60, 60)
    print(f"[{name}] {len(cases)} episodes x {len(configs)} configs; prompt ~chars/4 tokens, "
          f"{comp_tokens[0]} completion tokens/turn" + (f"; {samples} samples per episode" if samples > 1 else ""), file=out)
    jpin, jcomp, _ = live_price(JUDGE_MODEL, SPECS[JUDGE_MODEL]["route"][0]) if any(c.endswith("judge") for c in configs) else (0, 0, "")
    for model in models:
        pin, comp, source = live_price(model, SPECS[model]["route"][0])
        calls, cost = [0.0, 0.0], [0.0, 0.0]
        for r, c in combos:
            tokens = [len(formatted_prompt(case, view(case, gold, r))) / 4 for case, gold in cases]
            vs = arms[r, c]
            for k in (0, 1):  # 0 = expected, 1 = upper bound
                follow = sum(1.0 if v == "placebo" else (k or 0.5) for v in vs if v != "none")
                judged = sum(1 + (k or 0.5) for v in vs if v == "judge")  # judge on turn 1, and on turn 2 after a failure
                calls[k] += samples * len(cases) * (1 + follow + judged)
                cost[k] += samples * sum(t * pin + comp_tokens[k] * comp + follow * ((t + 120) * pin + comp_tokens[k] * comp)
                                         + judged * (1000 * jpin + 20 * jcomp) for t in tokens)
        print(f"{model:36s} units={len(cases)*len(combos):5d} calls~{calls[0]:7.0f} (max {calls[1]:7.0f})  "
              f"cost~${cost[0]:7.2f} (max ${cost[1]:7.2f})  prices:{source}", file=out)
        total = [t + x for t, x in zip(total, (calls[0], calls[1], cost[0], cost[1]))]
    print(f"{'TOTAL':36s} {'':11s} calls~{total[0]:7.0f} (max {total[1]:7.0f})  cost~${total[2]:7.2f} (max ${total[3]:7.2f})", file=out)
    print(f"ESTIMATE {name} {total[0]:.0f} {total[1]:.0f} {total[2]:.4f} {total[3]:.4f}", file=out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--condition", choices=tuple(CONDITIONS), default="main",
                   help="preset of models, configs, harness options and run directory (default main)")
    p.add_argument("--split", choices=("dev", "test", "pilot", "counterfactual", "p2p", "p2p2", "stress"), help="default: the condition's split")
    p.add_argument("--run-name", help="default: the condition name (+ -dryrun with --dry-run)")
    p.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    p.add_argument("--models", help="comma-separated model IDs (default: the condition's models)")
    p.add_argument("--configs", help="comma-separated names or globs, e.g. 'full-*-none,*-enum-consistency'")
    p.add_argument("--limit", type=int, help="first N episodes only")
    p.add_argument("--per-provider", type=int, default=4, help="max in-flight requests per provider")
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--cap", type=float, default=60.0, help="global spend cap in USD")
    p.add_argument("--max-rounds", type=int, default=5, help="extra passes over incomplete slots after the main pass")
    p.add_argument("--retry-sleep", type=float, default=30.0, help="seconds between retry rounds")
    p.add_argument("--dry-run", action="store_true", help="mock model, no network")
    p.add_argument("--estimate", action="store_true", help="print call count and cost estimate, then exit")
    p.add_argument("--annotate", action="store_true", help="annotator models, R=full C=enum V=none -> runs/annotators/")
    p.add_argument("--episodes-file", type=Path, help="episode IDs, one per line (annotate; also filters other runs)")
    a = p.parse_args(argv)

    cond = CONDITIONS[a.condition]
    split = a.split or cond["split"]
    opts = cond.get("opts", {})
    models = a.models.split(",") if a.models else (list(ANNOTATORS) if a.annotate else cond["models"])
    if bad := [m for m in models if m not in SPECS]:
        p.error(f"unknown models: {bad}")
    patterns = ["full-enum-none"] if a.annotate else (a.configs.split(",") if a.configs else cond["configs"])
    pool = ALL_CONFIGS + [c for c in cond["configs"] if c not in ALL_CONFIGS]  # resolved-*: only in its own condition
    configs = [c for c in pool if any(fnmatch(c, pat) for pat in patterns)]
    if not configs:
        p.error("no configuration matches --configs")
    if opts.get("samples") and any(not c.endswith("-none") for c in configs):
        p.error("a sampled (self-consistency) condition only runs V=none configs")
    cases = load_split(split)
    if cond.get("subset") and not a.annotate:  # repeat: one episode per root (the reference arm)
        cases = [x for x in cases if x[1]["arm"] == cond["subset"]]
    if a.episodes_file:
        wanted = {line.strip() for line in a.episodes_file.read_text().splitlines() if line.strip()}
        cases = [x for x in cases if x[0]["episode"] in wanted]
    if a.limit:
        cases = cases[:a.limit]
    name = "annotators" if a.annotate else (a.run_name or a.condition + ("-dryrun" if a.dry_run else ""))
    if a.estimate:
        estimate(cases, models, configs, think=bool(opts.get("think")), name=name, samples=opts.get("samples", 1))
        return
    store = Store(a.runs_dir / name)
    budget = Budget(a.cap, store.spent)
    if a.dry_run:
        def chat_fn(model, messages, enum, **kw):
            budget.check()
            row = mock_chat(model, messages, enum, **kw)
            budget.add(row["cost"])
            return row
    else:
        key = api_key()
        if not key:
            raise SystemExit("Set OPENROUTER_API_KEY (use --dry-run for the mock model)")
        limits = {spec["route"][1]: threading.BoundedSemaphore(a.per_provider) for spec in SPECS.values()}
        chat_fn = live_chat(key, budget, limits)
    combos = sorted({tuple(c.split("-")[:2]) for c in configs})
    units = [dict(model=m, case=case, gold=gold, retrieval=r, citations=c, split=split, opts=opts,
                  checks=[x.split("-")[2] for x in configs if x.startswith(f"{r}-{c}-")])
             for case, gold in cases for m in models for r, c in combos]
    write_meta(a.runs_dir / name, condition=a.condition, split=split, models=models, configs=configs,
               episodes=[case["episode"] for case, _ in cases], opts=opts)
    print(f"{name}: {len(units)} units, spent so far ${budget.spent:.4f}, cap ${a.cap:.2f}", file=sys.stderr)
    dead = set()
    stopped = run_all(units, store, chat_fn, budget, a.workers, dead=dead)
    for rnd in range(1, a.max_rounds + 1):  # transient failures (429/5xx/malformed body) are retried until none remain
        left = incomplete_units(units, store)
        if not left or stopped:
            break
        print(f"retry round {rnd}: {len(left)} units incomplete", file=sys.stderr, flush=True)
        time.sleep(a.retry_sleep)
        stopped = run_all(left, store, chat_fn, budget, a.workers, dead=dead)
    left = sum(not store.done(u["model"], f"{u['retrieval']}-{u['citations']}-{v}", u["case"]["episode"])
               for u in units for v in u["checks"])
    print(f"finished{' (stopped at spend cap)' if stopped else ''}: {left} slots incomplete, spent ${budget.spent:.4f}", file=sys.stderr)
    if left:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
