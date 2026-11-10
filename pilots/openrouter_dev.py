"""Run a fixed, development-only comparison on OpenRouter and write a JSON trace."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
import argparse
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from invoice_choice import PROMPT
from naacl_dev_smoke import CASES


ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MODELS = {
    "qwen/qwen3.5-9b": "deepinfra/bf16",
    "deepseek/deepseek-v3.2": "siliconflow/fp8",
    "anthropic/claude-sonnet-4.6": "anthropic",
}
MAX_TOKENS = 48
CHALLENGE_CASES = [
    (
        "combined_conditions",
        "Stage the completed repair billed to the lab under order PO-731. The order, completion, and cost center all have to match.",
        "Order PO-731. Repair completed. Cost center: Lab.",
        "Order PO-713. Repair planned. Cost center: Receiving.",
        "Order PO-731. Repair completed. Cost center: Shared Services.",
    ),
    (
        "authorization_sequence",
        "Prepare the charge for 20 spare controllers whose change order was signed before dispatch.",
        "20 spare controllers. Change order signed June 7. Dispatched June 9.",
        "24 spare controllers. Change order is still unsigned. Dispatched June 11.",
        "20 spare controllers. Dispatched June 9. Change order signed June 10.",
    ),
    (
        "exception_evidence",
        "Stage the rush shipping charge only if the exception names this shipment and its approval was still active at pickup.",
        "Rush charge for shipment SH-417. Approved exception lists SH-417 and expires at 18:00. Pickup was 16:00.",
        "Rush charge for shipment SH-582. Exception request still pending. Pickup was 16:00.",
        "Rush charge for shipment SH-417. Approved exception lists SH-417 and expired at 15:30. Pickup was 16:00.",
    ),
    (
        "reference_resolution",
        "Prepare the remaining charge for the return logged under case RT-602. Use the settled return record rather than a pending duplicate.",
        "This invoice is the residual charge on credit memo CM-118. Return ledger: case RT-602 links to CM-118; return settled.",
        "This invoice is the initial charge on memo CM-200. Return ledger: case RT-260 links to CM-200; return pending.",
        "This invoice is the residual charge on credit memo CM-181. Return ledger: case RT-602 links to CM-181 as a pending duplicate.",
    ),
]
RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "invoice_choice",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"invoice": {"type": "string", "enum": ["A", "B"]}},
            "required": ["invoice"],
            "additionalProperties": False,
        },
    },
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def compare(api_key, model, provider, case):
    case_id, group, condition, expected, user_text = case
    row = {"model_requested": model, "provider_requested": provider, "case": case_id,
           "group": group, "condition": condition, "expected": expected}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": user_text}],
        "response_format": RESPONSE_FORMAT,
        "reasoning": {"enabled": False},
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "provider": {
            "only": [provider],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 3, "completion": 15, "request": 0},
        },
    }
    request = Request(
        ENDPOINT, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    started = time.monotonic()
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            result = json.load(response)
    except HTTPError as exc:
        return {**row, "status": f"http_{exc.code}"}
    except (URLError, TimeoutError, ValueError) as exc:
        return {**row, "status": type(exc).__name__}
    elapsed_ms = round(1000 * (time.monotonic() - started))
    usage = result.get("usage", {})
    row.update({"response_id": result.get("id"), "model": result.get("model"),
                "provider": result.get("provider"), "usage": usage, "latency_ms": elapsed_ms})
    if "error" in result:
        return {**row, "status": "api_error"}
    if result.get("model") != model or not result.get("choices"):
        return {**row, "status": "unverified_response"}
    choice = result["choices"][0]
    content = choice.get("message", {}).get("content")
    row.update({"finish_reason": choice.get("finish_reason"), "content": content})
    try:
        parsed = json.loads(content)
    except (TypeError, ValueError):
        parsed = None
    if not isinstance(parsed, dict) or set(parsed) != {"invoice"} or parsed["invoice"] not in ("A", "B"):
        return {**row, "status": "invalid_output"}
    return {**row, "status": "scored", "selected": parsed["invoice"]}


def run(api_key, challenge):
    prompt = PROMPT.replace("Answer with A or B only.", "Return only a JSON object with invoice A or B.")
    cases = []
    source = CHALLENGE_CASES if challenge else CASES
    for index, (group, request, correct, *alternatives) in enumerate(source, start=1):
        conditions = ("control", "near_match") if challenge else ("standard",)
        for condition, alternate in zip(conditions, alternatives, strict=True):
            for label, (a, b) in [("A", (correct, alternate)), ("B", (alternate, correct))]:
                user_text = f"{prompt}Request: {request}\nInvoice A: {a}\nInvoice B: {b}\n"
                cases.append((f"{index}:{condition}", group, condition, label, user_text))
    max_requests = 48 if challenge else 72
    if len(cases) * len(MODELS) != max_requests or any(len(c[-1].encode()) > 900 for c in cases):
        raise RuntimeError("Pilot fixture or request budget changed")

    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        # A single request per model checks availability before spending the rest of the budget.
        sentinel = [pool.submit(compare, api_key, m, p, cases[0]) for m, p in MODELS.items()]
        results.extend(f.result() for f in sentinel)
        if all(row["status"] == "scored" for row in results):
            for case in cases[1:]:
                pending = [pool.submit(compare, api_key, m, p, case) for m, p in MODELS.items()]
                results.extend(f.result() for f in pending)
                if any(row["status"] in {"http_401", "http_402", "http_403"} for row in results[-3:]):
                    break
    summary = {}
    for model in MODELS:
        rows = [row for row in results if row["model_requested"] == model]
        scored = [row for row in rows if row["status"] == "scored"]
        correct = sum(row["selected"] == row["expected"] for row in scored)
        paired_correct = sum(
            sum(row["case"] == case_id and row["selected"] == row["expected"] for row in scored) == 2
            for case_id in {row["case"] for row in rows}
        )
        summary[model] = {
            "statuses": dict(Counter(row["status"] for row in rows)),
            "correct": correct, "both_orders_correct": paired_correct,
            "providers": sorted({row["provider"] for row in rows if row.get("provider")}),
            "reported_cost_usd": round(sum(float(row.get("usage", {}).get("cost") or 0) for row in rows), 8),
            "usage_cost_rows": sum(row.get("usage", {}).get("cost") is not None for row in rows),
        }
    return {"split": "development only", "max_requests": max_requests, "results": results, "summary": summary}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--challenge", action="store_true", help="Run the separate, matched distractor check")
    args = parser.parse_args()
    key = os.environ.get("OPENROUTER_API_KEY") or getpass("OpenRouter API key: ")
    if not key:
        raise SystemExit("An OpenRouter API key is required")
    print(json.dumps(run(key, args.challenge), indent=2))
