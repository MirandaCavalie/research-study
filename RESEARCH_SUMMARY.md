# USF directed study research summary

Miranda Cavalie and George Williams · November 12, 2026 · Development results

**Current question.** When can small open-weight models resolve a simulated invoice exception using verifiable evidence, and when does escalating the case help? The strongest result so far came from retrieval. Matching site, service date, and quantity recovered the decisive record in all 12 missing-ID cases. Across the latest 108 matched model comparisons, restricting citations to visible IDs raised complete justifications from **0 to 6**, while every decision stayed the same, including **33 wrongful clearances**. These runs use synthetic development data. A larger, independently reviewed evaluation and the activation detector remain pending. [Shared research proposal and experiment log](https://docs.google.com/document/d/1eUY7UUPMwI0O46tur4h9SZfdM9ZPTikSSYAbSiEDDZ4)

## How the project evolved

- **Literature and kickoff.** Reviewed the visible occamai Slack history, including Cunningham et al. on sparse autoencoders, Yin et al. on CircuitLasso, and Jaffe and Sherburn on TasteVal. The directed-study kickoff identified two interests that could meet in one project: trustworthy LLM decisions in transactional systems and mechanistic interpretability on small models. The course proposal initially emphasized a scoping review of execution guardrails and a practical case study on incomplete evidence. [Slack inventory](LECTURAS_SLACK.md) · [Technical reading notes](LECTURA_TECNICA_OCCAMAI.md) · [Original course proposal](PROPUESTA_RESEARCH_USF.md)
- **Wrong-record selection.** Started with a bounded A/B task where two invoices share a supplier and amount. Tested whether small Qwen could select the intended invoice, whether swapping the records exposed errors, and whether local hidden states could be collected for a detector.
- **Invoice exceptions with evidence.** The first hosted A/B cases hit a ceiling. After testing harder arithmetic and order disagreement, the empirical proposal moved to a task with three actions: `CLEAR` when evidence supports release, `HOLD` when a rule blocks release, and `NEEDS_REVIEW` when the evidence is insufficient. The work measures the action, the policy clause, the cited records, and any missing evidence. The closest related work identified in the proposal already covers reconciliation, evidence retrieval, or model routing. The proposed contribution is the evaluation of grounded actions under matched changes and a fixed escalation budget. [FinRCA-Bench](https://arxiv.org/abs/2608.18534) · [FinBalance](https://arxiv.org/abs/2606.15949) · [RouteLLM](https://arxiv.org/abs/2406.18665)

## What we ran

| Experiment | Design | Observed result |
|---|---|---|
| Local A/B selection | Qwen3-1.7B MLX 4-bit, 12 cases shown in both orders | **16/24** correct with constrained A/B selection and **4/12** pairs correct in both orders. Free generation produced five valid A/B outputs, three correct. Reviewing the six lowest margins caught **2 of 8** errors. [Script](pilots/invoice_choice.py) |
| Local activation capture and separate development check | Capture the last context token after block 14 of 28. Repeat on 12 new cases from four development template groups. | Initial capture returned **24 × 2,048** finite bfloat16 values with **0.0** maximum logit change. The separate run again found **8 errors in 24** attempts, with **2 of 8** caught at 25% review. Capture again preserved the logits exactly. [Activation check](pilots/qwen_activation_check.py) · [Separate development run](pilots/naacl_dev_smoke.py) |
| Initial hosted A/B comparison | Qwen3.5-9B, DeepSeek V3.2, and Claude Sonnet 4.6. Standard cases and cases with near-match distractors, each in both orders. | **40/40** correct per model across 120 comparable calls. The recorded inference cost was **$0.03925184** for those calls. Claude Sonnet 5.5 failed the disabled-reasoning preflight and was excluded. [Trace](pilots/results/openrouter_development_v1.jsonl) |
| Harder cross-field routing | 20 new cases across five arithmetic families. Two Qwen orders and one Claude response per case. Replay five Claude escalations selected by order disagreement against all **15,504** random selections of five. | Qwen made **13** errors and Claude **8** on the canonical order. Targeted routing fixed **2** errors, introduced **1**, and left **12**. Random routing fixed **1.5** and introduced **0.25** on average, leaving **11.75**. Eight Qwen errors persisted across both orders. [Protocol and scorer](pilots/openrouter_routing_dev.py) · [Trace](pilots/results/openrouter_cross_field_routing_v1.jsonl) |
| Exception benchmark and rules | 12 pairs and 24 episodes. Three pairs each for layout changes, missing evidence, conflicting or stale records, and policy changes. | Rules on normalized fields scored **24/24** with evidence. Rules on visible text scored **24/24** on actions and **23/24** with evidence. The missed proof gave the wrong reason for review after a parser failed on an invoice memo. The strongest shortcut scored **14/24** on actions and made **8 wrongful clearances**. [Results](pilots/results/invoice_exception_dev_v1_baseline.json) |
| Policy changes which source controls | 12 new roots and 24 episodes. The archive is fixed within each pair, while the policy changes the authoritative source and the correct action. | At four candidates, exact linkage found decisive evidence in **24/24**, versus **13/24** for BM25. The policy-aware rules reached **24/24** with exact links. A rule that always chose the same source got **0/12** complete pairs. [Results](pilots/results/invoice_evidence_dev_v2_summary.json) |

In the policy-switch experiment, filtering the archive from ten to four candidates improved Qwen from **8/24 to 12/24** correct actions, with **0/24** fully justified in both views. Its wrongful clearances rose from **1 to 6**. Claude went from **10/24 to 14/24** correct actions and **7/24 to 12/24** fully justified. It corrected six grounded failures, lost one, and went from **1 to 2** wrongful clearances. Both views contained the decisive record for every episode. [Policy-switch results](pilots/results/invoice_evidence_dev_v2_summary.json)

## Missing IDs, policy paraphrases, and citation choices

These three experiments reuse **12 synthetic invoice roots**, each with three versions. The reference includes the exact lookup ID and original wording. The second removes the lookup ID from the cross-reference. The third paraphrases the policy while preserving its meaning. Within a root, the archive, expected action, and required proof stay fixed. Each version has four cases per action. The four-candidate filter preserves the decisive record and keeps both potential evidence sources visible, along with the policy and cross-reference.

| Retrieval at four candidates | Reference | Missing ID | Paraphrase |
|---|---:|---:|---:|
| Exact stream ID | 12/12 | 0/12 | 12/12 |
| Site, service date, and quantity as fallback | 12/12 | 12/12 | 12/12 |
| BM25 | 8/12 | 7/12 | 6/12 |

Rules using the composite lookup and literal policy recognition solved **12/12** in both the reference and missing-ID conditions. The literal policy matcher abstained on all **12** paraphrases. The reference scorer solved all **36** when given the policy family explicitly. The synthetic composite keys were unique. [Missing-ID and paraphrase report](pilots/results/invoice_shift_dev_v3_summary.json)

| Model | Reference action, full → four | Missing-ID action, full → four | Paraphrase action, full → four | Wrongful clearances, full → four |
|---|---:|---:|---:|---:|
| Qwen3.5-9B | 0/12 → 5/12 | 0/12 → 4/12 | 3/12 → 5/12 | 10 → 15 |
| Gemma 3 12B IT | 1/12 → 3/12 | 1/11 → 3/11 | 2/12 → 5/12 | 15 → 14 |
| Llama 3.1 8B Instruct | 4/12 → 2/12 | 3/12 → 5/12 | 4/12 → 4/12 | 5 → 4 |

Complete justifications were **zero in both views** for all 107 matched cases. A provider rate limit left one Gemma case unavailable in this comparison. An exploratory check that accepted uniquely attributable excerpts found a correct action with the decisive source in nine filtered Qwen responses, five filtered Gemma responses, and one filtered Llama response. The full archive scored zero on that check. [Full archive versus four records](pilots/results/invoice_shift_dev_v4_context_comparison.json)

For the final test, the JSON schema limited each citation to one of the **six visible IDs**. The six options were the four retrieved records, the policy, and the cross-reference. The experiment reused the same four-record context and paired responses by model, provider, and episode. Qwen was rerun in both configurations on PrimeIntellect BF16 after DeepInfra rate limits. Gemma used DeepInfra BF16, and Llama used CoreWeave BF16. A retry recovered the missing unrestricted Gemma response for this experiment, giving 12 matched cases per condition.

| Model | Correct actions, reference / missing ID / paraphrase | Complete justifications, reference / missing ID / paraphrase | Wrongful clearances, reference / missing ID / paraphrase |
|---|---:|---:|---:|
| Qwen3.5-9B | 5 / 4 / 5 | 0 → 0 / 0 → 0 / 0 → 0 | 6 / 6 / 3 |
| Gemma 3 12B IT | 3 / 4 / 5 | 0 → 1 / 0 → 1 / 0 → 3 | 6 / 6 / 2 |
| Llama 3.1 8B Instruct | 2 / 5 / 4 | 0 → 0 / 0 → 0 / 0 → 1 | 3 / 1 / 0 |

All **108** restricted responses cited only visible IDs. The decisive record appeared in **71** responses and accompanied the correct decision in **31**. Qwen cited it in **13 of 14** correct decisions, but all 14 gave a clause value that differed from the expected identifier. Every decision agreed with its unrestricted counterpart, yielding **37/108** correct actions and **33** wrongful clearances on each side. [Matched citation comparison](pilots/results/invoice_shift_dev_v5_citation_comparison.json)

## Research status and submission options

- **Activation probe.** Local extraction is verified. Training and validation fixtures, the confidence-and-text baseline, the activation-augmented detector, and the final comparison at 25% review are pending. The separate A/B holdout contains **40 cases in eight template families**. Its independent label review and scoring are pending. SHA-256 verified on November 12, 2026: `d1be0c34df8600132288024b6fd08e66e57862974dcda2a3d77de339f197062b`. [Reserved artifact](pilots/data/wrong_invoice_heldout_v1.json)
- **Invoice exception evaluation.** The observed comparisons are descriptive and use a small number of synthetic roots, often with one response per model and condition. Cases sharing a root are related observations. The current proposal calls for independent adjudication, frozen splits by transaction and template, paired intervals, and comparison against rules on the same inputs. The draft size of 160 development roots and 640 test roots and the five-point non-inferiority margin are planning assumptions. The verifier-guided cascade against random escalation on the exception task remains untested. [Current protocol](https://docs.google.com/document/d/1eUY7UUPMwI0O46tur4h9SZfdM9ZPTikSSYAbSiEDDZ4)
- **Venues.** NAACL 2027 SRW offers a four-page short research paper. The optional mentorship request is due **November 16, 2026**, and the paper and student-status proof are due **January 11, 2027**. RANLP 2027 lists **March 25** and **May 25** paper deadlines. FinNLP 2027 is the topical workshop for the financial-agent framing and lists its four-page short format with the direct deadline pending. BayLearn was mentioned in the kickoff as a local option. [NAACL SRW call](https://2027.naacl.org/calls/srw/) · [RANLP submissions](https://ranlp.org/2027/index.php/submissions/) · [FinNLP call](https://sigfintech.github.io/finnlp2027/call-for-papers.html)

## Reproducing saved results

Run these commands from the repository root. The replays use saved responses and require no API key. The local activation scripts use Apple Silicon and `mlx-lm==0.32.2` with the pinned Qwen weights.

```bash
python3 pilots/invoice_exception_eval.py baseline
python3 pilots/invoice_evidence_eval.py replay \
  --trace pilots/results/invoice_evidence_dev_v2_model_trace.jsonl
python3 pilots/invoice_shift_eval.py replay \
  --trace pilots/results/invoice_shift_dev_v3_model_trace.jsonl
python3 pilots/invoice_shift_eval.py replay --context attributes \
  --trace pilots/results/invoice_shift_dev_v4_attributes_trace.jsonl \
  --archive-trace pilots/results/invoice_shift_dev_v3_model_trace.jsonl
python3 pilots/invoice_shift_eval.py replay --context attributes --citation-choices \
  --trace pilots/results/invoice_shift_dev_v5_citation_choices_trace.jsonl \
  --unrestricted-trace pilots/results/invoice_shift_dev_v4_attributes_trace.jsonl \
  --unrestricted-trace pilots/results/invoice_shift_dev_v5_unrestricted_supplement_trace.jsonl
```
