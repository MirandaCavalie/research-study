"""Evaluate source retrieval and decisions on paired invoice policy shifts."""

import argparse
from collections import Counter
from copy import deepcopy
from getpass import getpass
from http.client import HTTPException
import json
from math import log
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from invoice_evidence_cases import CLAUSE, FAMILIES, episodes
from invoice_exception_eval import DECISIONS, score


MODELS = {
    "qwen/qwen3.5-9b": ("deepinfra/bf16", "DeepInfra"),
    "anthropic/claude-sonnet-4.6": ("anthropic", "Anthropic"),
}
VIEWS = ("archive", "linked")
LIMIT = 4
MAX_REQUESTS = 96
MIN_START_INTERVAL = 3.5
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
STREAMS = re.compile(r"evidence stream is ([A-Z0-9-]+)\.")
TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.I)
FIELDS = ("decision", "clauses", "evidence", "missing")
RESPONSE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {"name": "invoice_evidence_decision", "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": list(FIELDS),
        "properties": {"decision": {"type": "string", "enum": list(DECISIONS)},
                       **{name: {"type": "array", "items": {"type": "string"}} for name in FIELDS[1:]}},
    }},
}


def lexical(case):
    """BM25 over the question, policy, and cross-reference under the same document cap."""
    words = {word.lower() for word in TOKEN.findall(case["question"] + " " + " ".join(d["text"] for d in case["start"]))}
    archive = case["archive"]
    counts = [Counter(token.lower() for token in TOKEN.findall(doc["text"])) for doc in archive]
    lengths = [sum(row.values()) for row in counts]
    average = sum(lengths) / len(archive)
    df = Counter(word for row in counts for word in row if word in words)
    weighted = []
    for doc, row, length in zip(archive, counts, lengths, strict=True):
        value = sum(log(1 + (len(archive) - df[word] + .5) / (df[word] + .5)) * count * 2.2 /
                    (count + 1.2 * (.25 + .75 * length / average))
                    for word, count in row.items() if word in words)
        weighted.append((-value, doc["id"], doc))
    return [doc for _, _, doc in sorted(weighted)[:LIMIT]]


def linked(case):
    """Follow exact stream identifiers and filter by the review date, retaining both streams."""
    cutoff = DATE.search(case["question"]).group()
    streams = STREAMS.findall(case["start"][1]["text"])
    matches = []
    for stream in streams:
        eligible = [(DATE.search(doc["text"]).group(), doc["id"], doc) for doc in case["archive"]
                    if stream in TOKEN.findall(doc["text"]) and DATE.search(doc["text"]).group() <= cutoff]
        matches.extend(doc for _, _, doc in sorted(eligible, reverse=True)[:2])
    if len(matches) > LIMIT:
        raise ValueError("Linked retrieval exceeded its document budget")
    return sorted(matches, key=lambda doc: doc["id"])


def docs_for(case, view):
    documents = {"archive": lambda: case["archive"], "linked": lambda: linked(case), "lexical": lambda: lexical(case)}[view]()
    return [*case["start"], *documents]


def view_cases(cases, view):
    return [({"episode": case["episode"], "documents": docs_for(case, view)}, gold, None) for case, gold, _ in cases]


def evidence_available(case, gold):
    ids = {doc["id"] for doc in case["documents"]}
    return any(set(proof["evidence"]) <= ids for proof in gold["proofs"])


