"""Run matched, independent shifts for small open-weight invoice models."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from getpass import getpass
import json
import os
from pathlib import Path
import re
import sys
import time

from invoice_evidence_cases import FAMILIES
from invoice_evidence_eval import DATE, LIMIT, TOKEN, answer, evidence_available, lexical, request_prediction
from invoice_exception_eval import grade, score, summarize
from invoice_shift_cases import ARMS, episodes


MODELS = {
    "qwen/qwen3.5-9b": ("deepinfra/bf16", "DeepInfra"),
    "google/gemma-3-12b-it": ("deepinfra/bf16", "DeepInfra"),
    "meta-llama/llama-3.1-8b-instruct": ("coreweave/bf16", "CoreWeave"),
}
ATTRIBUTES = re.compile(r"site (FC-\d+); service date (\d{4}-\d{2}-\d{2}); (\d+) units")
STREAM = re.compile(r"\bstream (ST-\d+)\b")
FILED = re.compile(r"\bfiled (\d{4}-\d{2}-\d{2})", re.I)
PLANNED = 108
MAX_ATTEMPTS = 150
MAX_COMPLETION = 768
COMPLETE = {"scored", "invalid_output"}
TRANSIENT = {"http_429", "http_502", "http_503", "http_504", "TimeoutError", "URLError", "transport_error"}


def matches(case, line, *, fallback, attributes_only=False):
    cutoff = DATE.search(case["question"]).group()
    stream = None if attributes_only else STREAM.search(line)
    attrs = ATTRIBUTES.search(line).groups()
    eligible = []
    for doc in case["archive"]:
        text = doc["text"]
        date = FILED.search(text).group(1)
        same = stream.group(1) in TOKEN.findall(text) if stream else fallback and ATTRIBUTES.search(text).groups() == attrs
        if same and date <= cutoff:
            eligible.append((date, doc["id"], doc))
    return [doc for _, _, doc in sorted(eligible, reverse=True)]


def view(case, name):
    if name == "archive":
        selected = case["archive"]
    elif name == "bm25":
        selected = lexical(case)
    else:
        lines = case["start"][1]["text"].splitlines()[1:]
        selected = [doc for line in lines for doc in matches(
            case, line, fallback=name in {"composite", "attributes"}, attributes_only=name == "attributes"
        )[:2]]
        if len(selected) > LIMIT:
            raise ValueError("Retrieval budget exceeded")
        if name == "attributes":
            # Keep the original archive order so the prompt only removes records.
            retained = {doc["id"] for doc in selected}
            selected = [doc for doc in case["archive"] if doc["id"] in retained]
    return {"episode": case["episode"], "documents": [*case["start"], *selected]}


def formatted_prompt(case, context="archive"):
    docs = view(case, context)["documents"]
    archive = "\n\n".join(f"[{doc['id']}] {doc['text']}" for doc in docs)
    return (
        "Resolve the invoice exception from the records below. Return JSON with decision, clauses, evidence and missing. "
        "Decisions are CLEAR, HOLD or NEEDS_REVIEW. Cite the active clause and exactly three records: the policy, the archive cross-reference and the controlling entry. "
        "Use the bare values inside brackets as evidence strings, with no brackets or prefix. "
        'Use missing=["final_source_record"] when the controlling entry lacks the required final evidence. Otherwise use missing=[].\n\n'
        f"Request: {case['question']}\n\n{archive}"
    )


def rule_decision(case, info, *, known_policy):
    if known_policy:
        title, phrases = info["source"], info["wording"]
    else:
        policy = case["start"][0]["text"]
        selected = next(((title, words) for modes in FAMILIES.values() for title, text, words in modes if text in policy), None)
        if selected is None:
            return None
        title, phrases = selected
    line = next(line for line in case["start"][1]["text"].splitlines()[1:] if line.startswith(f"{title}:"))
    doc = matches(case, line, fallback=True)[0]
    decision = next(label for label, phrase in phrases.items() if phrase in doc["text"])
    return answer(case, doc, decision)


def comparison(cases, predictions, context="archive"):
    records = score([(view(case, context), gold, None) for case, gold, _ in cases], predictions)["episodes"]
    indexed = {row["episode"]: row for row in predictions}
    gold_by_episode = {gold["episode"]: gold for _, gold, _ in cases}
    by_arm = {}
    grounded = {}
    for arm in ARMS:
        rows = [row for row in records if row["arm"] == arm]
        by_arm[arm] = {k: v for k, v in summarize(rows).items() if not k.startswith("pairs_")}
        grounded[arm] = {row["root"]: row["grounded_correct"] for row in rows}
        decisive = both = 0
        for row in rows:
            prediction = indexed.get(row["episode"], {})
            citations = prediction.get("evidence")
            target = gold_by_episode[row["episode"]]["proofs"][0]["evidence"][-1]
            found = isinstance(citations, list) and target in citations
            decisive += found
            both += found and row["action_correct"]
        by_arm[arm].update(decisive_cited=decisive, correct_action_and_decisive_cited=both)
    paired = {}
    for arm in ARMS[1:]:
        paired[arm] = {
            "lost_grounded_vs_reference": sum(grounded["reference"][root] and not value for root, value in grounded[arm].items()),
            "gained_grounded_vs_reference": sum(value and not grounded["reference"][root] for root, value in grounded[arm].items()),
        }
    return {"by_arm": by_arm, "matched_effects": paired,
            "all_three_grounded": sum(all(grounded[arm][root] for arm in ARMS) for root in grounded["reference"])}


def offline(cases):
    retrieval = {name: {arm: sum(evidence_available(view(case, name), gold) for case, gold, _ in cases if gold["arm"] == arm)
                        for arm in ARMS} for name in ("exact", "composite", "bm25")}
    rules = {}
    for name, known in (("literal_policy", False), ("known_policy_reference", True)):
        predictions = [p for case, _, info in cases if (p := rule_decision(case, info, known_policy=known)) is not None]
        rules[name] = comparison(cases, predictions)
    return {"retrieval_coverage_at_four": retrieval, "rules": rules}


def citation_diagnostic(cases, predictions, context="archive"):
    """Attribute exact IDs and unambiguous excerpts without changing the main score."""
    indexed = {row["episode"]: row for row in predictions}
    result = {arm: Counter(answered=0, correct_action_and_source=0, decisive_source=0) for arm in ARMS}
    for case, gold, _ in cases:
        prediction = indexed.get(case["episode"])
        if prediction is None:
            continue
        counts = result[gold["arm"]]
        counts["answered"] += 1
        citations = prediction.get("evidence")
        if not isinstance(citations, list):
            continue
        documents = {row["id"]: row["text"].casefold() for row in view(case, context)["documents"]}
        recovered = set()
        for citation in citations:
            if not isinstance(citation, str):
                continue
            citation = citation.strip().strip("[]").removeprefix("ID ").strip().casefold()
            if citation in documents:
                recovered.add(citation)
            elif len(citation) >= 24:
                candidates = {ref for ref, body in documents.items() if citation in body}
                if len(candidates) == 1:
                    recovered.update(candidates)
        found = gold["proofs"][0]["evidence"][-1] in recovered
        counts["decisive_source"] += found
        counts["correct_action_and_source"] += found and prediction["decision"] == gold["decision"]
    return result


def report(cases, attempts, context="archive"):
    slots = {(row["model"], row["episode"]): row for row in attempts}
    models = {}
    for model in MODELS:
        observed = [row for (m, _), row in slots.items() if m == model]
        predictions = [{"episode": row["episode"], **row["prediction"]} for row in observed if row["status"] == "scored"]
        statuses = dict(Counter(row["status"] for row in observed))
        models[model] = {"slot_statuses": statuses, "providers": sorted({row["provider"] for row in observed if row.get("provider")}),
                         "cost_usd": round(sum(row.get("cost") or 0 for row in attempts if row["model"] == model), 8),
                         "posthoc_citation_diagnostic": citation_diagnostic(cases, predictions, context),
                         **comparison(cases, predictions, context)}
    return {"planned_slots": PLANNED, "attempts": len(attempts), "attempt_statuses": dict(Counter(r["status"] for r in attempts)),
            "cost_usd": round(sum(r.get("cost") or 0 for r in attempts), 8), "models": models, **offline(cases)}


def paired_contexts(cases, before_attempts, after_attempts, before_context="archive", *, include_counts=False):
    """Count within-model, within-episode changes in action and evidence grade."""
    slots = [{(row["model"], row["episode"]): row for row in attempts}
             for attempts in (before_attempts, after_attempts)]
    metrics = ("action_correct", "grounded_correct", "false_clear")
    result = {}
    for model in MODELS:
        by_arm = {arm: {"completed_pairs": 0, **{metric: {"fixed": 0, "lost": 0} for metric in metrics}}
                  for arm in ARMS}
        if include_counts:
            for arm in by_arm.values():
                arm.update(action_changes=0, before=dict.fromkeys(metrics, 0), after=dict.fromkeys(metrics, 0))
        for case, gold, _ in cases:
            before_row, after_row = [rows.get((model, case["episode"]), {}) for rows in slots]
            if before_row.get("status") not in COMPLETE or after_row.get("status") not in COMPLETE:
                continue
            arm = by_arm[gold["arm"]]
            arm["completed_pairs"] += 1
            before = grade(view(case, before_context), gold, before_row.get("prediction", {}))
            after = grade(view(case, "attributes"), gold, after_row.get("prediction", {}))
            if include_counts:
                arm["action_changes"] += before["decision"] != after["decision"]
            for metric in metrics:
                if include_counts:
                    arm["before"][metric] += before[metric]
                    arm["after"][metric] += after[metric]
                if before[metric] != after[metric]:
                    improved = before[metric] if metric == "false_clear" else after[metric]
                    arm[metric]["fixed" if improved else "lost"] += 1
        result[model] = by_arm
    return result


def run(cases, key, path, attempts, context="archive", *, citation_choices=False, routes=None):
    if len(cases) * len(MODELS) != PLANNED or any(len(formatted_prompt(case, context).encode()) > 4600 for case, _, _ in cases):
        raise ValueError("Frozen request limits changed")
    if context == "attributes" and not all(
        len(bundle["documents"]) == LIMIT + 2 and evidence_available(bundle, gold)
        for case, gold, _ in cases for bundle in [view(case, context)]
    ):
        raise ValueError("A filtered case is missing its four records or decisive evidence")
    slots = {(r["model"], r["episode"]): r for r in attempts}
    routes = MODELS if routes is None else routes
    eligible = set(routes)
    next_start = 0.0
    providers = {}

    def call(model, case):
        metadata = {"episode": case["episode"], "context": context}
        citation_ids = None
        if citation_choices:
            citation_ids = [doc["id"] for doc in view(case, context)["documents"]]
            metadata["citation_choices"] = True
        return request_prediction(key, model, routes[model], metadata, formatted_prompt(case, context),
                                  disable_reasoning=model.startswith("qwen/"), max_tokens=MAX_COMPLETION,
                                  citation_ids=citation_ids)

    def pending_work(retries):
        return [(model, case) for case, _, _ in sorted(cases, key=lambda x: x[0]["episode"])
                for model in routes if model in eligible and (
                    (model, case["episode"]) not in slots or
                    (retries and slots[model, case["episode"]]["status"] in TRANSIENT)
                )]

    with path.open("a", encoding="utf-8") as trace, ThreadPoolExecutor(max_workers=3) as pool:
        def save(row):
            attempts.append(row)
            slots[row["model"], row["episode"]] = row
            trace.write(json.dumps(row, separators=(",", ":")) + "\n")
            trace.flush()
            if len(attempts) % 12 == 0:
                print(f"{len(attempts)} API attempts; {sum(r['status'] in COMPLETE for r in slots.values())} completed slots", file=sys.stderr, flush=True)

        for model in routes:
            if not any(m == model for m, _ in slots):
                row = call(model, cases[0][0])
                save(row)
                print(f"{model}: {row['status']}", file=sys.stderr, flush=True)
                if row["status"] not in COMPLETE | TRANSIENT:
                    eligible.discard(model)
        for retries in (False, True):
            queue = pending_work(retries)
            if retries and queue:
                print(f"Retrying up to {min(len(queue), MAX_ATTEMPTS-len(attempts))} unavailable slots", file=sys.stderr, flush=True)
                time.sleep(32)
            waiting = set()
            for model, case in queue:
                if len(attempts) + len(waiting) >= MAX_ATTEMPTS:
                    break
                if len(waiting) >= 3:
                    finished, waiting = wait(waiting, return_when=FIRST_COMPLETED)
                    for job in finished:
                        save(job.result())
                provider = routes[model][1]
                time.sleep(max(0, max(next_start, providers.get(provider, 0)) - time.monotonic()))
                now = time.monotonic()
                next_start = now + 2.4
                providers[provider] = now + 3.6
                waiting.add(pool.submit(call, model, case))
            for job in waiting:
                save(job.result())
    return attempts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("offline", "models", "replay"))
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--context", choices=("archive", "attributes"), default="archive")
    parser.add_argument("--archive-trace", type=Path, help="Compare a filtered trace against the full archive")
    parser.add_argument("--citation-choices", action="store_true", help="Restrict citations to the six visible document IDs")
    parser.add_argument("--unrestricted-trace", type=Path, action="append", help="Compare choices with same-provider unrestricted citations")
    parser.add_argument("--model", choices=tuple(MODELS), action="append", help="Limit live requests to this model")
    parser.add_argument("--qwen-primeintellect", action="store_true", help="Pin Qwen to PrimeIntellect BF16")
    args = parser.parse_args()
    if args.archive_trace and args.context != "attributes":
        parser.error("--archive-trace requires --context attributes")
    if args.citation_choices and args.context != "attributes":
        parser.error("--citation-choices requires --context attributes")
    if args.unrestricted_trace and not args.citation_choices:
        parser.error("--unrestricted-trace requires --citation-choices")
    cases = list(episodes())
    if args.mode == "offline":
        result = offline(cases)
    else:
        if args.trace is None:
            parser.error("models and replay require --trace")
        attempts = [json.loads(line) for line in args.trace.read_text().splitlines() if line.strip()] if args.trace.exists() else []
        if any(row.get("context", "archive") != args.context or row.get("citation_choices", False) != args.citation_choices
               for row in attempts):
            parser.error("The trace contains a different experiment configuration")
        if args.mode == "models":
            routes = {model: MODELS[model] for model in (args.model or MODELS)}
            if args.qwen_primeintellect and "qwen/qwen3.5-9b" in routes:
                routes["qwen/qwen3.5-9b"] = ("primeintellect/bf16", "PrimeIntellect")
            if any(row["model"] in routes and row.get("route") != routes[row["model"]][0] for row in attempts):
                parser.error("An existing response uses a different provider route")
            key = os.environ.get("OPENROUTER_API_KEY") or getpass("OpenRouter API key: ")
            if not key:
                raise SystemExit("An OpenRouter API key is required")
            attempts = run(cases, key, args.trace, attempts, args.context,
                           citation_choices=args.citation_choices, routes=routes)
        result = report(cases, attempts, args.context)
        if args.archive_trace:
            reference = [json.loads(line) for line in args.archive_trace.read_text().splitlines() if line.strip()]
            if any(row.get("context", "archive") != "archive" for row in reference):
                parser.error("The archive trace contains filtered responses")
            result["archive_models"] = report(cases, reference)["models"]
            result["paired_contexts"] = paired_contexts(cases, reference, attempts)
        if args.unrestricted_trace:
            reference = [json.loads(line) for path in args.unrestricted_trace for line in path.read_text().splitlines() if line.strip()]
            if any(row.get("context") != "attributes" or row.get("citation_choices", False) for row in reference):
                parser.error("The reference trace must use four records and unrestricted citations")
            active_routes = {(row["model"], row["route"]) for row in attempts if row["status"] in COMPLETE}
            if len(active_routes) != len({model for model, _ in active_routes}):
                parser.error("The treatment trace has responses from multiple routes for a model")
            reference = [row for row in reference if (row["model"], row["route"]) in active_routes]
            result["unrestricted_models"] = report(cases, reference, "attributes")["models"]
            result["paired_citations"] = paired_contexts(cases, reference, attempts, before_context="attributes", include_counts=True)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
