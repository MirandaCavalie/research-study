# State-of-the-art update and bib verification (2026-12-10)

This was a read-only researcher pass. **[F]** means the abstract page was fetched; **[S]** means the paper was seen in search results only, so do not cite it before fetching. Numbers come from abstracts, not PDFs.

## Bib verification

All 7 entries added on 2026-12-08 are real papers. Five had placeholder titles or author lists, and these were fixed in `paper/refs.bib`:

- `kim2026citednotcausal`: full author names and pages 14854–14877.
- `reddy2026reasonless`, `srivastava2026cfagentbench`, `liu2026agentabstain`, `du2026ledgermind`: full titles and authors.
- `luo2026agentic`, `salas2026governed`: full author names.
- `wallat2025correctness`: arXiv 2412.18004 added.

The other entries were checked and are OK. Entries added today that still carry `note={VERIFY ...}` lack first names or full titles.

Claims in `main.tex` that misdescribed papers were fixed in the related-work section:

- **Kim:** refusal reasons "often fail a necessity or sufficiency test." The draft said they are "not causal."
- **CFAgentBench:** staging payments for approval is a grading criterion there, not evidence that it is a standard guard.
- **Reddy:** read-only gates on τ²-bench, not policy engines.
- **Ceccherini:** invoice categorisation, not review.

## New closest work

### Counterfactual dependence on cited evidence

These papers make "cited but not causal" **known** for verdicts and answers:

| Paper | What it shows | Relation to us |
|---|---|---|
| Sadhu, Arora, Seth 2026, "Cited but Not Consulted", 2610.12361 [F] | Legal chain of thought: swapping the cited authority changes the verdict only 0–77% of the time, depending on the dataset. Scale does not close the gap. | Same finding in another domain. |
| Deng et al. 2026, CIKM, 2609.08943 [F] | Fact-checkers rely more on parametric knowledge than on the evidence given. | Same ablation method. |
| Pawar et al. 2026, 2609.05385 [F] | Frontier models' cited factors correlate only weakly with measured influence. | Covers frontier models, but on decisions, not agents. |

Gap that remains: counterfactual edits on agent **actions** with gold labels, for competent reasoning models. Hedge it as "to our knowledge."

### Code resolves the record, the LLM interprets

This idea is **not novel**:

| Paper | What it shows | Relation to us |
|---|---|---|
| Reddy & Challaram 2026, 2606.01435, COLM workshop [F] | Separates evidence extraction from the freshness policy. Most of the gain comes from the decomposition; the freshness operator adds about 0–2 pp. | **Our resolver arm needs a control that separates "selection" from "decomposition."** |
| PolicyGuard 2606.32004 [F] | LLM extracts atoms; a symbolic evaluator applies the rules. | Same architecture on NDAs. |

Versioned or stale documents mislead models: TIDE (2608.08512, best accuracy 68.5%, version from an implicit date 59.7%) [F] and Stale-Document Poisoning (2609.31342, 30–37% of answers changed) [F].

### Abstention by self-consistency

| Paper | What it shows | Relation to us |
|---|---|---|
| Mehta 2026, ICML workshop, 2602.11619 [F] | Agreement over 3 runs: 87–88% accuracy at 54–62% coverage. | The generic idea is not novel. |
| Sethi 2026, 2611.21651 [F] | Warns that small samples cannot resolve differences between methods. | Power concern for our comparison. |
| Zhang et al. 2026, 2610.16318 [F] | Compares methods by risk at matched coverage. | The evaluation framing to use. |

Gap that remains: cost-aware risk–coverage on invoice decisions.

### Finance agent benchmarks

These weaken the claim "no AP work":

| Paper | What it shows | Relation to us |
|---|---|---|
| FinalityBench, Sharma 2026, 2609.04706 [F] | Conflicting payment and ledger states, scored by monetary loss. A hand-written runtime gate reaches 85.4%; LLMs lose about twice the money. | **Strongest competitor.** |
| DeputyBench, Zhao & Lin 2026, 2611.13355 [F] | Contextual authorization; its running example is an accounts-payable payee check. | Nearest AP-like decision benchmark. |
| FORCE-Bench 2607.19409 [F] | Enterprise finance queries. | Not exception decisions. |

## Novelty verdict

**Known:**
- Cited evidence does not drive the verdict.
- Deterministic gates help.
- The LLM can extract while code applies the policy.
- Consistency works as an abstention signal.
- Stale documents mislead models.

**Plausibly novel** (hedge each with "to our knowledge"):
- The gate decomposition into format, information and forced abstention (placebo, block-only, feedback-only arms).
- Constrained citations change zero decisions.
- Asking for evidence before the decision raises wrongful clearances.
- LLM-judge gate versus deterministic gate on the same task.
- Only reasoning models use gate feedback as information.
- Cost-aware risk–coverage on invoice decisions.
- Counterfactual edits on actions for reasoning models.

**Sharpest framing:** "what looks like evidence-based correction is mostly abstention." Lead with the block-only and feedback-only decomposition and a risk–coverage comparison against self-consistency and always-escalate baselines. Use counterfactual insensitivity as supporting evidence, not as the headline.

**Likely reviewer objections:**
1. Counterfactual insensitivity is already known (Sadhu, Deng, Kim, Pawar). Answer: we study actions, a harness and reasoning models.
2. Code resolution is standard, and the gain is only decomposition (Reddy & Challaram, PolicyGuard). Answer: add a selection-vs-decomposition control and matched-coverage baselines.
3. The benchmark is synthetic, the verifier encodes the decoys, and the models are near chance. Answer: competent models, errors by type, and a decoy-passing variant.

## Not checked

- `main.tex` cite sites outside the related-work section.
- PDFs: only abstracts were read.
- The [S] runtime-policy papers listed in `SOTA_REVIEW.md`.
