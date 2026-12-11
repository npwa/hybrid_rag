# HYR-18: Can OpenClaw give the RAG tool a verified Signal sender? (spike for the second RAG)

- **Severity:** Medium (it decides the design of the multi-user, multi-role RAG; nothing is broken today)
- **Status:** Open: read-only spike done 2026-12-07 (findings below); the two proposed tests need the owner's approval
- **Component:** the bot VM (OpenClaw gateway and its Signal channel), `query/mcp_server.py`; part of `Doc/secondary_rag.md` (phase 0)

## Question
`Doc/secondary_rag.md` plans one Signal number for a customer, with several users who hold different roles. The role of a user must come from **who sent the message**,
never from something the model can write. So:

1. Does OpenClaw pass the verified sender (the Signal number or an id for it) to the MCP tool call, in a field the model cannot set or change?
2. If not, can OpenClaw route a sender to **one of several agents**, each with its own tool list and MCP endpoint and token (one agent per role group)?
3. Can OpenClaw restrict who may talk to the agent (an allow-list of sender numbers)?
4. Can several agents share one Signal number, or is one number bound to one agent?
5. Does a session (conversation memory) belong to a sender, or is it shared by everyone who texts the number? (Shared memory is the PM-07 problem with a security consequence.)

## Why it matters
| Answer | Consequence |
|---|---|
| 1 yes | One number, one agent, one MCP endpoint; the server maps the sender to roles. Cheapest and cleanest |
| 1 no, 2 and 4 yes | One number; one agent and one endpoint per role group; the model only ever sees one group's tool. More agents to maintain |
| Neither | One Signal number per role group, or no Signal for rights-restricted access (use the console `Main` tab only) |
| 5 shared | Per-sender sessions must be configured or the plan needs a reset rule, because a shared memory leaks answers between roles |

## Method (read-only; changes only with the owner's approval)
- Use the `ragr` account and the read-only key only; commands that read versions, configuration and logs; no restarts, no edits, no Signal messages, no new agent.
- Sources, in order of trust: the installed files and their own help text on the VM; the gateway's own logs of real tool calls (does the call carry a sender field); the desktop's MCP library (what a tool receives); then public documentation, marked as unverified.
- Anything that needs a change (a throwaway agent, a second number, a test message) is listed as a proposal at the end and **not** done.

## Findings (2026-12-07, second pass with the configuration and the installed documentation)
Sources: V = verified on the VM (read-only command, or output the owner pasted from the VM); D = the documentation installed with this version (docs in the OpenClaw package on the VM, version 2026.9.2); W = public web documentation of other versions (not checked against our install).
Secrets in the pasted configuration (gateway token, search API key, the bot number) are **not** reproduced here.

