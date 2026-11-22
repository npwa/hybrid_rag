# HYR-12: Public repository contains personal and network details (see the privacy audit)

- **Severity:** Medium
- **Status:** Open
- **Component:** whole repository (files, commit history, commit metadata); `.gitignore`

## Impact
The GitHub repository is public (since 2026-09-03; no forks, stars or pull requests at the time of the audit). Tracked files and the commit history
identify the owner and a family member, the home network layout (addresses, host and account names, mount paths) and what kind of documents the owner
keeps, and commit metadata carries a personal and an employer e-mail address. Open tickets also describe a weakness of the log-reading account (HYR-09).
No passwords, keys or tokens were found, so nothing needs rotating.

## Description
`Doc/Issues/privacy_audit.md` (2026-11-15) lists 12 findings with severity and ease of removal. The audit file and the plan deliberately live outside
the tracked files, because they name the very items that must be hidden: do not commit them, and do not quote private values in this or any other ticket.
Ticket text refers to findings by number.

Related: one report with real answers (`gold_set_audit.md`) is now ignored; `HYR-08` covers general repository hygiene.

## Decision (2026-11-21)
Owner: no history rewrite, the repository stays public, authorship unchanged. Scope is therefore the current files and guardrails (audit findings 1, 5 and 6 done
in the working tree; the rest open). Residual exposure in the history is accepted.

## Proposed fix
Follow the plan kept outside the repository (`~/work/hybrid_rag_privacy_plan.md`):
1. Backup, go private, set the GitHub e-mail privacy options, keep private documents out of the repo (steps 0 to 3).
2. Clean the current files: placeholders for names, hosts, addresses and paths; script defaults to environment variables or an untracked file; invented
   example questions; clear the deck's metadata (step 4).
3. Owner decision: leave history as is, rewrite it with `git filter-repo` and force-push, or start a new repository (step 5 onwards, options A/B/C).
4. Guardrails: a pre-commit scan against an untracked list of private terms, also run by `scripts/check.sh` (step 9).

## Acceptance
- `git grep` of the private-terms list over the tracked files prints nothing; `make check` passes.
- Decision A, B or C recorded here. For B or C: no old e-mail address in `git log --all --format='%ae%n%ce'`, the same scan finds nothing in any revision, and
  GitHub's purge request is filed.
- The pre-commit hook rejects a staged private file name and a staged private term.
- A logged-out look at the public repository shows nothing from the audit (if it is reopened).

## Related
`Doc/Issues/privacy_audit.md` (local, not for commit), HYR-08, HYR-09, HYR-10.
