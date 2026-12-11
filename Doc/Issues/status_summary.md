# Issue status summary

Generated 2026-12-07 22:10 by `Doc/Issues/mk_report.sh` from the ticket files in this folder. Do not edit by hand.

## Overview

- 18 tickets: **13 open**, **0 fixed and waiting for verification**, **5 closed**.
- Highest severity still open or unverified: **Medium**.
- By severity (open and to-verify): Medium 5, Low-Medium 4, Low 4.
- "Fixed, waiting for verification" means the change exists but the ticket's acceptance check has not been recorded as passed; set its status to Closed once it has.

## Open (most severe first)

| ID | Severity | Title | Note |
|---|---|---|---|
| [HYR-02](HYR-02.md) | Medium | Dense search has no ANN index (brute-force scan) | - |
| [HYR-12](HYR-12.md) | Medium | Public repository contains personal and network details (see the privacy audit) | - |
| [HYR-13](HYR-13.md) | Medium | Agent adds stale conversation context to the document query | - |
| [HYR-17](HYR-17.md) | Medium | OCR flattens tables (no lines or columns) and loses decimal points in small screenshots | Step 1 fixed in code (2026-11-22) and re-OCR run on the existing files (2026-12-06); re-indexed 2026-12-06;... |
| [HYR-18](HYR-18.md) | Medium | Can OpenClaw give the RAG tool a verified Signal sender? (spike for the second RAG) | Open: read-only spike done 2026-12-07 (findings below); the two proposed tests need the owner's approval |
| [HYR-06](HYR-06.md) | Low-Medium | Unconvertible and low-confidence-OCR files reduce coverage | - |
| [HYR-09](HYR-09.md) | Low-Medium | Read-only log account `ragr` on bot-vm can run arbitrary commands | partially mitigated |
| [HYR-14](HYR-14.md) | Low-Medium | Gold set checks retrieved sources, not answer correctness | - |
| [HYR-16](HYR-16.md) | Low-Medium | OpenClaw VM reboots daily at about 21:52, cause unknown | - |
| [HYR-05](HYR-05.md) | Low | Stale "do not re-attempt" line in step-5 requirements on main | - |
| [HYR-07](HYR-07.md) | Low | Open WebUI HTTP server (`run_server.py`, port 8100) not running | only matters if the Open WebUI path is used |
| [HYR-08](HYR-08.md) | Low | Untracked junk files and missing .gitignore entries | - |
| [HYR-15](HYR-15.md) | Low | First query after idle is slow (embedding model unloaded after 5 minutes) | decision needed |

## Fixed, waiting for verification

None.

## Closed

| ID | Severity | Title | Note |
|---|---|---|---|
| [HYR-01](HYR-01.md) | High | MCP server has no service supervisor (manual start only) | 2026-11-15; verified after a real desktop reboot |
| [HYR-03](HYR-03.md) | Medium | Permission-denied documents on the NFS share are not ingested | 2026-11-01; the files are readable and ingested |
| [HYR-10](HYR-10.md) | Medium | `ragr` loses read access to OpenClaw logs (ACL mask reset by chmod 600; directory ACL lost on VM reboot) | 2026-11-15; the cron job survives VM reboots |
| [HYR-04](HYR-04.md) | Low | Office lock files (`~$*`) are not excluded from ingest | 2026-11-01; verified by the owner |
| [HYR-11](HYR-11.md) | Low | `convert_to_md.sh` aborts on text with an apostrophe before a colon | 2026-11-01; verified by the owner |
