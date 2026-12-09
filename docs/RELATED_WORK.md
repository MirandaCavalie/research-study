# Related work and venue rules (researched 2026-12-08)

[F] = the arXiv or Anthology page was fetched. [S] = seen in search results only, so check the authors before citing. The BibTeX is in `paper/refs.bib`.

## NAACL 2027 SRW rules

| Item | Finding | Source |
|---|---|---|
| Length | Short paper: 4 pages of content (+1 page when accepted). References and appendices are unlimited. | naacl27-srw.github.io, 2027.naacl.org/calls/srw/ |
| Limitations | The ARR CFP requires a "Limitations" section and desk-rejects papers without one. It goes before the references and does not count toward the page limit. Treat it as required. | aclrollingreview.org/cfp |
| Ethics | ACL Code of Ethics, plus the Responsible NLP checklist. The ethics discussion does not count toward the page limit. | aclrollingreview.org/cfp |
| Template | Official ACL style, unmodified, PDF, English. | SRW pages, ARR CFP |
| Anonymity | Double-blind: no names, affiliations, funding or acknowledgments. Self-citations go in the third person. | SRW pages |
| arXiv | The main conference has no anonymity period. The SRW pages say nothing about preprints, so ask the chairs before posting. | 2027.naacl.org/calls/main_conference_papers/ |
| Submission | OpenReview, Jan 11 2027 (AoE), direct submission only. | naacl27-srw.github.io |
| Archival | Authors choose archival or non-archival. A non-archival paper can go to any later venue except another SRW. The choice cannot be changed after acceptance. | SRW pages |
| Mentor | Cannot be a co-author. Thank them only in the camera-ready. | naacl27-srw.github.io |
| Dates | Notification Mar 8 2027, camera-ready Mar 15 2027. | naacl27-srw.github.io |

**Implication:** choose **non-archival** if we want a later FinNLP or RANLP version without substantial new work.

## Papers by theme

**A. CoT and explanation faithfulness**
- Turpin et al. 2023 (2305.04388) [F]: stated reasoning can hide the real cause of an answer.
- Li et al. 2026 (2605.11746) [F]: reasoning text continues after the answer is already fixed.
- Lanham et al. 2023 (2307.13702) [S].
- Chen et al. 2025 (2505.05410) [S].

**B. Citation and attribution faithfulness**
- ALCE, Gao et al. EMNLP 2023 [S].
- Liu et al. Findings of EMNLP 2023 [S]: 74.5% of citations support their sentence.
- AIS, Rashkin et al. CL 2023 [S].
- **Wallat et al. ICTIR 2025 (2412.18004) [S]: closest work.** Correct citations can be unfaithful, with up to 57% post-rationalized.
- Adlakha et al. TACL 2024 [S].
- Khan & Bhuyan 2026 (2609.23053) [F]: post-rationalized citations, which RLVR does not fix.
- **Abbas et al. 2026, "Cited but Unused" (2611.17161) [F]:** a similar title, so we must state the difference. Theirs is about claim provenance in RAG; ours is an action decision inside a harness.
- Liu et al. TACL 2024, "Lost in the Middle" [S]: relevant to the R factor.

**C. Self-correction and re-asking (placebo motivation)**
- Huang et al. ICLR 2024 [S].
- Kamoi et al. TACL 2024 [S].
- Self-Refine [F].
- Reflexion [S].
- Weatherhead et al. 2025 (2510.18254) [F]: second attempts repeat the same violations.

**D. Constrained decoding**
- Tam et al. EMNLP Industry 2024 [S].
- Schall & de Melo, RANLP 2025 [F].
- Ray 2026, "The Constraint Tax" (2605.26128) [F].

**E. Harness and agents**
- SWE-agent, NeurIPS 2024 [S].
- τ-bench (2406.12045) [F].
- **Tomar & Nangia, FinNLP 2026 [F]: a description-only control.** This is the template for our placebo.
- Also found but not added to the bib yet, because the authors are unknown: International Tool Calling Dataset (2603.05515) and When2Call (2504.18851).

**F. Finance**
- **Thokal, FinNLP 2026 [F]:** deterministic verification helps on one dataset and hurts on another, tested with McNemar.
- Coumarane, FinNLP 2026 [F]: "Valid but Wrong".
- Wang et al. 2025 (2506.17282) [F]: LLMs for financial audits.
- Whitehouse et al. 2025, "Better Bill GPT" (2504.02881) [F]: the closest task (invoice approval), but it reports only accuracy, with no asymmetric error cost.
- Ceccherini et al., FinNLP 2026 [F].
- Aluguvelly, FinNLP 2026 [F].

**G. Benchmark validity**
- Panda 2026, FinVerBench [F].
- Bean et al. NeurIPS D&B 2025 [S]: construct validity.
- Chiang & Lee, ACL 2023 [S]: LLMs as an alternative to human evaluation.

**Gap we can claim, "to our knowledge":** no paper on accounts-payable exception decisions that scores wrongful approvals with an asymmetric cost. We also found no placebo control for re-ask verification.

## Positioning

Wallat et al. show that correct citations can be unfaithful, but they stop at measuring it. Tomar & Nangia use a control to locate where a gain really comes from. Thokal shows that deterministic verification is dataset-dependent.

Our contribution: citation validity and decision correctness are separate properties of the harness. We test this factorially (retrieval × enum citations × four pre-action checks, including a placebo) on a task with gold decisions and an asymmetric cost for wrongful clearance.

## Reviewer objections to pre-empt

1. **"Synthetic, single domain."** Answer with the datasheet, the 50-case human and LLM agreement study, a Limitations section, and the validity citations (Panda, Bean).
2. **"The verifier leaks gold, or the gain is just the re-ask."** Answer with the placebo arm and the point that `consistency` never sees which source the policy designates (cite Huang, Kamoi, Weatherhead).
3. **"The enum null result is a constrained-decoding artifact."** Answer with the free-vs-enum comparison on decisions, the invalid-output rate, and reasoning being disabled (cite Tam, Schall, Ray).

## Statistical norms

FinNLP 2026 papers use one pass and temperature 0. They report McNemar (Thokal), pooled 95% CIs (Coumarane) and a multiplicity correction (Aluguvelly). Our design (McNemar, cluster bootstrap, Holm) is at or above that norm. This is based on abstracts only; the full PDFs were not checked.
