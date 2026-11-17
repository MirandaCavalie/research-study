# USF directed study: progress update

Miranda Cavalie · for George Williams · November 16, 2026

## TL;DR

- I'm testing whether **small open-weight models** can make a common finance decision: what to do with a problem invoice, backed by evidence.
- **Main finding so far:** small models can be made to *look* evidence-based without actually *deciding* based on evidence. When I forced citations to real document IDs, the citations improved, but not a single decision changed, and 33 wrongful approvals remained.
- **Proposed paper:** a harness ablation titled *"Cited but Not Grounded"*, targeting the **NAACL 2027 Student Research Workshop** (4 pages, due Jan 11, 2027).
- Everything so far uses **synthetic development data**, so these numbers are signals, not results yet.

## 1. The task

Each case is a fake invoice with a problem. I generate the invoices with a script, so the correct answer is always known. The model must:

1. Choose one of three actions:
   - `CLEAR`: the evidence supports paying.
   - `HOLD`: a policy rule blocks payment.
   - `NEEDS_REVIEW`: there is not enough evidence, so send it to a human.
2. Cite the policy clause and the record that proves the decision.

The metric I care most about is **wrongful clearances**: the model says `CLEAR` when it should have held the invoice or escalated it. In finance, that is the costly mistake.

## 2. Models

| Role | Models | Where they ran |
|---|---|---|
| Main small open models | Qwen3.5-9B, Gemma 3 12B IT, Llama 3.1 8B Instruct | OpenRouter |
| Local model (for activation capture) | Qwen3-1.7B, MLX 4-bit | My laptop (Apple Silicon) |
| Comparison | DeepSeek V3.2, Claude Sonnet 4.6 | OpenRouter |

**Routing:** I pin the provider and precision for each model so that runs are comparable. Qwen runs on PrimeIntellect, Gemma on DeepInfra and Llama on CoreWeave, all in BF16. The provider is logged on every response. The escalation logic between models is my own code, not OpenRouter's auto-routing.

**Cost:** 108 calls cost about $0.01, and 120 calls including Claude cost about $0.04. I estimate the full proposed experiment at about 36k calls and under $50.

## 3. What I tried and what happened

| # | Experiment | Result |
|---|---|---|
| 1 | **Pick the right invoice.** Two near-identical invoices; the model picks the one that matches. Each case shown in both orders. | The local Qwen3-1.7B got 16/24 right but was consistent across both orders for only 4 of 12 pairs. Qwen3.5-9B, DeepSeek V3.2 and Claude each got 40/40, so the task was too easy for them. |
| 2 | **Harder cases with arithmetic**, plus escalating disagreements to Claude. | Qwen made 13 errors and Claude 8. Escalating 5 cases chosen by order disagreement fixed 2 and broke 1. Random escalation fixed 1.5 on average, so targeted escalation was barely better than random. |
| 3 | **Three-action task** (`CLEAR` / `HOLD` / `NEEDS_REVIEW`) and a deterministic rules baseline. | Rules scored 24/24 on clean, structured data. The best shortcut heuristic made 8 wrongful clearances. |
| 4 | **Show fewer documents** (top 4 instead of all 10). | Qwen went from 8/24 to 12/24 correct, but its wrongful clearances rose from 1 to 6. Claude improved from 10/24 to 14/24. Better accuracy came with less safety. |
| 5 | **Messier inputs**: remove the lookup ID, or paraphrase the policy. | Retrieval by site, date and quantity still found the right record in 12/12 cases. The literal rules couldn't handle the paraphrased policy (abstained 12/12), which is where an LLM should help. The small models still got only about 1 in 3 actions right. |
| 6 | **Force citations to visible IDs** with a JSON enum. | Complete justifications rose from 0 to 6 out of 108, while every decision stayed identical: 37/108 correct and 33 wrongful clearances, before and after. |

The local activation capture works without changing the model's outputs, but the probe detector is not built yet.

**Caveat:** Qwen cited the right record in 13 of its 14 correct decisions, yet scored zero "complete justifications" because the clause field didn't match the expected identifier. I need to audit the scorer by hand before claiming the zero result.

## 4. Proposed paper

**Working title:** *Cited but Not Grounded: Which Harness Components Make Small Open-Weight Models Act on Evidence?*

**Question:** Which parts of the harness reduce wrongful clearances, and which only make the output look grounded?

**Design:**
- **Harness factors (2×2×2):**
  - retrieval filter (full archive vs. top 4)
  - citations (free text vs. restricted to visible IDs)
  - deterministic pre-action verifier (none vs. on). The verifier checks that the cited record supports the cited clause; on failure, the model gets one retry, then the case is forced to `NEEDS_REVIEW`.
- **Controls:** a placebo verifier that only says "re-check your evidence", and a bare prompt with no harness.
- **Data:** about 300 test episodes, split by template, with 3 samples per configuration.
- **Models:** the 3 small open models plus one larger open model as a ceiling. Rules serve as an oracle on structured inputs.
- **Analysis:** McNemar tests per factor, bootstrap CIs clustered by invoice, and a "fixed vs. broke" count per component.
- **Validity:** a scorer audit, 50 cases labeled blind by a second person, and a release of the dataset and code.

**Hypotheses:**
1. Constraining citations improves how grounded the output looks, but not the decisions.
2. A deterministic verifier reduces wrongful clearances, at the cost of more reviews.
3. Retrieval filtering raises accuracy but can raise wrongful clearances.

## 5. Venues

I reviewed papers accepted in recent editions of each venue.

| Venue | Deadline | Fit |
|---|---|---|
| **NAACL 2027 SRW** (main target) | Jan 11, 2027 · 4 pages | Accepted 61% of submissions in 2025. Preliminary results are allowed. |
| **FinNLP 2027** (ACL workshop) | To be announced | FinNLP 2026 accepted several papers very close to ours, such as a deterministic-verification ablation and a "do tools matter or just their descriptions?" control study. Good home for the follow-up. |
| **RANLP 2027** | Mar 25 / May 25 · 6 pages | Applied work with small models, so a lower bar. Does not allow concurrent submissions. |
| **EASE 2027** | Mar 1 · 6 pages | Only fits if framed as harness engineering. |

## 6. Other directions

- **B. Budgeted escalation:** at a fixed review budget, which signal best decides when a small model should hand off to a larger model? Compared against random escalation. Second paper for FinNLP or RANLP.
- **C. Activation probe:** do hidden states flag wrongful clearances better than confidence and text? Better used as one more signal inside B.
- **D. Fine-tuning vs. harness:** following your Fireworks suggestion, fine-tune or RL a larger open model on the curated dataset and compare it with the harness-only approach. This would also test your concern about PEFT and catastrophic forgetting in finance, for example by checking general ability before and after.

## 7. Next steps

1. Audit the justification scorer.
2. Scale to about 100 invoice roots and implement the verifier and placebo.
3. Freeze the protocol, then run the full experiment.
4. Get 50 cases labeled blind.
5. Draft the paper for Jan 11.
6. Explore Fireworks fine-tuning in parallel.

## Questions for you

1. Does the "cited but not grounded" framing work for you as the main paper?
2. Could you, or someone you know, label 50 cases blind?
3. Should fine-tuning be part of the first paper, or a follow-up?
