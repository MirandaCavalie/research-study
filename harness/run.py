"""Factorial experiment runner: model x (R, C, V) x episode, resumable, rate-limited, spend-capped.

  python3 -m harness.run --split pilot --dry-run --limit 5
  python3 -m harness.run --split test --estimate
  python3 -m harness.run --split test --run-name main
  python3 -m harness.run --annotate --split test --episodes-file ids.txt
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
from urllib.request import urlopen

from .openrouter import COMPLETE, DECISIONS, TRANSIENT, api_key, chat
from .verifiers import VERIFIERS
from .view import FOLLOW_UP, formatted_prompt, view

ROOT = Path(__file__).resolve().parent.parent
RETRIEVAL, CITATIONS, CHECKS = ("full", "filtered"), ("free", "enum"), ("none", "placebo", "cite", "consistency")
CONFIGS = [f"{r}-{c}-{v}" for r in RETRIEVAL for c in CITATIONS for v in CHECKS]
# route = (OpenRouter provider tag, provider name reported in responses); price = USD per (prompt, completion) token.
MODELS = {
    "qwen/qwen3.5-9b": dict(route=("primeintellect/bf16", "PrimeIntellect"), reasoning_off=True, max_tokens=768, price=(8.5e-8, 1.25e-7)),
    "google/gemma-3-12b-it": dict(route=("deepinfra/bf16", "DeepInfra"), reasoning_off=False, max_tokens=768, price=(5e-8, 1.5e-7)),
    "meta-llama/llama-3.1-8b-instruct": dict(route=("coreweave/bf16", "CoreWeave"), reasoning_off=False, max_tokens=768, price=(2.2e-7, 2.2e-7)),
    "microsoft/phi-4": dict(route=("deepinfra/bf16", "DeepInfra"), reasoning_off=False, max_tokens=768, price=(7e-8, 1.4e-7)),
    "mistralai/mistral-small-3.2-24b-instruct": dict(route=("parasail/bf16", "Parasail"), reasoning_off=False, max_tokens=768, price=(9e-8, 3e-7)),
    "deepseek/deepseek-v3.2": dict(route=("siliconflow/fp8", "SiliconFlow"), reasoning_off=True, max_tokens=768, price=(2.59e-7, 8e-7)),
}
# Annotators keep their default reasoning (Gemini Pro cannot disable it), so they get a larger token budget.
ANNOTATORS = {
    "anthropic/claude-sonnet-4.6": dict(route=("anthropic", "Anthropic"), reasoning_off=False, max_tokens=1024, price=(3e-6, 1.5e-5)),
    "google/gemini-3.1-pro-preview": dict(route=("google-ai-studio", "Google AI Studio"), reasoning_off=False, max_tokens=4096, price=(2e-6, 1.2e-5)),
}
SPECS = {**MODELS, **ANNOTATORS}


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
    """Cost of a row's turns; counted_only skips turn 1 copies reused from another row (already paid)."""
    turns = [row.get("turn1"), row.get("turn2")]
    return sum((t.get("cost") or 0) for t in turns if t and not (counted_only and t.get("reused")))


