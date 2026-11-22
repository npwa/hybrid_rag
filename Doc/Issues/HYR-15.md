# HYR-15: First query after idle is slow (embedding model unloaded after 5 minutes)

- **Severity:** Low
- **Status:** Open (decision needed)
- **Component:** Ollama on the desktop (`keep_alive`), `query/embed.py`

## Impact
The first question after about 5 minutes without queries takes 14 to 25 s instead of about 1 to 2 s: 24.5 s was measured on real data on 2026-11-01, and
the first Signal question after the 2026-11-15 reboot took 14.3 s. Signal users may think the system hung, and the OpenClaw tool call can approach its timeout.

## Description
Ollama unloads a model after `keep_alive` (default 5 minutes) of inactivity; the next request reloads `nomic-embed-text` and the generation model.
Documented in `Doc/step-9-plan.md` and `Doc/Runbooks/slow-answers.md`; not worked around.

## Proposed fix (pick one)
1. Set `OLLAMA_KEEP_ALIVE` (for example 24h, or -1) in the Ollama service environment; costs GPU/RAM memory permanently for the loaded models.
2. Send `keep_alive` with the embedding request from `query/embed.py` (only the small embedding model stays loaded; the generation model still reloads).
3. A cron job every 4 minutes that sends a tiny embedding request (no Ollama change, but a permanent background load).
4. Do nothing and keep the runbook entry.

## Acceptance
A decision recorded here; for 1 to 3, a question asked after 30 minutes idle answers in under 5 s, and `triage.sh` timing check stays green.

## Related
`Doc/Runbooks/slow-answers.md`, HYR-01 verification note.
