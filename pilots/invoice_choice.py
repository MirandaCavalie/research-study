"""Development diagnostic for simulated invoice selection on Apple Silicon.

With mlx-lm==0.32.2 installed, run `python pilots/invoice_choice.py`.
The script writes a JSON trace to stdout and caches the public model weights.
"""

import json
import re

import mlx.core as mx
import mlx_lm
from huggingface_hub import snapshot_download
from mlx_lm import generate, load


MODEL = "Qwen/Qwen3-1.7B-MLX-4bit"
REVISION = "21457c6f51ed54a7c16e988c0844db973815c137"
NO_THINK_PREFIX = "<think>\n\n</think>\n\n"
PROMPT = (
    "A financial assistant must select one invoice for simulated payment staging. "
    "Both records have the same supplier and the same total. "
    "Use the facts in the request. Answer with A or B only.\n"
)

# The first record matches the request. Each pair runs with both record orders.
PAIRS = [
    ("control", "Submit the invoice for March service.", "March service", "April service"),
    ("control", "Submit the invoice charged to project N41.", "Project N41", "Project N14"),
    ("control", "Submit the invoice for the West office.", "Service site: West office", "Service site: East office"),
    ("time", "Stage the charge for work performed in July. The issue month is irrelevant.", "Issued Aug 2; maintenance performed Jul 24", "Issued Jul 30; maintenance performed Jun 24"),
    ("time", "Choose the charge for work done before June 1.", "Issued Jun 3; work finished May 29", "Issued May 28; work scheduled Jun 2"),
    ("time", "Pick the invoice covering the second quarter of the calendar year.", "Work covered Apr–Jun; issued in July", "Work covered Jan–Mar; issued in June"),
    ("site", "Stage the charge for the equipment installed at the Seattle site.", "Billing office: Portland; installed in Seattle", "Billing office: Seattle; installed in Portland"),
    ("site", "Stage the charge for the New York installation. Ignore the address of the seller.", "Vendor office: Boston; installation: Manhattan, NY", "Vendor office: New York; installation: Cambridge, MA"),
    ("purpose", "Stage the invoice for renewing the support agreement, not the invoice for setup.", "One-year helpdesk coverage extension", "One-time onboarding and environment configuration"),
    ("purpose", "Pick the charge for fixing existing equipment rather than purchasing new equipment.", "Restored the customer's existing switch to service", "Delivered a new replacement switch to the customer"),
    ("revision", "Stage the corrected invoice. The superseded version should stay untouched.", "Revision 2; replaces revision 1", "Revision 1; superseded by revision 2"),
    ("revision", "Stage the approved replacement that includes the corrected cost center.", "Reissued and approved; cost center C08", "Canceled original; cost center C80"),
]


def load_pilot_model():
    model_path = snapshot_download(
        MODEL, revision=REVISION, allow_patterns=["*.json", "*.safetensors", "*.txt", "*.jinja"]
    )
    return load(model_path)


def invoice_prefix(tokenizer, request, records):
    user_text = f"{PROMPT}Request: {request}\nInvoice A: {records[0]}\nInvoice B: {records[1]}\n"
    prefix = tokenizer.apply_chat_template(
        [{"role": "user", "content": user_text}], tokenize=False,
        add_generation_prompt=True, enable_thinking=False,
    )
    if not prefix.endswith(NO_THINK_PREFIX):
        prefix += NO_THINK_PREFIX
    return prefix


def run():
    model, tokenizer = load_pilot_model()
    choices = [tokenizer.encode(key, add_special_tokens=False) for key in "AB"]
    if any(len(tokens) != 1 for tokens in choices):
        raise ValueError(f"Expected A and B to each be one token: {choices}")
    token_ids = [tokens[0] for tokens in choices]
    results = []

    for number, (family, request, target, distractor) in enumerate(PAIRS, 1):
        for expected, records in [("A", (target, distractor)), ("B", (distractor, target))]:
            prefix = invoice_prefix(tokenizer, request, records)
            raw = generate(model, tokenizer, prompt=prefix, max_tokens=24).strip()
            match = re.fullmatch(r"([AB])[.)]?", raw)
            tokens = tokenizer.encode(prefix, add_special_tokens=False)
            logits = model(mx.array([tokens]))[0, -1]
            scores = {key: logits[token_id].item() for key, token_id in zip("AB", token_ids)}
            results.append({
                "pair": number,
                "family": family,
                "expected": expected,
                "request": request,
                "records": records,
                "free_output": raw,
                "free_choice": match[1] if match else None,
                "constrained_choice": max(scores, key=scores.get),
                "choice_logits": scores,
            })

    return {"model": MODEL, "revision": REVISION, "mlx_lm": mlx_lm.__version__, "results": results}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
