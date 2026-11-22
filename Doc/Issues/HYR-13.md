# HYR-13: Agent adds stale conversation context to the document query

- **Severity:** Medium (wrong or contaminated answers; not data loss)
- **Status:** Open
- **Component:** OpenClaw agent on the bot VM (session handling, workspace instructions); `ask_documents` tool description in `run_mcp_server.py`

## Impact
A question about one topic can be answered with details from an unrelated conversation held days earlier. Postmortem: `PM-07`.

## Description
On 2026-11-12 the question "For tax year 2026, was property tax paid?" reached the MCP server as the search text
`property tax 2026 <car model> paid payment` (query log, `caller: mcp`). The agent had added a term from a car-related conversation held about two days
earlier. A chunk about that car ranked first in both the dense and the keyword results, the generator blended it with the correct tax chunk, and the
answer mentioned the car. Asked in the user's own words (gold question g17, run through the same engine), the system returns the correct source first and a
correct answer, so retrieval and generation are not the cause; the query rewrite is.

Unknown: whether OpenClaw has an idle-timeout or auto-reset for sessions. The read-only config summary on the VM does not show it. Sessions otherwise last until `/new` (PM-05).

## Proposed fix (cheapest first)
1. If OpenClaw has a session idle/reset setting, set it to about 12 to 24 hours (owner applies on the VM).
2. Workspace instruction (`AGENTS.md`): "When calling `ask_documents`, pass the user's question as written. Add words from earlier messages only if the
   current message refers back to them." Check it against 10 to 15 phrasings, as in PM-03 and PM-04.
3. Tool description in `run_mcp_server.py`: the query should be the user's own words, nothing added from earlier conversation. Optional field
   `original_question` that retrieval uses when present.
4. A scheduled new session (cron `/new`) as a crude reset if 1 is not available.
5. Defence in depth (see HYR-14): a generator prompt line to ignore excerpts that are not about the question.

## Acceptance
After a car-related conversation, `/new` not sent for two days, the property-tax question reaches `ask_documents` with the user's words only (query log) and the
answer has no car content; the Tool-call monitor shows the call. Repeat with 5 other topic switches.

## Related
PM-07, HYR-14, `Doc/Postmortems/PM-03-workspace-file-directives.md`, `PM-04`.
