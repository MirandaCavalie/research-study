# Validity audit of v1 (2026-12-08)

An independent read-only audit, run against a mid-run snapshot of 911 of the 6,912 units. Because of B1–B3, the v1 main run was stopped at 1,125 units and archived as `runs/main-v1-leaky/`. It is kept as development evidence only.

## Blockers

- **B1. Free citations fail on format.** Under `C=free`, 0–1.6% of turn-1 answers cite valid IDs; models quote text instead. As a result, `cite`/`consistency` × `free` force abstention 98–100% of the time, H1's citation gain is guaranteed by format alone, and H2 cannot be tested under `free`. Free-vs-enum decisions changed in only 4 of 481 pairs.
- **B2. Forced abstention is scored as correct and drives much of the effect.** In the enum condition, `consistency` forces `NEEDS_REVIEW` 61% of the time. Of the 60 wrongful clearances it removed, 51 were removed by the forced override, not by the model's own answer. WCR: `none` 18.9% → `consistency` model's own answer 8.4% → final 3.4%. Accuracy: 28.2% → 43.9% → 51.5%.
- **B3. Label-frequency leak.** Within each source, the current record's disposition is the only label that appears once among that source's six records. A rule that never reads the policy scores 67.2% (WCR 8.9%) and is guaranteed correct on 99 of 288 episodes. Generator: `benchmark/generate.py:77-88`.

## Should-fix

- **S1.** Once the decisive record is cited, `consistency` is a gold oracle for the decision. If the cited source is wrong, the check is blind. We must state this exactly and report the "oracle zone" (decisive cited but the check fails) per model.
- **S2.** "Cited-but-wrong" is mostly a stale-record error. In 71% of cases the decision matches a co-cited non-decisive record; only 10% cite the decisive record alone and still contradict it. Split the metric, and add a "decision follows the cited record" rate.
- **S3.** Episode-level McNemar ignores the root clustering (127 of 156 roots have all three arms agree). Use a root-level sign-flip permutation test.
- **S4.** Holm families are too large (48–72 tests). H1 is a null claim, so test it with TOST. Define the families as primary contrasts per DESIGN.
- **S5.** The paraphrases are weak: a bag-of-words overlap rule gets 90.6% overall and 84% on the paraphrase arm.
- **S6.** A run can end with incomplete slots and the analysis still runs silently. ValueError is not treated as transient.
- **S7.** Llama answers `NEEDS_REVIEW` 94% of the time; Gemma's enum accuracy (20.6%) is below chance. Report the results with and without these models.
- **S8.** The checks break correct answers: 45 of 447 enum turn-1 answers were correct but failed `consistency` (16 because of `missing`).
- **Minor.** Decoys are fully identifiable by the "Search index mention" prefix. Annotators ran with `free`, so they need `enum`. A forced row keeps the model's citations.

## Verified correct

- Turn 1 is shared across V with identical prompts.
- The filtered view contains the decisive record in 288 of 288 episodes.
- The enum equals the visible IDs.
- The checks never read the gold source, decision or decisive ID.
- 100% of responses come from the pinned provider, with 0 reasoning tokens.
- There are no duplicate rows, and all 43 unit tests pass.
