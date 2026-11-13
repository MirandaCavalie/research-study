# Topic proposals for the USF directed study

Miranda Cavalie · prepared for the meeting with George Williams · November 13, 2026

**Main target: NAACL 2027 Student Research Workshop** (San Francisco). The *Research Papers* category accepts work in progress with preliminary results. The format is a 4-page short paper plus proof of student status, due **January 11, 2027**. The optional mentorship request is due **November 16, 2026**.

**Ask for this meeting:** confirm NAACL SRW as the first target, pick the topic, and decide today whether to send the mentorship request by November 16.

**Recommendation:** Proposal A for NAACL SRW. A 4-page paper with preliminary results fits one clear question and one factorial experiment. B and C are follow-ups for RANLP, FinNLP or EASE after January.

## What the pilots already tell us

The pilots use 12–24 synthetic invoice cases, so treat these numbers as signals rather than results. Details are in [RESEARCH_SUMMARY.md](RESEARCH_SUMMARY.md).

1. **The harness changes outcomes more than the choice of model does.** Cutting the archive from 10 to 4 candidates moved Qwen3.5-9B from 8/24 to 12/24 correct actions. It also raised its wrongful clearances from 1 to 6. A harness change can make a model more accurate and less safe at the same time.
2. **Some harness changes improve form without improving decisions.** Restricting citations to the visible IDs raised complete justifications from 0 to 6 out of 108. All 108 decisions stayed the same, including 33 wrongful clearances.
3. **Rules beat the models on clean inputs, but they break on paraphrased policies.** Deterministic rules scored 24/24. The literal policy matcher abstained on all 12 paraphrases. LLMs earn their place on paraphrased or unstructured policy text, so the paper should focus there.
4. **Targeted escalation looks barely better than random so far.** Order-disagreement routing fixed 2 errors and introduced 1. Random routing fixed 1.5 and introduced 0.25 on average.
5. **Experiments are very cheap.** The 108-call comparison cost about $0.01 on OpenRouter. Scaling up is limited by case design and labeling, not by money.

**Caveat to resolve first:** Qwen cited the decisive record in 13 of its 14 correct decisions, yet scored zero complete justifications because its clause value never matched the expected identifier. The "0 justifications" finding could come from a scorer that is too strict. Before claiming it, we should check that scorer by hand on 20 responses.

## Proposal A — Harness ablation for small open-weight agents (recommended)

**Question.** Which harness components make small open-weight models take *grounded* actions, meaning the correct action backed by the decisive evidence, and which ones only make the output look grounded?

**Design.** Keep the task, the policy and the cases fixed, and vary the harness in a 2×2×2 factorial:

| Factor | Off | On |
|---|---|---|
| Retrieval filter | Full archive | Top-4 composite-key retrieval |
| Citation constraint | Free text | JSON enum of visible IDs |
| Pre-action verifier | None | Deterministic check that the cited record supports the cited clause; on failure, one retry, then forced `NEEDS_REVIEW` |

Run it on 4–5 open-weight models through OpenRouter: Qwen3.5-9B, Gemma 3 12B, Llama 3.1 8B, plus one larger open model such as DeepSeek V3.2 or a larger Qwen as a ceiling. Rules serve as the oracle on structured inputs. Include the three versions we already have (reference, missing ID, paraphrased policy).

**Primary metric.** Wrongful clearances, meaning `CLEAR` when the correct answer is `HOLD` or `NEEDS_REVIEW`. **Secondary metrics:** correct actions, grounded actions, unnecessary reviews, tokens and cost.

**Scale.** About 80–100 synthetic roots, with templates split between development and test, and 3 samples per configuration. That is roughly 30–40k calls at under $50 total. Report paired differences with intervals clustered by root.

**Expected contribution.** A matched measurement of which harness components actually reduce unsafe actions in small open models, and which only improve citation form. Pilot findings 1 and 2 suggest the answer is not obvious, so a negative result is still publishable.

**Fit for NAACL SRW.** It is an NLP question at its core: grounded generation, citation faithfulness, and robustness to paraphrased instructions, all in small open-weight models. One factorial table and one figure fit in 4 pages, and preliminary results are acceptable. It reuses nearly all existing code (`invoice_shift_eval.py`). If it is not accepted, or if we extend it, it can go to FinNLP (financial agents) or EASE (harness design).

**4-page outline.** (1) Introduction: small open models acting on financial evidence, and why the harness matters. (2) Task and data: three actions, synthetic roots, and the reference, missing-ID and paraphrase versions. (3) Harness factors and models. (4) Results: wrongful clearances and grounded actions by factor, with matched intervals. (5) Limitations: synthetic data, a single domain, and rules as the upper bound.

