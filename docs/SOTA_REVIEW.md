# State-of-the-art review and critique (2026-12-08)

An independent reviewer pass, run alongside the main experiment. [F] means the page was fetched; [S] means it was seen in search results only, so verify the arXiv ID before citing.

## Four problems a reviewer will find

1. **Forced abstention confounds V.** `cite` and `consistency` end in a forced `NEEDS_REVIEW`, and `placebo` and `none` do not. Part of any drop in wrongful clearance rate (WCR) is free abstention. Always answering `NEEDS_REVIEW` gives WCR = 0.
   - Fix: add *block-only* (fail on turn 1 → `NEEDS_REVIEW`, no feedback) and *feedback-only* (turn 2 kept, never forced) arms, plus an always-`NEEDS_REVIEW` baseline. All are computable offline from the existing traces.
2. **The verifier encodes the generator's decoys.** `cite` rejects stale, future and wrong_* records by construction, so H2 and H3 are close to guaranteed by the design.
   - Fix: report errors by type (wrong source / decoy / decisive cited but wrong action / format) and say this plainly. Add a variant in which a decoy passes `cite`.
3. **`free` × `cite`/`consistency` may fail on format** (in the pilot, 0/107 free runs cited a valid ID).
   - Fix: report the invalid-ID rate and treat the C×V interaction as format-driven, or map quoted text back to IDs.
4. **Reasoning is off and the models are near chance** (pilot ≈ 34%). Add a thinking-on condition.

"Decisive record cited" is a weak metric when a model lists 3–6 IDs. Report the size and precision of the evidence set, and add a counterfactual test.

## New prior work to add (beyond RELATED_WORK.md)

- **Kim, Lee, Lee, "Cited but Not Causal", EMNLP 2026 main** (aclanthology 2026.emnlp-main.645) [F]. Counterfactual necessity/sufficiency audit of cited refusal reasons; 57.2% fail. **Must cite.** It is also the precedent for the counterfactual test.
- Pawar et al., "Necessary or Sufficient? Evaluating LLM Explanations With Behavioural Evidence" (2609.05385) [S]: enterprise decisions, cited factors vs. interventions.
- Du et al., "LedgerMind" (2607.28374) [F]: "phantom grounding", an evidence ledger with verify-and-repair.
- Salas, "Correct Is Not Governed" (2608.12761) [F]: provenance integrity in agentic workflows.
- Reddy et al., "Reason Less, Verify More: Deterministic Gates…" (2607.07405) [F]: the closest gate result (τ²-bench), but with no placebo, no citations and no small open models.
- LEANGUARD (2611.02332), PCAS (2602.16708), Z3 preconditions (2603.20449), Agentic Reference Monitor (2604.04035), company-policy guards (2507.16459), AgentSpec (2503.18666) [S]: runtime policy enforcement. A pre-action gate is therefore not novel by itself.
- OpenComputer (2605.19769) and "LLM-as-a-Judge Is Not an Oracle" (2609.02246) [S]: deterministic vs. judge verifiers. No head-to-head pre-execution gate comparison was found, so a judge arm would fill a real gap.
- **CFAgentBench (2606.22000) [F]:** a money-movement guard (stage the payment for human approval). Open models reach pass^1 0.67 vs. pass^5 0.38, so one sample overstates reliability.
- AgentAbstain (2607.10059) [F] and Agentic Abstention (2606.28733, NeurIPS 2026) [F]: abstention for agents, and "post-hoc abstention".
- FinNLP 2026 peers: DealTrace (1.52), MortarBench (1.10), CAST (1.26), CLAIR-Fin (1.41), Ulesov et al. (1.4) [S].
- Soften two claims: "no placebo for re-ask" (Tomar & Nangia and Weatherhead are close) and "no AP-exception work" (write "we are not aware of").

## Sharpest defensible claim

Citation validity and decision correctness dissociate. Constraining or validating citations does not reduce wrongful clearances; only a check that ties the action to the cited record's system-of-record state does, **and part of that gain is the forced-abstention fallback rather than the information in the check.** Use behavioral wording ("the action depends on"), not mechanistic wording.

Title risk: the "Cited but …" family is crowded. An alternative: *"Valid Citations, Wrong Actions: What Harness Checks Actually Reduce Wrongful Clearances in Small-Model Invoice Agents."*

## Recommended additions, by value per effort

| # | Addition | Cost |
|---|---|---|
| 1 | V decomposition: block-only and feedback-only arms (offline) | $0 |
| 2 | Trivial and abstention baselines, risk–coverage curve | $0 |
| 3 | Counterfactual test: flip the decisive record's disposition; delete the decisive record | a few $ |
| 4 | Cite-then-decide ordering ablation | < $1 |
| 5 | Thinking-on condition (Qwen3.5-9B, DeepSeek-V3.2) | $5–10 |
| 6 | Prefix-swap subset (the "Search index mention" shortcut) and free-form rewrite subset | small |
| 7 | LLM-judge verifier arm | $3–8 |
| 8 | Stronger open models (gpt-oss-120b, Qwen3-235B) on the baseline and best configs | $5–10 |
| 9 | Self-consistency (k=5) as an abstention baseline | $3–5 |

Statistics: McNemar on episodes ignores the correlation between arms of the same root. Make the cluster bootstrap the primary test, or aggregate by root.

Venue: borderline-positive as is (SRW 2025 accepted 89/145). It becomes accept-level with the V decomposition as the central figure, one causal test, one reasoning-on test, honest limitations, and H4/H5 plus the breadth models moved to the appendix. Choose **non-archival**.
