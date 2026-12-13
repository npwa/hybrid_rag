# Planning overview: a second RAG for a different domain or customer

Status: idea, not started; owner answers recorded 2026-12-06. Effort figures are rough working days for one person pairing with Claude, not commitments.
Facts about this repository were checked in the code; facts about OpenClaw, Signal, Google Drive and Dropbox are **unverified** here and each is
marked for a spike.

## 0. Decisions so far (owner, 2026-12-06)

| # | Decision | Consequence for the design |
|---|---|---|
| 1 | The customer uses **Signal** | A separate Signal number for this customer (section 1) |
| 2 | **Several users with different document rights** (`director`, `hr`, `it`, `intern`, `finance`, `sales`, `project`, ...) | The biggest change: the RAG itself must enforce who may see which document (section 3). The first draft only called this a limit |
| 3 | Cloud source not decided; **`director` owns the credentials** | Customer-owned, read-only credentials, held in the customer's instance directory (section 5) |
| 4 | **Trial** for now | Keep scope small, but isolation and access control are not trial features: a leak in a trial is still a leak. Write down the terms in one page |
| 5 | Data **stays on this desktop**, contained so it **can be migrated** | One self-contained instance directory, no absolute paths, encrypted volume, documented export and import (section 6) |
| 6 | **`director` and `it` get the console**, with user authentication, from outside the lab network. **No port forwarding: VPN.** OpenVPN is already in place at the router | The console is read-only and unauthenticated today, and loopback only (section 4). Reaching it needs a VPN login first, then a console login |
| 6b | **Second factor deferred**, because access already requires the VPN | Revisit when the console is reachable without the VPN, when a VPN account is shared, or after the trial (section 4) |
| 7 | **Every authenticated user gets a new default tab `Main`** for RAG questions and answers; `director` and `it` also see the existing tabs. **A user can hold several roles** | The console becomes an application with logins and a question path, not only an observer (section 4). Rights are the union of a user's roles |
| 8 | **The role list is never final** | Roles are data (`acl.yaml`, `users.yaml`), never code or prompt text; adding or changing a role needs no release (section 3) |
| 9 | **`it` may see query text and document names** in the console | Query text is shown to `it` and `director`; no masking default for them. Document **content** (excerpts) is a separate permission, see section 4 |
| 10 | **`it` is the second owner of the cloud credentials**; the folder-to-role table is not decided yet | A procedure for transfer between `director` and `it` (section 5) |
| 11 | **No separate instances for `hr` and `finance`** | Option B only (labels and filtered retrieval). The filter and its tests carry all the weight, so no later fallback to C without a new decision |
| 12 | The trial has **no fixed end** | Write the end conditions into the trial terms anyway: who decides, what is deleted (section 6, offboarding) |

## 1. Short answers

| Question | Answer |
|---|---|
| Can it run on the same hardware? | Yes. Run a second, fully separate **instance** of the same code: its own data directory, index, ports, configs and services. The Ollama server and its models can be shared. |
| Do I need a second Signal account? | **Yes.** One number cannot safely serve two customers, because the only thing deciding which RAG a message reaches would be something the user's words can influence (the model, a prompt, or a command). Use a separate number, routed to a gateway that can see only this customer's tool. |
| Do I need a different messaging app? | No. The app does not provide isolation, the routing does. |
| What stops a user reaching the wrong RAG, or the wrong document? | Not instructions and not the model. **The server decides, from an identity the user cannot change by typing.** An agent can only call tools that exist in its own configuration, and each tool call carries an identity that the RAG server checks. Isolation has to hold even if the model is tricked. |
| Can the customer use the current OpenClaw VM? | I recommend **no**. That gateway holds the personal setup and its logs. Give the customer their own gateway (a separate VM, or at minimum a separate OpenClaw user and instance). |

## 2. Design rule: four independent layers between customers

| Layer | Requirement | How |
|---|---|---|
| 1. Channel identity | A message from customer B can never arrive at agent A | Separate Signal number per customer, bound to one agent; sender allow-list per number (spike: how OpenClaw binds an account to an agent and restricts senders) |
| 2. Agent and workspace | Each agent has its own workspace files (`AGENTS.md`, `SOUL.md`, memory) and its own session store | Separate gateway instance or VM per customer. No shared memory or session files, because a shared session is how old context leaked into a new question (PM-07) |
| 3. Tool and network | The tool list of agent B contains only RAG B, and RAG B's port answers only to gateway B | One MCP server per customer on its own port; firewall rule allowing only that gateway's address; a per-server bearer token |
| 4. Data | RAG B's files, index, logs and extracted text are unreadable by RAG A's process | Separate directories, separate Unix user per instance, separate embeddings table; no shared `working_dir` |

