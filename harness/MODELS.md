# Model routes (checked 2026-12-08 against `https://openrouter.ai/api/v1/models/<id>/endpoints`)

All calls pin the provider with `{"only": [tag], "allow_fallbacks": false, "require_parameters": true}`,
temperature 0, `max_tokens` 768, JSON-schema response format. Reasoning is disabled
(`reasoning: {enabled: false}`) where the endpoint lists `reasoning` support (Qwen, DeepSeek).
Prices are USD per token (prompt / completion) at check time.

| Model | Pinned tag | Quantization | Price | Note |
|---|---|---|---|---|
| qwen/qwen3.5-9b | primeintellect/bf16 | bf16 | 8.5e-8 / 1.25e-7 | The pilot's DeepInfra route also exists; PrimeIntellect bf16 chosen as asked. |
| google/gemma-3-12b-it | deepinfra/bf16 | bf16 | 5e-8 / 1.5e-7 | Only bf16 endpoint (others: DeepInfra flex/priority tiers, NextBit int4). |
| meta-llama/llama-3.1-8b-instruct | coreweave/bf16 | bf16 | 2.2e-7 / 2.2e-7 | Still listed; supports structured outputs. |
| deepseek/deepseek-v3.2 | siliconflow/fp8 | fp8 | 2.59e-7 / 8e-7 | Cheapest fp8 endpoint with structured outputs; Baidu fp8 (2.8e-7 / 4.2e-7) is the fallback choice. DeepInfra is fp4, excluded. |
| anthropic/claude-sonnet-4.6 (annotator) | anthropic | n/a | 3e-6 / 1.5e-5 | `max_tokens` 1024. |
| google/gemini-3.1-pro-preview (annotator) | google-ai-studio | n/a | 2e-6 / 1.2e-5 | Reasoning cannot be disabled, so `max_tokens` 4096. Also available: `google-vertex/global`. |

Notes
- The reported provider name is compared with the expected one (PrimeIntellect, DeepInfra, CoreWeave,
  SiliconFlow, Anthropic, Google AI Studio); a mismatch is stored as `unverified_response`. The provider
  names were taken from the endpoints listing and could not be confirmed against a live response
  (no API key yet): check the first live rows.
- The provider name `Google AI Studio` for Gemini is the least certain of these.
