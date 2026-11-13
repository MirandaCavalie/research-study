# Venue benchmark and revised proposal

Miranda Cavalie · for the meeting with George Williams · November 13, 2026

This document checks our topic proposals ([Topic Proposals](TOPIC_PROPOSALS.md)) against papers that the target venues accepted in recent editions. It then revises the recommended proposal so that it meets that bar. The paper lists come from the ACL Anthology and conference pages, read at abstract level. The six FinNLP 2026 papers cited below were checked directly on their Anthology pages.

## Bottom line

- **Most viable: Proposal A, reshaped as a "looks grounded vs. is grounded" study.** It is the closest match to what these venues accept. FinNLP 2026 published several short single-question diagnostic papers of exactly this kind, with 100–900 items, 1–11 models, and McNemar tests or confidence intervals.
- **Main target stays NAACL 2027 SRW.** It is the most accessible venue: NAACL 2025 SRW accepted 89 of 145 papers (61%). ACL 2025 SRW was more selective at 32%, and EACL 2026 SRW at about 42%.
- **The current pilot is below the bar.** It has 12 roots, one response per condition and no significance tests. To be competitive we need about 300 matched episodes, paired tests, a control condition and a released dataset. All of that fits between now and January 11.
- **B is a good second paper for FinNLP 2027.** C is the weakest option for these venues.

## What the venues accept

| Venue | Acceptance | What accepted papers look like | Bar for us |
|---|---|---|---|
| **NAACL / ACL SRW** | NAACL 2025: 61% (89/145). ACL 2025: 32% (104/323). EACL 2026: ~42%. | Student papers with one clear question. Many evaluate LLM prompting, structured output or agents with 1–3 models. Small synthetic datasets appear (e.g. ACL 2025 SRW papers on small-LM structured output and LLM-controlled agents). Preliminary results are allowed in *Research Papers*. Review is double-blind on OpenReview; short papers get 4 pages plus 1. | A clean question, a sound design and an honest limitations section. The mentorship program (request by Nov 16) reviews the draft before submission. |
| **FinNLP** (2026 at EMNLP; 2027 at ACL, Kyoto) | 2025 Suzhou edition: 17/31 (~55%). 2026: 67 papers. | Many short diagnostic papers in 2026, often by a single author: a verifier ablation on FinQA/TAT-QA (873/718 items, McNemar), a tool-description control (six configurations, p-values), a plan-validity benchmark (11 models, 585 items, 95% CIs), and fixed-budget evidence routing (708 contracts, multiplicity correction). | Our exact genre. Rigor has been rising: significance tests, controls, "fixed vs. broke" counts and accepted null results. |
| **RANLP 2027** | Not published. 2025 had 166 papers. | Applied work, often with small or quantized open models on-premises, a few hundred items, and little statistical testing. We found no paper on agents or escalation cascades. | The lowest bar and a good fallback. RANLP forbids concurrent review elsewhere. |
| **EASE 2027 Short / Emerging Results** | Not published. | Accepted papers concern software artifacts (code, PRs, tests). The closest is *Hallucination Inspector* (2026), a static verifier for LLM-generated code. It is 6 pages including references, ACM format. | Our task is only in scope if framed as harness engineering. A reviewer may call it off-topic. |

## Closest prior work: what to cite and how we differ

