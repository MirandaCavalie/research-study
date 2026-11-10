"""Check last-token activations on the original development prompts only."""

import json

import mlx.core as mx
import mlx.nn as nn

from invoice_choice import MODEL, PAIRS, REVISION, invoice_prefix, load_pilot_model


class CaptureLastToken(nn.Module):
    def __init__(self, block):
        super().__init__()
        self.block = block
        self.activation = None

    def __call__(self, *args, **kwargs):
        hidden = self.block(*args, **kwargs)
        self.activation = hidden[:, -1, :]
        return hidden


def capture_last_token(model, inputs, layer_index):
    """Run the native forward pass and return its final logits and one hidden vector per input."""
    layers = model.model.layers
    original = layers[layer_index]
    capture = CaptureLastToken(original)
    layers[layer_index] = capture
    try:
        logits = model(inputs)[:, -1, :]
        if capture.activation is None:
            raise RuntimeError("The target transformer block was not called")
        return logits, capture.activation
    finally:
        layers[layer_index] = original


def run():
    model, tokenizer = load_pilot_model()
    layer_index = len(model.model.layers) // 2 - 1
    width = model.args.hidden_size
    vectors = []
    max_delta = 0.0
    for _, request, target, distractor in PAIRS:
        for records in [(target, distractor), (distractor, target)]:
            tokens = tokenizer.encode(invoice_prefix(tokenizer, request, records), add_special_tokens=False)
            inputs = mx.array([tokens])
            native_logits = model(inputs)[:, -1, :]
            instrumented_logits, activation = capture_last_token(model, inputs, layer_index)
            if activation.shape != (1, width) or not mx.all(mx.isfinite(activation)).item():
                raise RuntimeError(f"Expected a finite vector of width {width}")
            delta = mx.max(mx.abs(native_logits.astype(mx.float32) - instrumented_logits.astype(mx.float32))).item()
            if not mx.array_equal(native_logits, instrumented_logits).item():
                raise RuntimeError(f"Capturing activations changed the logits. Max absolute difference: {delta}")
            max_delta = max(max_delta, delta)
            vectors.append(activation[0])
    features = mx.stack(vectors)
    if mx.all(features == features[0]).item():
        raise RuntimeError("Captured the same vector for every prompt")
    return {
        "model": MODEL,
        "revision": REVISION,
        "block_number": layer_index + 1,
        "block_count": len(model.model.layers),
        "shape": list(features.shape),
        "dtype": str(features.dtype),
        "max_absolute_logit_delta": max_delta,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