def mock_chat(model, messages, enum):
    """Deterministic fake model: decision and citations are hashed from the conversation. No network."""
    seed = sha256(json.dumps([model, messages]).encode()).digest()
    ids = re.findall(r"^\[([^\]\n]+)\] ", messages[0]["content"], re.M)
    pool = ids if enum is not None else ids + ["not-a-visible-id"]
    prediction = {"decision": DECISIONS[seed[0] % 3], "clauses": ["SOURCE"],
                  "evidence": [ids[0], ids[1], pool[seed[1] % len(pool)]],
                  "missing": ["final_source_record"] if seed[2] % 4 == 0 else []}
    raw = json.dumps(prediction)
    return {"model": model, "route": "mock", "status": "scored", "provider": "mock", "raw": raw,
            "prediction": prediction, "latency_ms": 1, "cost": 1e-5,
            "prompt_tokens": sum(len(m["content"]) for m in messages) // 4, "completion_tokens": len(raw) // 4}


def live_chat(key, budget, limits):
    def call(model, messages, enum):
        spec = SPECS[model]
        with limits[spec["route"][1]]:
            budget.check()
            row = chat(key, model, spec["route"], messages, enum=enum, reasoning_off=spec["reasoning_off"],
                       max_tokens=spec["max_tokens"])
        budget.add(row.get("cost"))
        return row
    return call


def run_unit(model, case, gold, retrieval, citations, checks, store, chat_fn, split, dead=None):
    """One (model, R, C, episode): a single turn 1 shared by all selected V arms (temperature 0 makes
    turn 1 identical across V, so V contrasts are paired exactly), then each arm's check and follow-up."""
    dead = set() if dead is None else dead
    bundle = view(case, gold, retrieval)
    prompt = formatted_prompt(case, bundle)
    messages = [{"role": "user", "content": prompt}]
    enum = [doc["id"] for doc in bundle["documents"]] if citations == "enum" else None
    base = {"model": model, "split": split, "R": retrieval, "C": citations, "episode": case["episode"],
            "root": gold["root"], "arm": gold["arm"]}
    pending = [v for v in checks if not store.done(model, f"{retrieval}-{citations}-{v}", case["episode"])]
    if not pending or model in dead:
        return
    prior = next((r["turn1"] for v in CHECKS if (r := store.latest.get((model, f"{retrieval}-{citations}-{v}", case["episode"])))
                  and r["turn1"]["status"] in COMPLETE), None)
    turn1 = {**prior, "reused": True} if prior else chat_fn(model, messages, enum)
    for v in pending:
        row = {**base, "config": f"{retrieval}-{citations}-{v}", "V": v, "turn1": turn1, "check1": None,
               "turn2": None, "check2": None, "forced_abstain": False, "final": None}
        turn1 = {**turn1, "reused": True}  # later arms share (and do not re-pay for) this turn 1
        if turn1["status"] not in COMPLETE:
            store.write({**row, "status": turn1["status"]})
            if turn1["status"] not in TRANSIENT:
                dead.add(model)  # e.g. 401/404: stop hammering a broken route
            continue
        final, check = turn1.get("prediction"), VERIFIERS.get(v)
        if check:
            ok, feedback = check(bundle, gold["records"], gold["review_date"], final)
            row["check1"] = {"passed": ok, "feedback": feedback}
            if not ok:
                follow_up = feedback if v == "placebo" else feedback + FOLLOW_UP
                messages2 = [*messages, {"role": "assistant", "content": turn1.get("raw") or "(no answer)"},
                             {"role": "user", "content": follow_up}]
                turn2 = chat_fn(model, messages2, enum)
                row["turn2"] = turn2
                if turn2["status"] not in COMPLETE:
                    store.write({**row, "status": turn2["status"]})
                    continue
                final = turn2.get("prediction")
                if v != "placebo":
                    ok2, feedback2 = check(bundle, gold["records"], gold["review_date"], final)
                    row["check2"] = {"passed": ok2, "feedback": feedback2}
                    if not ok2:  # second failure: the harness escalates to a human
                        final = {"clauses": [], "evidence": [], "missing": [], **(final or {}), "decision": "NEEDS_REVIEW"}
                        row["forced_abstain"] = True
        store.write({**row, "final": final, "status": "complete"})


def run_all(units, store, chat_fn, budget, workers=16, log=sys.stderr):
    """units: list of dicts of run_unit kwargs. Stops cleanly when the spend cap is hit."""
    stop, dead, count, lock = threading.Event(), set(), [0], threading.Lock()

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


def load_split(split):
    if split == "pilot":
        from .pilot_adapter import episodes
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


def estimate(cases, models, configs, out=sys.stdout):
    """Call count and cost. Turn 1 is shared across V, so calls = units + follow-ups. Placebo always
    follows up; cite/consistency follow up only on a failed check (expected 50%, bound 100%)."""
    combos = sorted({tuple(c.split("-")[:2]) for c in configs})
    arms = {rc: [c.split("-")[2] for c in configs if c.startswith("-".join(rc) + "-")] for rc in combos}
    total = [0.0] * 4
    print(f"{len(cases)} episodes x {len(configs)} configs; prompt ~chars/4 tokens, 60 completion tokens/turn", file=out)
    for model in models:
        pin, comp, source = live_price(model, SPECS[model]["route"][0])
        calls = [0.0, 0.0]
        cost = [0.0, 0.0]
        for r, c in combos:
            tokens = [len(formatted_prompt(case, view(case, gold, r))) / 4 for case, gold in cases]
            vs = arms[r, c]
            for lo_hi in (0, 1):
                follow = sum(1.0 if v == "placebo" else (lo_hi or 0.5) for v in vs if v != "none")
                calls[lo_hi] += len(cases) * (1 + follow)
                cost[lo_hi] += sum(t * pin + 60 * comp + follow * ((t + 120) * pin + 60 * comp) for t in tokens)
        print(f"{model:36s} units={len(cases)*len(combos):5d} calls~{calls[0]:7.0f} (max {calls[1]:7.0f})  "
              f"cost~${cost[0]:7.2f} (max ${cost[1]:7.2f})  prices:{source}", file=out)
        total = [t + x for t, x in zip(total, (calls[0], calls[1], cost[0], cost[1]))]
    print(f"{'TOTAL':36s} {'':11s} calls~{total[0]:7.0f} (max {total[1]:7.0f})  cost~${total[2]:7.2f} (max ${total[3]:7.2f})", file=out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", choices=("dev", "test", "pilot"), required=True)
    p.add_argument("--run-name")
    p.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    p.add_argument("--models", help="comma-separated model IDs (default: the 4 main models)")
    p.add_argument("--configs", help="comma-separated names or globs, e.g. 'full-*-none,*-enum-consistency'")
    p.add_argument("--limit", type=int, help="first N episodes only")
    p.add_argument("--per-provider", type=int, default=4, help="max in-flight requests per provider")
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--cap", type=float, default=60.0, help="global spend cap in USD")
    p.add_argument("--dry-run", action="store_true", help="mock model, no network")
    p.add_argument("--estimate", action="store_true", help="print call count and cost estimate, then exit")
    p.add_argument("--annotate", action="store_true", help="annotator models, R=full C=free V=none -> runs/annotators/")
    p.add_argument("--episodes-file", type=Path, help="episode IDs, one per line (annotate; also filters other runs)")
    a = p.parse_args(argv)

    pool = ANNOTATORS if a.annotate else MODELS
    models = a.models.split(",") if a.models else list(pool)
    if bad := [m for m in models if m not in SPECS]:
        p.error(f"unknown models: {bad}")
    patterns = ["full-free-none"] if a.annotate else (a.configs.split(",") if a.configs else ["*"])
    configs = [c for c in CONFIGS if any(fnmatch(c, pat) for pat in patterns)]
    if not configs:
        p.error("no configuration matches --configs")
    cases = load_split(a.split)
    if a.episodes_file:
        wanted = {line.strip() for line in a.episodes_file.read_text().splitlines() if line.strip()}
        cases = [x for x in cases if x[0]["episode"] in wanted]
    if a.limit:
        cases = cases[:a.limit]
    if a.estimate:
        estimate(cases, models, configs)
        return
    name = "annotators" if a.annotate else (a.run_name or a.split + ("-dryrun" if a.dry_run else ""))
    store = Store(a.runs_dir / name)
    budget = Budget(a.cap, store.spent)
    if a.dry_run:
        def chat_fn(model, messages, enum):
            budget.check()
            row = mock_chat(model, messages, enum)
            budget.add(row["cost"])
            return row
    else:
        key = api_key()
        if not key:
            raise SystemExit("Set OPENROUTER_API_KEY (use --dry-run for the mock model)")
        limits = {SPECS[m]["route"][1]: threading.BoundedSemaphore(a.per_provider) for m in models}
        chat_fn = live_chat(key, budget, limits)
    combos = sorted({tuple(c.split("-")[:2]) for c in configs})
    units = [dict(model=m, case=case, gold=gold, retrieval=r, citations=c, split=a.split,
                  checks=[x.split("-")[2] for x in configs if x.startswith(f"{r}-{c}-")])
             for case, gold in cases for m in models for r, c in combos]
    print(f"{name}: {len(units)} units, spent so far ${budget.spent:.4f}, cap ${a.cap:.2f}", file=sys.stderr)
    stopped = run_all(units, store, chat_fn, budget, a.workers)
    left = sum(not store.done(u["model"], f"{u['retrieval']}-{u['citations']}-{v}", u["case"]["episode"])
               for u in units for v in u["checks"])
    print(f"finished{' (stopped at spend cap)' if stopped else ''}: {left} slots incomplete, spent ${budget.spent:.4f}", file=sys.stderr)


if __name__ == "__main__":
    main()
