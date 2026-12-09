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
# Status taxonomy from the pilots: a row is "complete" if the model answered at all.
COMPLETE = {"scored", "invalid_output"}
TRANSIENT = {"http_429", "http_500", "http_502", "http_503", "http_504", "TimeoutError", "URLError", "transport_error"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_key():
    return os.environ.get("OPENROUTER_API_KEY")  # never printed or logged


def schema(enum=None):
    props = {"decision": {"type": "string", "enum": list(DECISIONS)},
             **{name: {"type": "array", "items": {"type": "string"}} for name in FIELDS[1:]}}
    if enum is not None:
        props["evidence"]["items"]["enum"] = list(enum)
    return {"type": "json_schema", "json_schema": {"name": "invoice_decision", "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": list(FIELDS), "properties": props}}}


def _post(payload, key, timeout):
    request = Request(URL, data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        return json.load(response)


def _once(payload, key, row, route, model, timeout, post):
    started = time.monotonic()
    try:
        result = post(payload, key, timeout)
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
    returned = result.get("model") or ""
    if not (returned == model or returned.startswith(model)) or row["provider"] != route[1] or not result.get("choices"):
        return {**row, "status": "unverified_response"}
    choice = result["choices"][0]
    row["finish_reason"] = choice.get("finish_reason")
    row["raw"] = (choice.get("message") or {}).get("content")
    try:
        prediction = json.loads(row["raw"])
    except (TypeError, ValueError):
        return {**row, "status": "invalid_output"}
    if not isinstance(prediction, dict) or set(prediction) != set(FIELDS):
        return {**row, "status": "invalid_output"}
    return {**row, "status": "scored", "prediction": prediction}


def chat(key, model, route, messages, *, enum=None, reasoning_off=False, max_tokens=768, timeout=60,
         retries=4, post=_post, sleep=time.sleep):
    """route = (provider_tag, reported_provider_name). Returns a row dict; row["status"] is the outcome."""
    payload = {"model": model, "messages": messages, "response_format": schema(enum), "temperature": 0,
               "max_tokens": max_tokens,
               "provider": {"only": [route[0]], "allow_fallbacks": False, "require_parameters": True}}
    if reasoning_off:
        payload["reasoning"] = {"enabled": False}
    for attempt in range(retries + 1):
        row = _once(payload, key, {"model": model, "route": route[0], "attempts": attempt + 1}, route, model, timeout, post)
        if row["status"] not in TRANSIENT or attempt == retries:
            return row
        sleep(min(60, max(row.get("retry_after", 0), 2 * 2 ** attempt)))
