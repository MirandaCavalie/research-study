"""Measure a confidence baseline on new development examples before fitting a detector."""

import hashlib
import json

import mlx.core as mx

from invoice_choice import MODEL, REVISION, invoice_prefix, load_pilot_model
from qwen_activation_check import capture_last_token


# The first description is the intended match. Both presentation orders are run.
# These templates are for development only and are separate from the frozen test set.
CASES = [
    ("unit_of_work", "Stage the invoice for a single completed calibration session.", "One calibration visit completed. Follow-up visits billed separately.", "A bundle of four planned calibration visits. No visit recorded yet."),
    ("unit_of_work", "Prepare the invoice for each translated manual, rather than the editing fee.", "Line item billed per translated manual delivered.", "Line item billed per hour of proofreading."),
    ("unit_of_work", "Stage the invoice priced by pallets actually weighed.", "Quantity measured as pallets weighed at intake.", "Quantity measured as days of loading dock rental."),
    ("reference_alias", "Stage the charge for the workstation nicknamed Bluebird.", "Device register: WS-701, display name Bluebird.", "Device register: WS-710, display name Bluejay."),
    ("reference_alias", "Prepare the invoice tied to the customer whose former name was Harbor Labs.", "Customer: Bay Materials. Former billing name: Harbor Labs.", "Customer: Harbor Analytics. Former billing name: Pier Labs."),
    ("reference_alias", "Stage the charge for Project Lantern, also called Phase K.", "Internal reference Phase K; procurement label Lighting Pilot.", "Internal reference Phase L; procurement label Lantern Fixtures."),
    ("scope_exception", "Prepare the maintenance charge that includes parts but excludes labor.", "Replacement parts supplied. Labor charged separately.", "Labor billed. Replacement parts excluded from scope."),
    ("scope_exception", "Stage the event charge that includes setup and teardown without catering.", "Venue package includes setup and teardown. Food excluded.", "Venue package includes setup and catering. Teardown excluded."),
    ("scope_exception", "Prepare the freight invoice covering inbound transport only.", "Inbound shipment charged. Return leg excluded.", "Return shipment charged. Inbound leg prepaid and excluded."),
    ("authorization_scope", "Stage the invoice charged to the facility budget approved by the operations team.", "Budget owner: Facilities. Approval scope: this facility charge.", "Budget owner: Research. Operations approved a separate facility charge."),
    ("authorization_scope", "Prepare the record whose purchase order authorizes the spare sensor in this request.", "Purchase order authorizes spare sensors. This line item is a spare sensor.", "Purchase order authorizes spare sensors. This line item is a controller."),
    ("authorization_scope", "Stage the charge against the service agreement that covers emergency dispatch.", "Service agreement explicitly includes emergency dispatch.", "Service agreement covers scheduled visits only. Emergency dispatch excluded."),
]


def run():
    model, tokenizer = load_pilot_model()
    layer_index = len(model.model.layers) // 2 - 1
    choice_tokens = [tokenizer.encode(key, add_special_tokens=False) for key in "AB"]
    if any(len(tokens) != 1 for tokens in choice_tokens):
        raise RuntimeError("The A/B comparison requires single-token choices")
    token_a, token_b = [tokens[0] for tokens in choice_tokens]
    attempts = []
    both_orders_correct = 0

    for number, (group, request, correct, alternative) in enumerate(CASES, start=1):
        pair = []
        for expected, records in [("A", (correct, alternative)), ("B", (alternative, correct))]:
            prefix = invoice_prefix(tokenizer, request, records)
            inputs = mx.array([tokenizer.encode(prefix, add_special_tokens=False)])
            logits, activation = capture_last_token(model, inputs, layer_index)
            if activation.shape != (1, model.args.hidden_size) or not mx.all(mx.isfinite(activation)).item():
                raise RuntimeError(f"Invalid activation on development case {number}")
            native_logits = model(inputs)[:, -1, :]
            if not mx.array_equal(native_logits, logits).item():
                raise RuntimeError(f"Capture changed the logits on development case {number}")
            signed_margin = logits[0, token_a].item() - logits[0, token_b].item()
            selected = "A" if signed_margin >= 0 else "B"
            # Break equal margins with a key based on the displayed order, not the label.
            case_key = f"{number}:{records[0]}:{records[1]}".encode()
            pair.append({
                "case": number,
                "group": group,
                "expected": expected,
                "selected": selected,
                "margin": abs(signed_margin),
                "tie_key": hashlib.sha256(case_key).hexdigest(),
            })
        attempts.extend(pair)
        both_orders_correct += all(item["expected"] == item["selected"] for item in pair)

    ranked = sorted(attempts, key=lambda item: (item["margin"], item["tie_key"]))
    review_count = len(ranked) // 4
    errors = sum(item["expected"] != item["selected"] for item in ranked)
    caught = sum(item["expected"] != item["selected"] for item in ranked[:review_count])
    return {
        "model": MODEL,
        "revision": REVISION,
        "split": "development smoke only",
        "base_cases": len(CASES),
        "attempts": len(attempts),
        "both_orders_correct": both_orders_correct,
        "errors": errors,
        "referred_by_margin": review_count,
        "errors_referred": caught,
        "errors_among_unreviewed": errors - caught,
        "activation_shape": [len(attempts), model.args.hidden_size],
        "all_capture_logits_identical": True,
        "trace": attempts,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
