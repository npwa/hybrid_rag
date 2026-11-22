# HYR-14: Gold set checks retrieved sources, not answer correctness

- **Severity:** Low-Medium
- **Status:** Open
- **Component:** `console/gold.py`, `scripts/run_gold_set.py`, `config/gold_questions.yaml` (git-ignored)

## Impact
The gold set passes when an expected document is among the top results. It cannot see a wrong answer built from the right documents, nor an answer
contaminated by unrelated excerpts (HYR-13). The 2026-11-13 audit of all 17 questions found four answers that look doubtful although their sources passed:
g06 (two amounts reported under one invoice number), g07 (an answer citing the previous year's return), g10 ("unknown" although the alarm documents were
retrieved) and g11 (a cited excerpt number beyond the sources listed). None has been checked against the source documents yet.

## Description
`answer_query` is exercised only through retrieval in `run_gold_set.py`; the generator is never run, so prompt or model changes (and the question of
`top_k_fused` or the generator prompt) cannot be regression-tested.

## Proposed fix
1. Owner checks g06, g07, g10, g11 against the documents and records which answers are wrong.
2. Extend the question format with optional `answer_contains` and `answer_not_contains` lists (substrings, case-insensitive) and a `--answers` mode that
   runs the full `answer_query` (slow: one generation per question; keep it opt-in) and reports per question.
3. Add expectations for the known cases, including a "must not mention" term for the HYR-13 incident.
4. Then trial the generator-prompt line and a lower `top_k_fused` with `--answers` and compare (the console's settings what-if already works for retrieval).

## Acceptance
`run_gold_set.py --answers` fails when an answer misses a required string or contains a forbidden one, passes on the current good answers, and its result is
shown in the console's Gold page; tests cover the new fields.

## Related
HYR-13, `Doc/step-9-requirements.md` (Q-1), `gold_set_audit.md` (local, ignored).