def answer(case, record, decision):
    return {"episode": case["episode"], "decision": decision, "clauses": [CLAUSE],
            "evidence": [*(doc["id"] for doc in case["start"]), record["id"]],
            "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []}


def rule_answer(case, docs, *, ignore_policy=False):
    """Strong in-family rules baseline, compiled from the eight known policy clauses."""
    policy_text = case["start"][0]["text"]
    family = next(modes for modes in FAMILIES.values() if any(clause in policy_text for _, clause, _ in modes))
    title, _, wording = family[0] if ignore_policy else next(mode for mode in family if mode[1] in policy_text)
    stream = re.search(re.escape(title) + r" evidence stream is ([A-Z0-9-]+)\.", case["start"][1]["text"]).group(1)
    cutoff = DATE.search(case["question"]).group()
    eligible = [(DATE.search(doc["text"]).group(), doc["id"], doc) for doc in docs
                if stream in TOKEN.findall(doc["text"]) and DATE.search(doc["text"]) and DATE.search(doc["text"]).group() <= cutoff]
    if not eligible:
        return {"episode": case["episode"], "decision": "NEEDS_REVIEW", "clauses": [CLAUSE],
                "evidence": [doc["id"] for doc in case["start"]], "missing": ["final_source_record"]}
    doc = max(eligible)[2]
    decision = next(action for action, phrase in wording.items() if phrase in doc["text"])
    return answer(case, doc, decision)


def summarize(cases, view, predictions):
    visible = view_cases(cases, view)
    result = score(visible, predictions)
    covered = {case["episode"] for case, gold, _ in visible if evidence_available(case, gold)}
    result["overall"].update({
        "evidence_available": len(covered),
        "available_but_grounded_wrong": sum(row["episode"] in covered and not row["grounded_correct"] for row in result["episodes"]),
        "unavailable_but_action_correct": sum(row["episode"] not in covered and row["action_correct"] for row in result["episodes"]),
    })
    return result


def offline(cases):
    out = {}
    for view in ("lexical", "linked", "archive"):
        out[f"compiled_rules_{view}"] = summarize(cases, view, [rule_answer(case, docs_for(case, view)) for case, _, _ in cases])
    out["policy_blind_archive"] = summarize(cases, "archive", [rule_answer(case, docs_for(case, "archive"), ignore_policy=True) for case, _, _ in cases])
    reference = []
    for case, _, meta in cases:
        stream = meta["streams"][meta["mode"]]
        eligible = [doc for doc in meta["candidates"] if doc["stream"] == stream and doc["date"] <= meta["as_of"]]
        latest = max(eligible, key=lambda doc: doc["date"])
        reference.append(answer(case, latest, latest["disposition"]))
    out["normalized_reference"] = summarize(cases, "archive", reference)
    return out


def prompt(case, view):
    documents = "\n\n".join(f"[ID {doc['id']}] {doc['text']}" for doc in docs_for(case, view))
    return (
        "Resolve a synthetic invoice exception using only the provided records. "
        "Decisions are CLEAR, HOLD, or NEEDS_REVIEW. Return JSON with decision, clauses, evidence, and missing. "
        "Use the exact active clause identifier. Cite only the policy, the cross-reference, and the controlling record, if present, by their exact IDs. "
        "If the final evidence required by the policy is unavailable, use missing=[\"final_source_record\"]. Otherwise use missing=[].\n\n"
        f"Request: {case['question']}\n\n{documents}"
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_model(key, model, case, view, route=None):
    return request_prediction(key, model, route or MODELS[model], {"view": view, "episode": case["episode"]}, prompt(case, view))


def request_prediction(key, model, route, metadata, content, *, disable_reasoning=True, max_tokens=192, citation_ids=None):
    provider, reported = route
    row = {"model": model, "route": provider, **metadata}
    if len(content.encode()) > 4600:
        raise ValueError("The development prompt exceeds its byte budget")
    response_schema = RESPONSE_SCHEMA
    if citation_ids is not None:
        response_schema = deepcopy(RESPONSE_SCHEMA)
        response_schema["json_schema"]["schema"]["properties"]["evidence"]["items"]["enum"] = citation_ids
    payload = {
        "model": model, "messages": [{"role": "user", "content": content}], "response_format": response_schema,
        "temperature": 0, "max_tokens": max_tokens,
        "provider": {"only": [provider], "allow_fallbacks": False, "require_parameters": True,
                     "max_price": {"prompt": 3, "completion": 15, "request": 0}},
    }
    if disable_reasoning:
        payload["reasoning"] = {"enabled": False}
    request = Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    started = time.monotonic()
    try:
        with build_opener(NoRedirect()).open(request, timeout=35) as response:
            result = json.load(response)
    except HTTPError as exc:
        retry = exc.headers.get("Retry-After", "")
        return {**row, "status": f"http_{exc.code}", **({"retry_after": int(retry)} if retry.isdecimal() else {})}
    except (URLError, TimeoutError, ValueError) as exc:
        return {**row, "status": type(exc).__name__}
    except (HTTPException, OSError):
        return {**row, "status": "transport_error"}
    usage = result.get("usage") or {}
    row.update({"provider": result.get("provider"), "latency_ms": round((time.monotonic() - started) * 1000),
                **{k: usage.get(k) for k in ("cost", "prompt_tokens", "completion_tokens")}})
    details = usage.get("completion_tokens_details") or {}
    if details.get("reasoning_tokens") is not None:
        row["reasoning_tokens"] = details["reasoning_tokens"]
    if result.get("model") != model or row["provider"] != reported or not result.get("choices"):
        return {**row, "status": "unverified_response"}
    choice = result["choices"][0]
    row["finish_reason"] = choice.get("finish_reason")
    try:
        prediction = json.loads(choice["message"]["content"])
    except (KeyError, TypeError, ValueError):
        return {**row, "status": "invalid_output"}
    if not isinstance(prediction, dict) or set(prediction) != set(FIELDS):
        return {**row, "status": "invalid_output"}
    return {**row, "status": "scored", "prediction": prediction}


def analyze(cases, rows):
    results = {}
    for model in MODELS:
        for view in VIEWS:
            observed = [row for row in rows if row["model"] == model and row["view"] == view]
            predictions = [{"episode": row["episode"], **row["prediction"]} for row in observed if row["status"] == "scored"]
            results[f"{model}:{view}"] = {
                "statuses": dict(Counter(row["status"] for row in observed)),
                "reported_cost_usd": round(sum(row.get("cost") or 0 for row in observed), 8),
                **summarize(cases, view, predictions),
                "posthoc_citation_diagnostic": citation_diagnostic(cases, view, predictions),
            }
    return results


def citation_diagnostic(cases, view, predictions):
    """Report sensitivity to a display prefix without changing the primary grade."""
    gold_by_episode = {gold["episode"]: gold for _, gold, _ in cases}
    counts = Counter()
    normalized = []
    for prediction in predictions:
        gold = gold_by_episode[prediction["episode"]]
        citations = prediction["evidence"]
        ids = [ref.removeprefix("ID ") for ref in citations] if isinstance(citations, list) and all(
            isinstance(ref, str) for ref in citations
        ) else []
        decisive = gold["proofs"][0]["evidence"][-1] in ids
        counts["id_prefix_present"] += isinstance(citations, list) and any(
            isinstance(ref, str) and ref.startswith("ID ") for ref in citations
        )
        counts["decisive_source_cited"] += decisive
        counts["correct_action_and_decisive_source"] += decisive and prediction["decision"] == gold["decision"]
        normalized.append({**prediction, "evidence": ids})
    counts["grounded_after_id_prefix_normalization"] = summarize(cases, view, normalized)["overall"]["grounded_correct"]
    return dict(counts)


def resume_models(cases, key, previous):
    """Retain completed slots and pace new or resumed requests."""
    if len(cases) * len(MODELS) * len(VIEWS) != MAX_REQUESTS:
        raise ValueError("The development request budget changed")
    if any(len(prompt(case, view).encode()) > 3600 for case, _, _ in cases for view in VIEWS):
        raise ValueError("At least one development prompt exceeds its byte budget")
    kept = {(row["model"], row["episode"], row["view"]): row for row in previous if row["status"] in {"scored", "invalid_output"}}
    attempted = []
    last_start = float("-inf")
    for model in MODELS:
        route = MODELS[model]
        has_response = any(slot[0] == model for slot in kept)
        if has_response:
            prior_route = next((row.get("route") for slot, row in kept.items() if slot[0] == model and row.get("route")), None)
            if prior_route == "primeintellect/bf16":
                route = (prior_route, "PrimeIntellect")
        limited = False
        for case, _, _ in cases:
            if limited:
                break
            for view in VIEWS:
                slot = (model, case["episode"], view)
                if slot in kept:
                    continue
                time.sleep(max(0, MIN_START_INTERVAL - (time.monotonic() - last_start)))
                last_start = time.monotonic()
                row = request_model(key, model, case, view, route)
                attempted.append(row)
                if row["status"] == "http_429":
                    # Change routes only before collecting any response for this model.
                    if not has_response and model.startswith("qwen/") and route == MODELS[model]:
                        route = ("primeintellect/bf16", "PrimeIntellect")
                        delay = MIN_START_INTERVAL
                    else:
                        delay = max(35, row.get("retry_after", 0))
                    if delay > 60:
                        kept[slot] = row
                        limited = True
                        break
                    print(f"{model}: rate limited, retrying after {delay:g} seconds", file=sys.stderr, flush=True)
                    time.sleep(delay)
                    last_start = time.monotonic()
                    row = request_model(key, model, case, view, route)
                    attempted.append(row)
                kept[slot] = row
                has_response |= row["status"] in {"scored", "invalid_output"}
                if row["status"] in {"http_401", "http_402", "http_403", "http_429"}:
                    limited = True
                    break
                if len(attempted) % 12 == 0:
                    print(f"{len(attempted)} paced requests, including retries", file=sys.stderr, flush=True)
    return list(kept.values()), attempted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["offline", "models", "replay"])
    parser.add_argument("--resume", type=Path, help="Resume missing slots from a previous model run")
    parser.add_argument("--trace", type=Path, help="Replay a saved model JSONL trace without an API key")
    args = parser.parse_args()
    cases = list(episodes())
    if args.mode == "offline":
        result = {"baselines": offline(cases)}
    elif args.mode == "replay":
        if not args.trace:
            parser.error("replay requires --trace")
        rows = [json.loads(line) for line in args.trace.read_text().splitlines() if line.strip()]
        result = {"models": analyze(cases, rows)}
    else:
        key = os.environ.get("OPENROUTER_API_KEY") or getpass("OpenRouter API key: ")
        if not key:
            raise SystemExit("An OpenRouter API key is required")
        previous = json.loads(args.resume.read_text())["rows"] if args.resume else []
        rows, attempts = resume_models(cases, key, previous)
        result = {"planned_slots": MAX_REQUESTS, "attempt_count": len(attempts), "rows": rows, "models": analyze(cases, rows)}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
