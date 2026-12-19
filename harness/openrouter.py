"""One OpenRouter chat call: multi-turn, JSON-schema output, pinned provider, retries."""

from http.client import HTTPException
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = "https://openrouter.ai/api/v1/chat/completions"
DECISIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
FIELDS = ("decision", "clauses", "evidence", "missing")
ORDERED_FIELDS = ("evidence", "clauses", "missing", "decision")  # `order` condition: evidence is written before the decision
JUDGE_FIELDS = ("verdict",)
VERDICTS = ("SUPPORTED", "NOT_SUPPORTED")
# Status taxonomy from the pilots: a row is "complete" if the model answered at all.
COMPLETE = {"scored", "invalid_output"}
TRANSIENT = {"http_429", "http_500", "http_502", "http_503", "http_504", "TimeoutError", "URLError", "transport_error", "ValueError"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_key():
    return os.environ.get("OPENROUTER_API_KEY")  # never printed or logged


def schema(enum=None, order=False, judge=False):
    if judge:
        fields, props, name = JUDGE_FIELDS, {"verdict": {"type": "string", "enum": list(VERDICTS)}}, "evidence_verdict"
    else:
        fields, name = (ORDERED_FIELDS if order else FIELDS), "invoice_decision"
        kinds = {"decision": {"type": "string", "enum": list(DECISIONS)},
                 **{f: {"type": "array", "items": {"type": "string"}} for f in FIELDS[1:]}}
        props = {f: kinds[f] for f in fields}  # property order is part of the condition
        if enum is not None:
            props["evidence"]["items"]["enum"] = list(enum)
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": list(fields), "properties": props}}}


def _post(payload, key, timeout):
    request = Request(URL, data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        return json.load(response)


def _once(payload, key, row, route, model, timeout, post, fields=FIELDS):
    started = time.monotonic()
    try:
        result = post(payload, key, timeout)
    except HTTPError as exc:
        retry = exc.headers.get("Retry-After", "")
        return {**row, "status": f"http_{exc.code}", **({"retry_after": int(retry)} if retry.isdecimal() else {})}
    except ValueError:  # malformed or truncated body (JSONDecodeError is a ValueError): transient
        return {**row, "status": "ValueError"}
    except (URLError, TimeoutError) as exc:
        return {**row, "status": type(exc).__name__}
    except (HTTPException, OSError):
        return {**row, "status": "transport_error"}
    if not isinstance(result, dict) or not isinstance(result.get("choices", []), list):
        return {**row, "status": "ValueError"}
    usage = result.get("usage") or {}
    row.update({"provider": result.get("provider"), "latency_ms": round((time.monotonic() - started) * 1000),
                **{k: usage.get(k) for k in ("cost", "prompt_tokens", "completion_tokens")}})
    details = usage.get("completion_tokens_details") or {}
    if details.get("reasoning_tokens") is not None:
        row["reasoning_tokens"] = details["reasoning_tokens"]
    returned = result.get("model") or ""
    if not (returned == model or returned.startswith(model)) or row["provider"] != route[1] or not result.get("choices"):
        return {**row, "status": "unverified_response"}
    choice = result["choices"][0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message") or {}, dict):
        return {**row, "status": "ValueError"}
    row["finish_reason"] = choice.get("finish_reason")
    row["raw"] = (choice.get("message") or {}).get("content")
    if (choice.get("message") or {}).get("reasoning"):
        row["reasoning"] = choice["message"]["reasoning"]  # kept so reasoning traces can be read (think runs)
    try:
        prediction = json.loads(row["raw"])
    except (TypeError, ValueError):
        return {**row, "status": "invalid_output"}
    if not isinstance(prediction, dict) or set(prediction) != set(fields):
        return {**row, "status": "invalid_output"}
    return {**row, "status": "scored", "prediction": prediction}


def chat(key, model, route, messages, *, enum=None, reasoning_off=False, reasoning=None, order=False, judge=False,
         max_tokens=768, temperature=0, timeout=60, retries=4, post=_post, sleep=time.sleep):
    """route = (provider_tag, reported_provider_name). Returns a row dict; row["status"] is the outcome.
    reasoning: explicit OpenRouter reasoning object (think / effort); overrides reasoning_off."""
    payload = {"model": model, "messages": messages, "response_format": schema(enum, order, judge), "temperature": temperature,
               "max_tokens": max_tokens,
               "provider": {"only": [route[0]], "allow_fallbacks": False, "require_parameters": True}}
    if reasoning is not None:
        payload["reasoning"] = reasoning
    elif reasoning_off:
        payload["reasoning"] = {"enabled": False}
    fields = JUDGE_FIELDS if judge else FIELDS
    for attempt in range(retries + 1):
        row = _once(payload, key, {"model": model, "route": route[0], "attempts": attempt + 1}, route, model, timeout, post, fields)
        if row["status"] not in TRANSIENT or attempt == retries:
            return row
        sleep(min(60, max(row.get("retry_after", 0), 2 * 2 ** attempt)))