| Paper | What it did | How we differ |
|---|---|---|
| [What Deterministic Verification Actually Fixes in Financial QA](https://aclanthology.org/2026.finnlp-1.16/) (FinNLP 2026) | Two post-hoc correction rules on Mistral-7B. They hurt FinQA (37% → 16%) and helped TAT-QA (26% → 31%). | It corrects numeric answers after the fact. Our verifier gates an action before release and can force `NEEDS_REVIEW`. We measure wrongful releases, not answer accuracy. |
| [Do Tools Matter, or Just Their Descriptions?](https://aclanthology.org/2026.finnlp-1.54/) (FinNLP 2026) | GPT-5 with six tool configurations. A description-only control matched the full tools, so the gain came from the descriptions. | It is the model for our design: we add a placebo control to separate real grounding from its appearance. We use small open models and a decision task. |
| [Valid but Wrong](https://aclanthology.org/2026.finnlp-1.40/) (FinNLP 2026, short) | 11 LLMs, 585 plans. 15.2% of syntactically valid plans broke basic finance invariants. | Same "valid but wrong" idea. In our case, citations are valid while the decisions are wrong. |
| [Evidence Routing at a Fixed Article-Exposure Budget](https://aclanthology.org/2026.finnlp-1.30/) (FinNLP 2026) | Fixed-budget evidence routing across 3 models on 708 contracts. Only one model kept its gain after multiplicity correction. | Precedent for Proposal B's equal-budget design. |
| [SpendSight](https://aclanthology.org/2026.finnlp-1.14/) (FinNLP 2026) | Seven quantized sub-3B models doing finance tool calls, 115 test cases, with latency and RAM. | Shows that small models and about 100 cases are acceptable when cost is reported. |
| [Where A Small Language Model Helps in Invoice Categorisation](https://aclanthology.org/2026.finnlp-1.17/) (FinNLP 2026) | Small models assigning invoices to general-ledger codes. | Same domain, different task: classification rather than evidence-grounded decisions. |
| [The Hidden Cost of Structure: Constrained Decoding](https://aclanthology.org/2025.ranlp-1.124/) (RANLP 2025) | Constrained decoding across 11 models. | Relevant to restricting citations to an ID list. |

**Novelty check:** none of these papers studies whether the *decision* of a small open model is grounded in the cited evidence when the harness changes. Our pilots already contain the hook. Restricting citations raised complete justifications from 0 to 6 out of 108, while the 33 wrongful clearances stayed exactly the same.

## Revised Proposal A

**Working title:** *Cited but Not Grounded: Which Harness Components Make Small Open-Weight Models Act on Evidence?*

**Question.** For small open-weight models deciding whether to release an invoice exception, which harness components reduce wrongful releases, and which only make the output look grounded?

**Hypotheses (preregister before the full run):**
- H1: Constraining citations raises citation validity but does not reduce wrongful clearances.
- H2: A deterministic pre-action verifier reduces wrongful clearances, at the cost of more unnecessary reviews.
- H3: Retrieval filtering raises accuracy but can raise wrongful clearances. (Pilot: Qwen went from 1 to 6.)

### Experiment design

```
Synthetic invoice roots (≈100, split by template into 30 dev / 70 test)
  × 3 versions: reference · missing lookup ID · paraphrased policy
  × 4 target actions balanced → ~300 test episodes
        │
        ▼
Harness configuration (2×2×2 factorial + 2 controls)
  F1 Retrieval:   full archive  | top-4 composite-key
  F2 Citations:   free text     | enum of visible IDs
  F3 Verifier:    none          | deterministic pre-action check
                                  (cited record must support cited clause;
                                   1 retry, then forced NEEDS_REVIEW)
  Control P:      placebo verifier ("re-check your evidence", no check)
  Control 0:      bare prompt, no harness
        │
        ▼
Models (OpenRouter, pinned provider + BF16, temperature 0, 3 samples)
  Qwen3.5-9B · Gemma 3 12B · Llama 3.1 8B  (+ one larger open model as a ceiling)
  References: rules oracle on structured fields · always-NEEDS_REVIEW
        │
        ▼
Scoring (frozen before test run)
  Primary:   wrongful clearance rate
  Secondary: correct action · grounded action · unnecessary review ·
             citation validity · tokens · cost · latency
```

### Analysis that matches the venue bar

- Paired comparisons within each episode. McNemar tests per factor, and bootstrap 95% CIs clustered by root, as the FinNLP 2026 papers report.
- A "fixed vs. broke" count for each component, as the deterministic-verification paper reports.
- Holm correction across the three main hypotheses.
- One main table (factor effects per model) and one figure (wrongful clearance vs. unnecessary review per configuration).

### Validity work reviewers will ask for

1. **Check the scorer before scaling.** In the pilot, Qwen cited the decisive record in 13 of its 14 correct decisions but still scored zero justifications. Audit 20–30 responses by hand and fix the clause-matching rule if it is too strict.
2. **Human-validated slice.** A second person (George or a classmate) labels 50 test episodes blind, and we report agreement. This answers the "synthetic only" criticism.
3. **Placebo control.** It rules out the explanation that the verifier helps only because it adds a reminder to the prompt.
4. **Release.** Dataset, harness code and traces in an anonymized repo, with a data statement.

### Cost and schedule

About 300 episodes × 10 configurations × 4 models × 3 samples ≈ 36k calls. The pilots cost about $0.0001 per call, so the main run should cost under $50 even with the larger model.

| Dates | Work |
|---|---|
| Nov 13–16 | Agree on the topic with George. Send the NAACL SRW mentorship request. Audit the scorer. |
| Nov 17–30 | Generate about 100 roots with a template split. Implement the verifier and placebo. Freeze the protocol and hypotheses. |
| Dec 1–10 | Dev run, then the frozen test run. Human labels on 50 episodes. |
| Dec 11–24 | Analysis, the main table and figure, and a draft to the mentor. |
| Dec 26 – Jan 11 | Revise with George and the mentor, then submit. |

### 4-page paper plan

| Section | Space | Content |
|---|---|---|
| Introduction | 0.5 page | Small open models acting on financial evidence. The "cited but not grounded" gap and three contributions. |
| Related work | 0.4 page | Financial verification and tool ablations (FinNLP 2026), citation faithfulness, constrained decoding, routing. |
| Task and data | 0.7 page | Three actions, root and version design, splits, human-validated slice. |
| Harness and setup | 0.6 page | Factors, controls, models, providers, scoring. |
| Results | 1.3 pages | Main table, trade-off figure, fixed vs. broke counts, and per-version results (paraphrase, missing ID). |
| Discussion and limitations | 0.5 page | Synthetic data, one domain, rules as the upper bound on structured fields, provider variance. |

## Other proposals after the benchmark

| Proposal | Viability for these venues | Verdict |
|---|---|---|
| **A. Harness ablation (revised)** | High for NAACL SRW and FinNLP. Strong precedent in the genre and a clear gap. | **Do this one first.** |
| **B. Budgeted escalation** | Medium-high for FinNLP 2027 and RANLP. There is a precedent for fixed-budget designs. The pilot hints that targeted escalation is close to random, which would be an accepted null result if it is well measured. | Second paper, reusing A's cases and verifier. |
| **C. Activation probe** | Low-medium. We found no SRW or FinNLP precedent, the data is small, and the detector is not built. | Keep as an add-on: the probe can become one more escalation signal in B. |
| **Alternative: general agent benchmark** | Medium. It fits George's "agents + harness + open models" framing best, but it has heavy competition and reuses none of the pilots. | Only if George wants to leave finance. |

## Submission sequence and caveats

1. **NAACL 2027 SRW (Jan 11):** revised A.
2. **FinNLP 2027 (deadline to be announced) or RANLP 2027 (Mar 25 / May 25):** B, or an extended A. **Before reusing A, check whether NAACL SRW is archival.** If it is, a later paper must add substantial new work. RANLP forbids concurrent review elsewhere.
3. **EASE 2027 (Mar 1):** only with a harness-engineering framing, and only if it does not conflict with the other submissions.

## Sources

- NAACL 2027 SRW call: <https://2027.naacl.org/calls/srw/> · NAACL 2025 SRW front matter: <https://preview.aclanthology.org/moar-dois/2025.naacl-srw.0.pdf> · ACL 2025 SRW report: <https://www.aclweb.org/adminwiki/index.php/2025Q3_Reports:_Student_Research_Workshop_Chairs> · EACL 2026 SRW front matter: <https://aclanthology.org/2026.eacl-srw.0.pdf>
- FinNLP 2027 call: <https://sigfintech.github.io/finnlp2027/call-for-papers.html> · FinNLP 2026 volume: <https://aclanthology.org/2026.finnlp-1/> · FinNLP 2025 (Suzhou): <https://aclanthology.org/2025.finnlp-2.0.pdf>
- RANLP 2027 submissions: <https://ranlp.org/2027/index.php/submissions/> · RANLP 2025 volume: <https://aclanthology.org/volumes/2025.ranlp-1/>
- EASE 2027 track: <https://conf.researchr.org/track/ease-2027/ease-2027-short-papers-and-emerging-results> · Hallucination Inspector: <https://arxiv.org/abs/2604.20202>
