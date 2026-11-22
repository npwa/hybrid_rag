# PM-07: An old conversation leaked into a document query

**Date:** 2026-11-12 (query log 20:08:28); examined 2026-11-13.
**Severity:** Medium (a contaminated answer; the facts asked for were correct).

## Summary
Asked "For tax year 2026, was property tax paid?" in Signal, the system returned the right amounts and status but described the payment as belonging to a
car. About two days earlier the same session had discussed that car.

## Impact
One answer mixed an unrelated item into a correct one. No data was changed. It undermines trust in single answers and is easy to miss when the rest is right.

## Timeline
- Two days earlier (per the owner): a car-related conversation in the same OpenClaw session.
- 2026-11-12 20:08:28: `ask_documents` received `property tax 2026 <car model> paid payment` (`caller: mcp`, 8 sources, answered).
- The top source was the car notes file, first in both the dense and the keyword ranking (RRF 0.03279); the property-tax file was fifth.
- The generator used the property-tax excerpt for the facts and the car excerpt for the label.
- 2026-11-13: the owner reported the answer; the full JSON showed the rewritten query in the source ranks.
- Same day: the exact question run directly through the engine returned the tax file first and a correct answer (gold question g17).

## Detection
By the owner, reading the Signal answer. Nothing in the console flagged it; the query text in the query log is what exposed the cause.

## Root cause
The agent, not the retrieval code, added a term from earlier conversation to the search text (HYR-13). A session lasts until `/new`, so context from days
earlier was still available to the agent. The keyword leg matched dates and status words in the car notes, the dense leg also liked that chunk with the
added term, and the generator prompt says to use only the excerpts but does not say to ignore excerpts that are not about the question.

## Fix
None yet. See HYR-13 (agent side: session expiry, "pass the question as written" instruction, tool description) and HYR-14 (answer checks in the gold set).

## Prevention
- Query explorer and Tool-call monitor already show the query text; add a gold question with a forbidden term (HYR-14).
- Reset or expire sessions (HYR-13).
- Consider a line in the generator prompt: use only excerpts that answer the question, do not combine details from different items.

## Runbook
None yet; `Doc/Runbooks/tool-never-called.md` covers the related question of what the agent sent. A short runbook "answer mentions something I did not
ask about" should be written when HYR-13 is fixed.