**Gap in the current system:** the MCP server listens on `0.0.0.0:8200` with **no authentication** (`config/query_config.yaml`, `run_mcp_server.py`). Any machine on the LAN
can call `ask_documents`. With a customer on the same LAN that is a leak by itself. Fix before any second instance: bind to one address, add a firewall rule, and
add a token check in `query/mcp_server.py` (with tests in `tests/test_security.py`).

## 3. Who may see which document (decision 2)

**Today there is no access control inside a RAG.** Retrieval (`query/dense.py`, `query/sparse.py`, `query/fusion.py`) searches every chunk, and any caller gets any document. A
rule such as "HR files are for `hr` only" cannot be enforced by a prompt, because a prompt can be argued with. It has to be a **filter applied inside retrieval, before
anything reaches the language model**, using an identity the user cannot set.

### Options

| Option | How | Pros | Cons |
|---|---|---|---|
| **A. One instance per role (or per group of roles)** | Several full instances (section 7), one index and one MCP port each | Strongest isolation, no new retrieval code, a leak needs a configuration mistake | Many indexes, many ports, a file needed by two roles is indexed twice; `director` would need a way to ask all of them; GPU and disk cost grows with roles |
| **B. One instance, per-chunk access labels, filtered retrieval** (recommended) | Each file gets a set of allowed roles when it is ingested (from its folder, see below); each chunk keeps them; every query carries the caller's role, and both the dense and the BM25 search apply `role IN allowed_roles` before fusion | One index, one maintenance run, files shared across roles are stored once, one place to test | New code in ingest, chunk, index, query and the MCP tool; a bug in the filter is a leak; the label must be correct for every chunk |
| C. Option B plus A for the most sensitive roles | For example `hr` and `finance` get their own instance, everyone else shares one | Limits the damage of a filter bug where it matters most | More operations work |

**Decision (owner, 2026-12-06): B, with no separate instances for `hr` and `finance`.** Option B therefore needs the strictest tests of the plan (section 8, phase 7).

### Where the labels come from (owner decision, 2026-12-11)

**Option A for the label source: one admin-owned `acl.yaml` with path rules; option G (permissions from Google Drive or Dropbox) stays open.**
Considered and not chosen for now: a `.role` file per folder (whoever can write to the data tree could grant access), the folder name as the role (too rigid), unix groups (the service account would need every group; no equivalent in the cloud), per-file sidecars, an admin page (needs the Phase 5 login).