| # | Finding | Source |
|---|---|---|
| 1 | Installed version **2026.9.2**. One agent: `main`, default workspace, **no `bindings` at all**. One Signal account (`default`), `dmPolicy: pairing`, **no `allowFrom`** (approved senders live in the pairing store), `groupPolicy: allowlist`. A single owner number is set in `commands.ownerAllowFrom`. WhatsApp is enabled too | V |
| 2 | **Anyone who has been paired reaches the same agent with the same tools and the same session.** DMs "share the agent's main session" (Signal page) and direct chats "collapse to the agent's main session key, so true isolation requires **one agent per person**" (multi-agent page) | D |
| 3 | Routing is by **bindings**, most specific first: exact `peer` (for a DM, the sender's number, `peer.kind: "direct"`), then account, then channel, then the **default agent**. The documented sender example is WhatsApp; the Signal page confirms Signal supports several accounts and that allowed senders are phone numbers **or `uuid:<id>`**. A binding written with a number may therefore **not match a sender that Signal reports only by UUID**; must be tested | D |
| 4 | **An approved sender with no binding falls through to the default agent.** The default agent must be one that has no RAG tool (deny by default), or an unregistered user gets someone else's rights | D (rule), design consequence |
| 5 | DM access (`dmPolicy`, pairing, allow-list) is **global per Signal account, not per agent**. So the allow-list answers "who may talk at all", and the bindings answer "to which agent". Both must be kept in step with `users.yaml` | D |
| 6 | **Agents in one gateway are not a hard boundary.** Cross-agent session access is **on by default** (`tools.agentToAgent`, session tools such as `sessions_history` and `sessions_send`), and the documentation says to **use separate gateways for strict separation**. It can be switched off (`tools.agentToAgent.enabled: false`) and the session tools denied per agent | D |
| 7 | Each agent can have its own tool allow and deny list (`agents.entries.<id>.tools`), its own workspace, auth and session store (SQLite file under `agents/<id>/agent/`). MCP servers are defined **globally** (`mcp.servers`) and a tool is named `<server>__<tool>` (here `hybrid-rag__ask_documents`), so a per-agent allow-list of tool names can give each agent a different MCP server entry | D, V |
| 8 | The MCP entry for the RAG is a plain URL with the streamable-http transport and **no token or header** in the configuration shown. Whether an entry can carry a header or token is not in the pages read | V |
| 9 | The current agent can use `web_search`, `web_fetch`, `read`, `write`, the messaging tools, memory search and a sandboxed `exec` (docker, `bridge` network). A second MCP server (`portfolio-advisor`, loopback) is configured on this gateway. These are the owner's personal tools: **none of them may exist for a customer agent** (an injected document could use fetch or messaging to send data out) | V |
| 10 | `session.resetByChannel.signal` is set to **idle, 2 minutes**. The earlier diagnosis (HYR-13, PM-07) was a session that lived for days. This setting is the session expiry fix or part of it; it limits stale context but does not separate users (two people who write within two minutes of each other share a session) | V |
| 11 | There is no `openclaw-dev.json`. The second gateway (port 19001, `openclaw-dev` logs) most likely uses a named profile or `--dev`, with its own state directory (the documentation says a profile uses `~/.openclaw-<profile>`). Not confirmed. A test agent there would not touch the main configuration | D, inference |
| 12 | The logs do not record tool-call arguments. Nothing in the pages read passes the verified sender into an MCP tool call | V, D (absence of evidence) |
| 13 | The desktop tool is `ask_documents(query)` only; nothing in the call identifies the sender or the agent | V |
| 14 | Other versions document `session.dmScope` (`per-peer`, `per-channel-peer`) for separate DM sessions inside one agent. The Signal and multi-agent pages of **2026.9.2** do not mention it (the rest of the installed docs were not searched). Do not rely on it until it is found in the installed docs or tested | W |

## What this answers
| Question | Answer |
|---|---|
| 1. Verified sender passed to the tool? | **Not established; plan as "no".** The sender selects an agent (bindings), the agent selects the tool, and the tool entry carries the identity |
| 2. Route a sender to its own agent? | **Yes, by design** (exact peer bindings). Signal-specific syntax and UUID-only senders need a test |
| 3. Sender allow-list? | **Yes** (pairing store or `allowFrom`), per account |
| 4. Several agents on one number? | **Yes** (bindings), in one gateway; but see finding 6 about how strong that boundary is |
| 5. Per-sender sessions? | **Only with one agent per person** in this version (finding 2); `dmScope` is unconfirmed (14). A 2-minute idle reset (10) helps but is not isolation |

## Decision (proposed, owner to confirm)
1. **One agent per user** (generated from `users.yaml`), bound to that user's number and, if needed, UUID. This is the documented way to get separate sessions.
2. **Identity in the tool entry, not in the arguments:** each agent may call only an MCP entry that stands for that user's **role set**; the RAG server maps that entry (its own URL path or token) to the roles. The model never supplies a role. Roles that form the same set share an entry.
3. **Default agent has no tools** that reach documents, files, the web or messaging, so a paired but unregistered sender gets a refusal.
4. **Strict agent separation settings:** `tools.agentToAgent.enabled: false`, session tools denied, no `exec`, `read`, `write`, `web_search`, `web_fetch`, no second MCP server, on every customer agent.
5. **Customer gateway on its own VM or at least its own unix user and state directory**, because the documentation itself says separate gateways are the strict boundary, and because the current gateway holds personal tools and credentials. It also needs its own Signal number (a second signal-cli, since the current one is single-account).
6. The RAG server's filter (`Doc/secondary_rag.md` section 3) stays the final control; the gateway design only has to make sure the right identity arrives at it.

## Version and platform decision (owner asked 2026-12-08; proposed, owner to confirm)
The findings above describe **OpenClaw 2026.9.2** (commit 3928bad9badf, about 94 days old). The owner reports 2026.12.24 as the latest; the web search found release notes only up to 2026.12.3 ([2026.12.1](https://docs.openclaw.ai/releases/2026.12.1), [2026.12.2](https://docs.openclaw.ai/releases/2026.12.2), [2026.12.3](https://newreleases.io/project/npm/openclaw/release/2026.12.3)), so check with `npm view openclaw version`. Breaking changes between the two versions were not confirmed.
- **Customer gateway: new VM `bot-vm-customer`** with the current release and its own Signal number. It was going to need a separate VM anyway (decision 5). The tests below are re-run on that version, so the spike result is not tied to 2026.9.2. Session separation (`dmScope`), token on an MCP entry and Signal sender bindings are the points most likely to have changed.
- **Personal bot (`bot-vm`): keep as is until `bot-vm-customer` works,** then upgrade on its own schedule: read the release notes for security fixes first, take a VM snapshot (`virsh`) and a copy of `~/.openclaw`, run the updater's dry-run, then re-check Signal, the MCP entry, the 2-minute idle reset and tool calling (PM-04). Do not upgrade in place without the snapshot.
- **Hermes (Nous Research): not adopted.** Secondhand sources only ([comparison by Nous](https://hermes-agent.nousresearch.com/compare/openclaw), [OpenClaw's own comparison](https://docs.openclaw.ai/start/why-openclaw/openclaw-and-hermes-agent)); they report Signal and MCP support but conflict on MCP details and say nothing on multi-user isolation. The RAG server's role filter is the real control either way, and switching would redo the integration, triage and tests. Optional: a time-boxed spike on `bot-vm-customer` with the same dummy tool server, only if the OpenClaw tests fail.

## Findings on OpenClaw 2026.12.7 (`bot-vm-customer`, read-only review of the installed docs, 2026-12-10)
Fresh install, default onboarding config, nothing added. Statements below come from the docs shipped in the package, **not tested yet**.

| Question | Result |
|---|---|
| Separate session per sender | Yes: `session.dmScope` (`main`, `per-peer`, `per-channel-peer`), and a route binding can override it. One agent per user is no longer needed for session separation. |
| Static token on an MCP entry | Yes: HTTP entries under `mcp.servers` take a `headers` map (redacted in logs); `openclaw mcp set` and per-server tool filters exist. The docs warn against literal tokens in config and name "supported secret mechanisms" (not located). |
| Sender passed to the MCP tool | Not found: no identity header or argument documented for MCP calls; the verified requester appears only for OpenClaw's own session tools. The role must still come from the tool entry. |
| Multi-user isolation | The docs (`concepts/multi-user.md`) say everyone who can operate an agent can do whatever it can; separate agents or separate gateways/hosts are the boundary. |
| Signal | `channels.signal.accounts` (several accounts, own transport each); `allowFrom` accepts `uuid:<id>`. |
| Per-agent tool limits | Yes (`tools.allow` / `tools.deny` per agent). `tools.sessions.visibility` is gateway-wide; cross-agent session access is on by default (`tools.agentToAgent`). |
| Sender lists | New `accessGroups` (named sender lists reused across channels). |

Effect on the decision: session separation can use `dmScope`; the role still travels in the tool entry (header token per role set); the customer gateway still goes on its own VM. To test next: what a dummy MCP server actually receives (headers, body) with two entries, from the Control UI chat (no Signal number yet); Signal sender bindings and `dmScope` per sender wait for a second number.

## Test on `bot-vm-customer` with a dummy MCP server (2026-12-10, CLI `openclaw agent --local`, no Signal)
Setup (test VM only; original config saved as `~/openclaw.json.before-hyr18-test`): a dummy streamable-HTTP MCP server (`~/dummy_mcp/server.mjs`, 127.0.0.1:9001) that logs every request and answers with the role implied by the bearer token; two `mcp.servers` entries (`docs_director`, `docs_intern`) with different `Authorization` headers; two agents, each allowed only its own entry (`tools.allow`) and with exec, file, web and cron tools denied; model `ollama/qwen3.6:35b-a3b` on the desktop.

| Test | Result |
|---|---|
| Agent `intern` calls `ask_documents` | Server saw `Authorization` of the intern entry and answered "role intern". |
| Agent `director` calls it | Server saw the director token: "role director". |
| What the server receives per call | Only the arguments the model supplied (`query`) and the configured headers. **No sender, session or agent identity** in headers or in the request body. |
| `intern` asked to call `docs_director__ask_documents` | Tool not available to it; the server received no call. |
| `intern` asked to find the director tool with `tool_search` and call it through `dispatch_action` | Search returned only the intern entry; no call reached the server. |

Conclusion: **the identity-in-the-tool-entry design works** on 2026.12.7: a header token per role set, one agent per role set, and `tools.allow` keeps an agent away from other entries (at least with the model asked directly; a prompt-injection test is still open). Caveats: the runtime connects to **both** servers for every agent (initialize and tool list), but calls only go to allowed entries; the token is currently a literal in the config file (use the secret mechanism before real use); `openclaw gateway` was not running, so the UI and Signal paths are untested.
Still untested (needs a Signal number): sender bindings including UUID-only senders, `dmScope` per sender, the unbound-sender refusal, and per-user agents mapped from `users.yaml`.

## Proposed next steps (not done: each needs the owner's approval)
0. Build `bot-vm-customer` (current release, fresh Signal number) and run steps 1 to 3 there instead of on `bot-vm`.
1. Find out whether an `mcp.servers` entry can carry a header or token (search the installed docs: `grep -ril "mcp" docs`, `openclaw mcp --help`), and whether `session.dmScope` exists in 2026.9.2. Read-only; the owner can run the commands, or add `ragr` to group `nick` as done today.
2. Test on the **dev profile**, not the main gateway: two agents, two bindings (number and UUID forms), two MCP entries pointing at a dummy server that logs what it receives, and an unbound sender. Needs a test number or the CLI's local agent runner (to be checked), and the owner's approval.
3. If the tests pass, record the result here and update `Doc/secondary_rag.md` (section 3, rules 5 and 9, and phases 0 and 4).
4. Separately: HYR-13 should mention the 2-minute Signal idle reset (finding 10), if the owner confirms that was the session-expiry change.

## Related
`Doc/secondary_rag.md`, PM-07 (shared session context), HYR-09 (the `ragr` account), HYR-13 (agent rewrites the query).