**Risks.** The synthetic task could look as if it was built for rules to win. To address that, put the paraphrase and unstructured-memo conditions at the center and describe rules as the structured-input upper bound.

## Proposal B — Budgeted escalation: when should a small open model ask for help?

**Question.** With a fixed escalation budget (for example 10%, 25% or 50% of cases), which signal best decides when a small open model should hand a case to a larger model or a human?

**Signals compared at equal budget.** Random escalation; the model's own `NEEDS_REVIEW`; disagreement when the record order is swapped; the verifier failing (from A); and the token-probability margin on the action.

**Metrics.** Wrongful clearances that remain, cost per case, and the coverage-versus-risk curve across budgets.

**Fit.** FinNLP, RANLP (March 25 or May 25). It is a natural second paper that reuses A's cases and verifier. RouteLLM and Verification Portfolios are the closest prior work, so the angle is the financial-action setting with evidence held fixed, not routing in general.

**Risk.** The pilot hints that targeted signals may barely beat random. That is still a useful finding, but it should be framed as such from the start.

## Proposal C — Do hidden states flag wrongful clearances? (optional interpretability thread)

**Question.** Can a linear probe on a small open model's activations predict wrongful clearances on unseen template families better than a baseline that sees only confidence and text?

**What exists already.** Local activation capture on Qwen3-1.7B (MLX) is verified, and capture does not change the logits. A 40-case holdout across 8 template families is frozen with a hash.

**What is missing.** Hundreds of labeled cases for training, the text-plus-confidence baseline, and the comparison at 25% review. This is closest to George's interest in SAEs. The probe can also become one more escalation signal in B.

**Fit.** BayLearn (abstract-length, local), or as a section in B. On its own it is riskier for January, because the data size is small and the detector is not built yet.

## Alternative if George prefers to drop finance

**Same open model, different agent harness.** Run 2–3 open-weight models on a fixed subset of a public tool-use benchmark (a τ-bench–style task) through 2–3 lightweight harnesses, and attribute performance differences to the harness rather than the model. This is closest to the "agents + harness + open models" framing. It also has more competition and needs more engineering, and it does not reuse the current pilots.

## Venues and timing

| Venue | When to choose it | Deadline and format | Best match |
|---|---|---|---|
| **NAACL 2027 SRW** (San Francisco), **main target** | A student paper with one bounded experiment. *Research Papers* accepts work in progress with preliminary results. | 4-page short plus proof of student status. Mentorship request **Nov 16, 2026**; paper **Jan 11, 2027**. [Call](https://2027.naacl.org/calls/srw/) | A |
| **RANLP 2027** (Varna, Bulgaria) | If the central question is *when a small model is enough*. The call names SLMs, efficiency and evaluation. | 6-page short. Submission **Mar 25** or **May 25, 2027**; abstract registration 10 days before each. [Topics](https://ranlp.org/2027/) · [Submissions](https://ranlp.org/2027/index.php/submissions/) | B, or A extended |
| **FinNLP 2027** (ACL workshop) | If the center is a financial agent deciding with incomplete evidence (tool use, evaluation, agent safety). | 4-page short. Deadline to be announced. [Call](https://sigfintech.github.io/finnlp2027/call-for-papers.html) | A or B |
| **EASE 2027 – Short Papers and Emerging Results** | If the contribution is how the harness was designed and evaluated, for example adding a pre-execution check with the model held fixed. | Abstract **Feb 22**, paper **Mar 1, 2027**. [Dates](https://conf.researchr.org/dates/ease-2027) | A, harness framing |

**Sequence:** NAACL SRW in January with A. Then, during the course, EASE (March 1) with A from the harness-engineering angle, or RANLP (March 25 / May 25) with B. FinNLP once its deadline is published. Each venue's dual-submission policy needs to be checked before resubmitting the same work.

The directed study itself runs from January 25 to May 13, 2027, with the proposal and venue choice due March 5. Targeting NAACL SRW means doing most of A before the course starts, between now and January 11.

## Plan for A if we target January 11

| Week | Work |
|---|---|
| Nov 16 | Send the NAACL SRW mentorship request. Check the justification scorer by hand. |
| Nov 17–30 | Expand to about 100 roots, split templates, implement the verifier, and freeze the protocol. |
| Dec 1–14 | Run the factorial on 4–5 open models; get independent labels on a sample. |
| Dec 15–31 | Analysis, figures, and the first draft. |
| Jan 1–11 | Revise with George, then submit. |

## Questions for George

1. Keep the finance and invoice setting, or move to a general agent benchmark?
2. Do we send the NAACL SRW mentorship request by November 16? Can you sign off as advisor on the January 11 timeline?
3. How central should interpretability be: a core part (C) or an add-on?
4. Who can label cases independently, and do we have compute or budget beyond OpenRouter?