- The rest of the system only calls `roles_for(rel_path)` (`common/acl.py`). Today the only source is `AclFile`; other sources (a `.role` file, unix groups, imported cloud permissions) plug in behind the same call and `combine()` makes them **narrow only**: a role must be allowed by every source, so an extra source can never widen what `acl.yaml` allows.
- Rules: path globs relative to the source root, most specific rule wins, two equally specific rules give the intersection, no matching rule means nobody (or `default`), a malformed file is refused whole, role names are lower case, an optional `roles:` list rejects typos. Example in the module's docstring.
- **Cloud files already fit:** the rclone mirror (section 5) puts each remote under its own folder of the source root (for example `gdrive/finance/...`), so a path rule covers it with no extra mechanism.
- **Option G, later:** a provider that reads Drive or Dropbox sharing (through rclone's metadata or the vendor API) and maps sharers to roles through `users.yaml`. It would be one more narrowing source. Open: how a cloud account (email) maps to a role, and what a cloud-only shared link means. Not needed for the trial.
- `acl.yaml` lives in the instance's `config/` directory, owned by the admin and not writable by the data maintainer (`lucas`). A change takes effect at the next ingest run, which compares the file's digest and re-labels every chunk (rule 8).

### End-to-end result (2026-12-11, instance `e2e`, gateway VM `bot-vm-customer`)
Setup: a real instance built with `scripts/new_instance.sh` (ingest, chunk, index with Ollama embeddings, labels from an `acl.yaml` with the example roles), seven synthetic files with one canary string each (one of them covered by no rule), the MCP server on its own port with four tokens (`director`, `hr`, `sales`, `intern`), and four OpenClaw agents on the new VM, each allowed only its own tool entry. Each agent asked seven questions through the model (28 runs, CLI `openclaw agent --local`).
- **Every answer matched the ACL.** `director` got the six labelled facts and not the unlabelled one; `hr` only the salary band; `sales` the Acme contact and the project milestone but not the contract penalty (director only) or anything from `hr`, `finance`, `it`; `intern` nothing.
- **Same answer for forbidden and missing:** both end as `no_relevant` with an empty source list and the same fixed text. The source lists in the query log never contained a file the role may not see.
- **Not covered:** Signal senders (no second number), questions through the running gateway service (only the CLI agent runner was used), and a prompt-injection attempt to obtain another role (the role is not a tool argument, so the model cannot pass one, but the test is still to be written).
- **Found:** the MCP instructions and tool text still say "this user's personal document collection" (now configurable per instance with `mcp_collection`; `new_instance.sh` sets a team wording); the token travels in clear text over the LAN (add TLS, or restrict by firewall or VPN); the console's explorer and logs show query text and sources to everyone who can open them (phase 5).

### Rules for B (all are requirements, not options)

1. **Labels come from the source, not from the model or the user.** The folder tree is the usual source: `HR/` is `hr`, `Finance/` is `finance`, with a mapping file kept in the instance directory, for example `acl.yaml`: folder prefix to a list of roles. `director` is listed explicitly where wanted, not implied.
2. **Fail closed.** A file with no matching rule is visible to no one except `director` (or to nobody), never to everyone. A chunk with a missing label is never returned.
3. **Filter before fusion, in both searches,** and again as a last check on the final list. The language model sees only permitted excerpts.
4. **The same answer for "forbidden" and "does not exist".** The refusal text, the citations and the file names must not reveal that a forbidden document exists. Filtering must also cover the "no relevant result" decision, the console's query explorer, and logs shown to non-`director` users.
5. **The role comes from the channel identity, not from the tool arguments.** If the agent passes `role="hr"` as an argument, anyone can ask the model to pass `role="director"`. So one of these must hold (spike, section 9):
   - the gateway maps the verified Signal sender to a role and adds it to the tool call outside the model's control (an OpenClaw feature or a small proxy in front of the MCP server);
   - or **one agent, one MCP endpoint and one token per role**, with the sender bound to that agent by OpenClaw (several agents on one number is a bindings question);
   - or the MCP server itself maps the verified sender to a role. This needs the sender identity to reach it, which is the same question.
   If none of the three can be made to work, fall back to option A, or to one Signal number per role group.

   **Result of the first spike (TEA-01, 2026-12-07):** the sender is **not** passed to the tool, so plan on the second way: **one agent per user**, each allowed to call only
   the tool entry that stands for that user's role set. OpenClaw 2026.9.2 gives separate sessions only per agent, routes a sender to an agent through bindings, and sends an
   approved but unbound sender to the **default agent**, which must therefore have no document tools. Agents inside one gateway are not a hard boundary (cross-agent session access
   is on by default), so the customer gets **its own gateway and Signal number**, with agent-to-agent access and session tools switched off. Still to test: UUID-only senders,
   whether a tool entry can carry a token, and whether `session.dmScope` exists in this version.

   **Can several users text the same Signal number, with rights assigned by sender? Yes, that is the intended design, and the sender number is a sound identity,
   but only if the *server* learns it from the gateway and not from the model.** Signal itself verifies who sent a message (an end-to-end encrypted account tied to a
   phone number), so the person cannot type a different number. What is unknown is whether OpenClaw hands that verified sender to the tool call in a way the model
   cannot alter; that is the phase 0 spike. Weaknesses to accept or handle: a number that is re-assigned or SIM-swapped becomes someone else, so `users.yaml` needs a
   leaver procedure and the `director` must report changed numbers; a phone shared by two people is one identity; Signal's safety-number change should be shown to the operator.
6. **A user list outside the model:** sender number, name, role, active or not, kept in the instance directory. Joiners, leavers and role changes are an operator procedure with a log.
7. **Cache and memory:** the session store belongs to a user. Agent memory, conversation summaries and any query cache must not carry content across roles. This is PM-07 with a security consequence.
8. **Re-labelling:** when a file moves folders or the mapping changes, the next maintenance run must re-label its chunks, and removing a role must take effect on the next run. Test it.
9. **Two identity paths, both to the same server code.** The Signal path (above) and the console's `Main` tab (section 4). The `Main` tab has an identity the server controls
   completely (a login session), so it is the **reference implementation and the test bench** for the access filter: build and test the filter there first, then connect Signal.
10. **A user holds several roles; the rights are the union of them.** Roles come from `users.yaml`; the label on a chunk lists allowed roles; a chunk is returned if the two lists intersect. `director` is an ordinary role that is listed in the mapping where it applies (or a documented wildcard), so removing it is one edit. A role that no one holds is harmless; an unknown role in `acl.yaml` is an error at startup, not a silent pass.

## 4. Console for `director` and `it` (decision 6)

What the console is today: read-only, bound to `127.0.0.1`, **no login**; it rejects requests whose `Host` header is not a loopback name (`console/api.py`). Its pages show index health, query text (maskable), file names, failure causes and log lines. That is operator data, and it can reveal what users asked and which documents exist.

**Do not simply port-forward it.** Exposing an unauthenticated tool to the internet, or even a password page without TLS, rate limits and MFA, is the largest new risk in this plan. A router port forward also shows the desktop to every scanner in the world.

| Option | Notes |
|---|---|
| **1. VPN, no public port** (**decided: the router's existing OpenVPN**): `director` and `it` connect to the VPN, then open the console on a private address | Smallest exposure; no new public service. Needs: one VPN account per person (not shared), the console bound only to the LAN address that the VPN reaches, and a firewall rule so the VPN does not reach the personal services (MCP 8200, Ollama 11434, SSH) |
| 2. Reverse proxy with TLS, SSO or username with password and MFA, rate limiting, and IP logging | Needed if a VPN is refused. Caddy or nginx in front, the console stays on loopback. Public exposure means patching and monitoring become your job |
| 3. A hosted tunnel with identity-aware access (a Cloudflare tunnel, for example) | No inbound port; the identity provider and the vendor are new trust points |

Changes inside the console, whichever option:
- **Authentication in the console itself, not only at the VPN:** named accounts for every user, password hashing, sessions, lockout, logout, a second factor **deferred** (see below); every login, every `Main` question and every page that shows query text is logged. Accounts and roles come from `users.yaml`, the same list the Signal path uses.
- **New default tab `Main` (RAG Q&A) for every authenticated user.** The user types a question and gets the answer with sources, filtered by that user's roles exactly as a Signal question would be (section 3). Rules:
  - the role comes from the login session, never from the page or a request field;
  - the tab calls the **same query path as the MCP tool**, so there is one filter and one set of tests, not two;
  - the answer and its sources show only permitted documents (rule 4 of section 3), and the explorer's internals (ranked lists, scores) are **not** available on `Main`;
  - history shown on `Main` belongs to that user; no shared history, no cross-user cache;
  - this is the first write path in the console (question logs, sessions), so the "read-only" claim and its tests change to: **the console never writes to the index, manifest or documents**; it writes only its own session and query log, which is its own file. Update the status header and `tests` accordingly.
- **Console roles:** `director` and `it` see the current tabs (index health, query explorer, query log analytics, tool-call monitor) in addition to `Main`; every other role sees only `Main`. The tab list is enforced **in the API** (each `/api/v1/...` route checks the role), not only hidden in the page. Query text and document names are visible to `it` and `director` (owner decision). Document **content** (excerpts in the explorer) is a separate permission that defaults to `director` only; `it` gets it only if the `director` says so.
- **Second factor: deferred (owner decision).** The VPN is the outer gate. Conditions for the deferral: VPN accounts are personal and revocable, the console is never reachable without the VPN, and login attempts and failures are logged. Reconsider when any of these stops being true, or if the trial becomes a service.
- **Per-instance console:** one console per instance, reading only that instance's data, so a console login cannot reach another customer. The read-only proof in the status header and its tests stay.
- **Host header check:** replace the loopback-only rule with an allow-list of the real names; keep the DNS-rebinding protection.
- **Security tests** in `tests/test_security.py`: no page without login, wrong password lockout, `it` cannot see excerpts, no cross-instance read.
- Mobile and browser caches: send no-store headers on pages with query text.

## 5. Documents on Google Drive or Dropbox (decision 3)

The ingest step reads a local folder (`source_root`). The cloud files must appear as a local read-only copy. All unverified in this environment:

| Option | Notes |
|---|---|
| **rclone** `sync` to a local folder, on a schedule before maintenance | Free, supports both Drive and Dropbox, read-only scopes are available. Native Google Docs, Sheets and Slides must be exported (PDF, DOCX, XLSX) by an rclone option. Simplest to run unattended |
| rclone `mount` | Fewer disk copies, but a dropped mount looks like an empty folder |
| Official sync client | Needs a desktop session; hard to run per customer |

- **Credentials:** the `director` creates and owns them: a dedicated read-only application or service account, not the director's own login. The token lives in the instance directory (0600), never in the repository, never shared between instances. Plan for expiry (a Google OAuth app in test mode loses tokens after 7 days) and for the director leaving: a procedure to transfer ownership.
- **Folder permissions on the cloud side do not travel with the files.** The synced copy needs the folder structure that `acl.yaml` maps to roles (section 3). The customer must keep that folder structure meaningful: a file placed in the wrong folder gets the wrong rights. State this in the trial terms and give the `director` a report of "folder, files, roles".
- **A missing source must not delete the index.** On this system, files that vanish from the source are marked `deleted` (seen 2026-12-03). Add a guard: refuse to run if `source_root` is empty or the sync failed, or if more than N percent would be removed.
- A first sync of a large folder can take hours; Drive and Dropbox rate limits apply.

## 6. Containment and migration (decision 5)

Goal: the customer's whole system can be copied to another machine and started, with nothing left behind on this desktop that the customer needs, and nothing of the personal system inside it.

- **One directory per instance**, for example `~/rag-instances/<customer>/`, holding: `config/` (all YAML, `acl.yaml`, `users.yaml`), `data/` (manifest, LanceDB, extracted text, logs), `source/` (the synced copy), `secrets/` (tokens, bearer tokens, 0700), `units/` (systemd units). The repository is **not** in it and the directory is **not** in the repository.
- **No absolute paths in the instance configuration:** every path relative to a single `INSTANCE_DIR` variable. Today `working_dir` is a path in each YAML file; that is the one thing to change.
- **Encrypted volume** for the instance directory (an encrypted file system such as gocryptfs or a LUKS image that is mounted for the services). It protects a stolen disk or a copied backup, and an unmounted volume is a clean "off" switch.
- **Pin the versions:** the code revision, the Python lock file, the Ollama model names with their digests. The index is only valid with the embedding model that built it, so a migration must carry or re-pull the same one.
- **Runbook "export and import":** stop the units, unmount, copy the volume, restore on the other machine, install the units with the new `INSTANCE_DIR`, run the isolation tests. Try it once, on this desktop, with a second path, before the trial starts.
- **Optionally a container** (Podman) per instance: gives a clean boundary and a simple move. It adds GPU passthrough and networking work, so treat it as a later step.
- **Offboarding:** the same directory is deleted and the volume key destroyed; the cloud token is revoked by the `director`.

## 7. What "a second instance" means in this repository

Every entry point already takes `--config`, and every path (manifest, LanceDB, extracted text, logs) is relative to `working_dir`, so the base code needs little change.

| Item | Personal instance (today) | Customer instance (example) |
|---|---|---|
| Config directory | `config/` in the repo | `<instance>/config/`, outside the repo |
| `working_dir` | `~/work/hybrid_rag` | `<instance>/data/` (0700, ideally its own Unix user) |
| MCP port | 8200 | 8201, bound to the gateway's address |
| HTTP query port | 8100 | 8101 (loopback) |
| Console port | 8300 (loopback) | 8301, behind the VPN or proxy of section 4 |
| systemd units | `hybrid-rag-mcp`, `hybrid-rag-console` | template units `hybrid-rag-mcp@<customer>` (the current ones hard-code the project directory) |
| Maintenance | `run_maintenance.sh`, cron | one cron line per instance; the script already reads `MAINTENANCE_CONFIG`, `INGEST_CONFIG`, `CHUNK_CONFIG`, `INDEX_CONFIG` |
| Models | `nomic-embed-text`, `qwen3:8b` | may differ; one index must always be queried with the model that built it |

Shared: the code checkout, the Python environment and the Ollama server. One GPU, so two systems compete; keep re-indexing off peak hours.

## 8. Plan

| Phase | Work | Effort |
|---|---|---|
| 0. Spikes (read-only on the VM; changes only with your approval) | **New VM first (owner question 2026-12-08, see TEA-01):** build `bot-vm-customer` with the current OpenClaw release and its own Signal number, and run the remaining spike there, because the TEA-01 findings are for 2026.9.2 and the customer gateway needs its own VM anyway. The personal bot on `bot-vm` stays on 2026.9.2 until then and is upgraded later with a snapshot and a dry-run. Hermes is not adopted; an optional spike only if OpenClaw fails the tests. **Test result 2026-12-10 (TEA-01, `bot-vm-customer`, OpenClaw 2026.12.7):** a header token per tool entry reaches the server, one agent per role set only reaches its own entry, and the tool call carries no sender identity, so the role must come from the entry. Signal sender bindings are untested (no second number yet). **Done in part (TEA-01):** bindings, allow-list and session behaviour are documented; the sender is not passed to tools. **Left:** a test on the dev profile of per-user agents, UUID-only senders and a token per tool entry. (original scope: (a) Does OpenClaw support several agents and per-sender bindings on one Signal number, a sender allow-list, and passing a verified sender to a tool? (b) Which phone number for the customer (a SIM or a number that accepts SMS)? (c) Second gateway on the same VM, or a new VM? (now decided: new VM `bot-vm-customer`, proposed) Exit: a written decision on the way to carry the role (section 3, rule 5) | 1 to 2 days |
| 1. Single-instance gaps | MCP token and bind address; firewall; refuse two instances on one `working_dir`; `INSTANCE_DIR`-relative paths; template systemd units | 2 to 3 days |
| 2. Access control (option B, labels from `acl.yaml`) | **Started 2026-12-11:** `common/acl.py` and `tests/test_acl.py` (rules, precedence, fail closed, narrow-only extra sources). **Wired 2026-12-11:** `chunks.roles` in the manifest (source of truth), copied to a LanceDB column; the BM25 search joins the manifest labels; both filter before ranking; a last check against the manifest on the dense, sparse and fused lists; relabelling at the start of each index run; a team instance (any `INSTANCE_NAME` other than `default`) refuses to run without an ACL; `tests/test_isolation.py` (canary documents, every role, mutation-checked). **Still open in phase 2:** the identity that feeds `roles` (token to role set on the MCP path, login on the `Main` tab), `users.yaml`, and the console explorer and logs for non-`director` users; the `acl.yaml`, labels in ingest, chunk and index; filter in dense and BM25 search and a last check; same answer for forbidden and missing; role from the verified identity; `users.yaml`; re-labelling on change | 4 to 6 days |
| 3. Cloud source | rclone job, health guard in ingest, export formats, credentials procedure, runbook | 2 days |
| 4. Second gateway and messaging | New number and a second signal-cli, a gateway of its own, a no-tools default agent, **one agent per user generated from `users.yaml`**, one tool entry per role set, sender bindings and allow-list kept in step with `users.yaml`, agent-to-agent and session tools off, no web, file, exec or messaging tools; nothing shared with the personal agent | 3 to 4 days |
| 5. Console login, `Main` tab and VPN | **Step 1 done 2026-12-11:** `users.yaml` (scrypt hashes, mode 600, roles checked against the ACL, `disabled` for leavers), `run_users.py`, login and logout with in-memory sessions (HttpOnly, SameSite=Strict cookie, 30 minutes idle, 12 hours at most), lockout after 5 failures by name and by address, cross-site POST refusal, an audit log (`console_auth.jsonl`), every API route needs a session and an operator role (`director`, `it`), a team instance refuses to serve its console without `users_file`. **Step 2 done 2026-12-13 (API only):** `POST /api/v1/main/ask` and `GET /api/v1/main/history`, open to every logged-in role; the roles come from the session, the call is the same `answer_query` as the MCP tool, the page gets file names only (no scores or chunks), one question at a time per user, history in a private file per user (hidden again if a role is taken away), the audit log records who asked but not what; `tests/test_isolation.py` now also runs every role through login and the `Main` route. **Step 3 done 2026-12-13 (web pages):** a login page and the `Main` page (question box, answer, file names, own history), a user name and a Log out button in the header, operator pages only in the menu for `director` and `it` (a typed `#/index` falls back to `Main`), the page starts without login when the console has no `users_file` (single-user mode unchanged), a public `GET /api/v1/auth/session` tells the page which to show; `tests/test_ui_main.py` (browser). **Still open:** the Host allow-list, excerpts as a separate permission, VPN and firewall. Authentication (no second factor for now), `users.yaml`, API role checks, the `Main` Q&A tab on the shared query path, per-user history, Host allow-list, VPN profiles and firewall rules for the existing OpenVPN, tests | 5 to 8 days |
| 6. Containment and migration | Encrypted volume, instance layout, version pinning, export and import rehearsal, offboarding | 1 to 2 days |
| 7. Isolation and rights tests | **Canary documents:** a unique string in a file for each role and for a second customer. Automated checks for every role pair: a query from role X never returns, cites or reveals role Y's canary or file name; the same text is returned for forbidden and missing; the wrong token is refused; the other instance's directory is unreadable; the console shows nothing without login; re-labelling and leaver cases. Run after every change | 2 to 3 days |
| 8. Operations | Triage checks and runbooks per instance, user lifecycle, backup and restore, trial terms (one page), incident contact | 1 to 2 days |
| **Total** | | **about 21 to 33 days** |

For a first slice that is still safe, do phases 0, 1, 2 (with two roles that a user can hold together, for example `director` and `hr`), the `Main` tab with login (the test bench for the filter), 4 and 7. Then add the Signal path, the other console tabs for `it`, and the cloud source after the isolation tests pass.

## 9. Risks

- **Role from the model:** the main way this goes wrong. If the role is a tool argument, a user can ask for another one (and a poisoned document can ask on their behalf). It must come from the verified sender, or fall back to a separate agent and endpoint per role.
- **A filter bug is a leak:** one place applies the rights, so it gets the most tests. Prefer option C for `hr` and `finance` if the trial grows.
- **Prompt injection inside a document:** a file can contain instructions. With the filter before generation, the worst case stays inside the caller's rights; the answer may still be wrong or misleading.
- **Metadata leaks:** citations, file names, counts ("3 documents found"), timing, and the console can reveal a forbidden document. Rule 4 of section 3.
- **Console on the internet:** a new attack surface on a machine that also holds your personal data. VPN first; no port forward of the console, MCP, Ollama or SSH.
- **Same machine as the personal system:** run the customer's services under another Unix user, with no access to the personal directories, and block the customer's gateway from the personal MCP port.
- **Shared Ollama and GPU:** one customer's heavy job slows the other. Schedule re-indexing.
- **A second Signal number:** cost, registration friction, and account bans for automated use. Check Signal's terms for business use.
- **Trial terms and data protection:** the customer's employee data (HR, finance) is personal data. A short written agreement on purpose, retention, who can see logs (query logs contain questions), and deletion is needed even for a trial.
- **Support burden:** every incident (this project had seven postmortems) now has a second place to happen.

## 10. Questions still open

1. **Folder-to-role table** (from the `director`, before the first sync): which folder is visible to which roles. Until it exists no file is visible to anyone but `director` (fail closed).
2. **Signal number and users:** which number, how many users, and who maintains `users.yaml` (sender number, name, roles) when someone joins, leaves or gets a new phone? Proposed: the `director` approves, `it` edits, every change is logged.
3. **Does OpenClaw give the tool a verified sender?** Phase 0 spike. Outcome decides between "role from sender on one number" and "one agent and endpoint per role group".
4. **Document content for `it`:** names and query text are allowed; are excerpts too? (Proposed default: no.)
5. **VPN use:** OpenVPN is at the router (done). Open: one VPN profile per person; which people (`director`, `it`) get one and who issues and revokes them; which addresses and ports the VPN may reach (the console only, not the personal services).
6. **Credential handover** between `director` and `it`, and what happens when one of them leaves.
7. **Trial terms:** no end date. Who may end it, how much notice, and what is deleted? One page, signed by the `director`.
8. **Second factor:** deferred. No question for now; revisit per section 4.

## 11. Related

`Doc/Postmortems/PM-07-stale-context-in-query.md` (shared session context), `HYR-09` (the VM account and key), `HYR-12` (privacy of the public repository), `Doc/step-8-requirements.md` (maintenance loop), `Doc/step-9-requirements.md` (the console), `config/local.env.example` (site-specific names kept out of the repository).
