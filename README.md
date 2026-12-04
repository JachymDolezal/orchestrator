# Orchestrator

An agentic backend that lets users chat with an LLM that can call tools, with a human-in-the-loop approval gate for medium- and high-risk actions. Sessions are persisted in PostgreSQL; multiple users can run concurrently.

## Architecture

```
Client (CLI / frontend)
    │  REST + SSE
    ▼
Orchestrator (FastAPI)
    ├── core/engine      — agentic loop, LLM streaming, tool execution
    ├── core/store       — session store (in-memory or PostgreSQL)
    └── core/mcp         — MCP client (tool discovery + execution)
         │  Streamable HTTP
         ▼
MCP Server (tools with ::policy:: risk annotations)

External approver (webhook callback)
    └── POST /approvals/{id}/respond   ← Teams bot, email service, etc.
```

### Two-tier approval flow

| Risk | Who approves | How |
|------|-------------|-----|
| `low` | Nobody | Executed immediately |
| `medium` | End user | Agent pauses; user confirms via `POST /chat/{id}/confirm` |
| `high` | External approver | Agent pauses; webhook fires; approver calls `POST /approvals/{id}/respond` |

High-risk approvals are persisted to the database, so if the server restarts while waiting, the loop resumes correctly once the approver responds.

## Quick Start

**1. Start PostgreSQL**
```bash
docker compose up -d
```

**2. Configure environment** — copy and edit `.env`:
```
LLM_MODEL=openai/gpt-4o
LLM_API_KEY=sk-...
DATABASE_URL=postgresql+asyncpg://orchestrator:orchestrator@localhost:5432/orchestrator

# Optional — high-risk escalation webhook
WEBHOOK_URL=http://localhost:9000/webhook
WEBHOOK_SECRET=my-hmac-secret
APPROVAL_TIMEOUT_SECONDS=3600

# Auth — Keycloak from docker compose (realm "orchestrator")
OIDC_ISSUER_URL=http://localhost:8080/realms/orchestrator
OIDC_AUDIENCE=orchestrator-api
# …or, for a quick local CLI session without Keycloak (refuses to bind non-localhost):
# AUTH_DISABLED=true
# HOST_URL=127.0.0.1
```

There is no static API key. Browsers log in with Keycloak Authorization Code + PKCE, and
scripts/CI use the client-credentials grant (`orchestrator-automation` client). See
"Authentication" in `CLAUDE.md`.

If `DATABASE_URL` is not set the app falls back to an in-memory store (no persistence between restarts).

**3. Install dependencies**
```bash
uv sync
```

**4. Start the MCP example server** (terminal 1)
```bash
uv run python mcp_example_server/server.py
```

The example server implements an Accounts Payable scenario (invoice listing, approval, payment) with `low` / `medium` / `high` risk tools.

**5. Start the orchestrator** (terminal 2)
```bash
uv run python main.py
```

**6. Chat** (terminal 3)
```bash
uv run python scripts/chat.py --session my-session
```
With `AUTH_DISABLED=true`, the CLI's default placeholder token works. With OIDC on, pass a
real access token via `--token` or `ORCHESTRATOR_TOKEN`.

**7. (Optional) Start the webhook approver** (terminal 4) — handles high-risk escalations:
```bash
uv run python scripts/webhook_approver.py
```

### CORS

By default all origins are allowed (`*`). To restrict origins set `CORS_ORIGINS` in `.env`:
```
CORS_ORIGINS=["http://localhost:3000","https://app.example.com"]
```

## API

### Chat
```
POST /chat/{session_id}/message    — send a message (auto-creates session)
GET  /chat/{session_id}/stream     — SSE stream of events
POST /chat/{session_id}/confirm    — approve/reject a pending medium-risk tool call
```

### Sessions
```
POST   /sessions                   — create a session
GET    /sessions                   — list all sessions
GET    /sessions/{session_id}      — session details + message history
DELETE /sessions/{session_id}      — delete a session
```

### Docs
```
GET /docs                    — list available integration docs
GET /docs/integration        — full integration guide (CLAUDE.md)
GET /docs/system-prompt      — system prompt writing guide
GET /docs/ui-components      — shared React component spec
```

Add `?format=md` to any doc endpoint to get raw markdown instead of JSON.
These endpoints are designed to be called as tools by a Claude agent that needs to learn how to integrate the orchestrator.

### Packages
```
GET /packages                          — list available npm packages
GET /packages/orchestrator-ui-latest.tgz — download the @bitswan/orchestrator-ui tarball
```

Install in any frontend app:
```json
"@bitswan/orchestrator-ui": "http://localhost:8000/packages/orchestrator-ui-latest.tgz"
```

No auth required (npm install runs at build time, not in a browser session).

### Agents
```
POST   /agents                     — create an agent (admin, agent-author)
GET    /agents                     — list agents (any signed-in user; system prompt only for authors)
GET    /agents/{agent_id}          — one agent
PUT    /agents/{agent_id}          — change it (see below for who may change what)
DELETE /agents/{agent_id}          — delete it (admin)
POST   /agents/tools/reload        — drop cached tool lists (admin, agent-author)
```

Who may change what:

| Role | Name, prompt, model, metadata, `allowed_roles` | `mcp_servers` |
|---|---|---|
| `admin` | yes | yes |
| `agent-author` | yes | no |
| `connector-admin` | no | yes |

An agent's servers decide which tools, and so which data and actions, it can reach. Writing
agents and picking their servers are therefore separate rights: a platform gives `agent-author`
to whatever builds agents (a coding agent) and `connector-admin` to the component that checks a
server belongs with an agent before attaching it. Both are usually service tokens
(`SERVICE_TOKENS`); a group named after any of these roles never grants it.

### Identity for MCP servers
```
GET /identity/jwks.json      — the public key MCP servers verify X-Orchestrator-Identity with (no auth)
```

Every call (and every tool listing) the orchestrator makes to an MCP server carries a
short-lived ES256 JWT naming the user (`sub`, `roles`) and the server it is for (`aud`). A
server verifies it with this public key and refuses requests without one; see
"Verifying who is calling" in CLAUDE.md.

### Tool policies (admin)
```
GET    /tools                                — every tool of the agents' servers: (tool, server), declared risk, policy
GET    /tool-policies                        — every policy
GET    /tool-policies/{tool}?server=<url>    — one tool's policy on one server
PUT    /tool-policies/{tool}?server=<url>    — set it: allowed_roles, approver_role, risk, approval_timeout
DELETE /tool-policies/{tool}?server=<url>    — remove it (the tool is closed again)
```

A tool is identified by its server and its name, and so is its policy: two servers offering a
tool of the same name (two connectors, or two stages of one connector) each need their own
policy, and neither inherits the other's. `server` is the URL exactly as `GET /tools` lists it.
Policies saved before they were per server have `server: ""` and apply to nothing; `GET /tools`
shows such a policy as `previous_policy` next to each tool of that name, so an admin can set it
again where it belongs. A high-risk request records its tool's server and runs there when
approved.

### Approvals (high-risk escalation)
```
GET  /approvals/pending?role=<role>     — list pending approvals for a role
GET  /approvals/{approval_id}           — get approval details
GET  /approvals/{approval_id}/conversation — the chat behind the request (approver while pending, requester, admin)
POST /approvals/{approval_id}/respond   — approve or reject (called by external system)
POST /approvals/{approval_id}/withdraw  — the requester takes back their own pending request
```

How long a request waits is set per tool in its policy (`PUT /tool-policies/{tool}?server=…`,
`"approval_timeout"` in seconds: omitted or `null` = `APPROVAL_TIMEOUT_SECONDS`, `0` = it never
expires). A request that never expires still ends when an approver decides or the requester
withdraws it; a withdrawn call never runs and the agent is told so
(`approval_request.resolved` with `decision: "withdrawn"`).

An approver decides with context: `GET /approvals/{id}/conversation` returns the conversation
as the requester saw it: their messages, the agent's answers, and each tool call with its arguments and
result (results over 4000 characters are cut; no system prompt). A holder of the
approver role may read it only while the request is pending; the requester and admins always
may. Every read is logged (`audit.approval`, `conversation viewed by=`).

`POST /approvals/{id}/respond` body:
```json
{
  "approved": true,
  "decided_by": "alice@company.com",
  "patched_args": null
}
```
`patched_args` is optional — pass it to override the tool arguments before execution.

All endpoints require `Authorization: Bearer <access_token>`, a Keycloak access token whose
`aud` includes `orchestrator-api`. With `AUTH_DISABLED=true`, any placeholder bearer is accepted.

## SSE Events

The stream at `GET /chat/{id}/stream` emits typed events:

| Event | Payload fields | When |
|-------|---------------|------|
| `text_delta` | `text` | LLM text chunk |
| `tool_call.started` | `call_id`, `tool`, `args` | Tool execution began |
| `tool_call.result` | `call_id`, `tool`, `result` | Tool execution finished |
| `approval_request.created` | `request_id`, `tool`, `risk`, `approver_role` | Agent paused, waiting for approval |
| `approval_request.resolved` | `request_id`, `decision`, `decided_by` | Approval decision received |
| `session.completed` | `message` | Turn finished |
| `error` | `message` | Unrecoverable error |

On reconnect, send the `Last-Event-ID` header and all missed events are replayed.

## Tool Risk Annotations (`::policy::`)

Risk and approver metadata are declared inline in each MCP tool's docstring:

```python
@mcp.tool()
async def approve_invoice(invoice_id: str) -> str:
    """Approve an invoice.

    ::policy::{"risk":"medium"}
    """

@mcp.tool()
async def process_payment(invoice_id: str) -> str:
    """Initiate payment. Requires manager sign-off.

    ::policy::{"risk":"high","approver_role":"finance-manager","approval_policy":"payment-authorisation"}
    """
```

Supported policy fields:

| Field | Values | Default |
|-------|--------|---------|
| `risk` | `low` \| `medium` \| `high` | `medium` |
| `approver_role` | any string | `""` |
| `approval_policy` | any string (informational) | `""` |

## Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_MODEL` | *(required)* | Model identifier, e.g. `openai/gpt-4o` or `anthropic/claude-sonnet-4-6` |
| `LLM_API_KEY` | *(required)* | Provider or LLM proxy API key |
| `LLM_BASE_URL` | `""` | LLM proxy URL (OpenAI-compatible); empty = use provider directly |
| `OIDC_ISSUER_URL` | `""` | Issuer URL (e.g. a Keycloak realm); required unless `AUTH_DISABLED=true` or `OIDC_ISSUER_URLS` is set |
| `OIDC_ISSUER_URLS` | `""` | Several accepted issuers, comma-separated; takes precedence over `OIDC_ISSUER_URL`. Each token is checked against the key set of the issuer it names |
| `OIDC_AUDIENCE` | `""` | Required `aud` value in access tokens, e.g. `orchestrator-api` |
| `AUTH_PROVIDER` | `keycloak` | Selects the role mapper: `keycloak` reads `realm_access.roles`; `groups` reads the standard `groups` claim, each group a role |
| `ADMIN_GROUP` | `""` | With `AUTH_PROVIDER=groups`: the group whose members are orchestrator admins. Groups named `admin`, `agent-author` or `connector-admin` never grant those roles |
| `MCP_IDENTITY_PRIVATE_KEY` | *(required)* | EC P-256 private key (PEM) that signs the `X-Orchestrator-Identity` header sent to MCP servers (ES256, `aud` = the server's URL). Its public key is served at `GET /identity/jwks.json`. Generate with `openssl ecparam -name prime256v1 -genkey -noout \| openssl pkcs8 -topk8 -nocrypt` |
| `SERVICE_TOKENS` | `{}` | Machine callers as JSON, `{"<name>": {"sha256": "<hex of the token>", "roles": [...]}}`; the caller is `service:<name>` |
| `EXTRA_CA_DIR` | `/usr/local/share/ca-certificates/custom` | Extra CA certificates (`.crt`/`.pem`) trusted for HTTPS, e.g. an issuer with a private CA (Docker image only) |
| `AUTH_DISABLED` | `false` | Local dev only — skip token checks; requires `HOST_URL=127.0.0.1` |
| `AUTH_DISABLED_USER_ID` / `AUTH_DISABLED_ROLES` | `local-dev` / `["admin"]` | Identity assumed when auth is disabled |
| `MCP_SERVER_URL` | `http://localhost:8001` | MCP server base URL |
| `DATABASE_URL` | `""` | PostgreSQL URL; empty = in-memory store |
| `WEBHOOK_URL` | `""` | POST target when a high-risk approval is created |
| `WEBHOOK_SECRET` | `""` | HMAC-SHA256 signing key; empty = no signature header |
| `APPROVAL_TIMEOUT_SECONDS` | `3600` | Default for tools whose policy sets no `approval_timeout`: auto-reject approvals after this many seconds; `0` = no timeout |
| `CORS_ORIGINS` | `["*"]` | List of allowed CORS origins |
| `HOST_URL` | `0.0.0.0` | Bind address |
| `PORT` | `8000` | Listen port |

## Webhook Signature

When `WEBHOOK_SECRET` is set, every outbound webhook `POST` includes an `X-Signature-SHA256` header:

```
X-Signature-SHA256: sha256=<hmac-sha256-hex>
```

The signature is computed over the raw JSON request body. Verify it in your receiver to ensure the payload came from this orchestrator.

## Project Structure

```
orchestrator/
├── main.py                  — FastAPI app + lifespan
├── config.py                — settings (pydantic-settings, reads .env)
├── models/
│   ├── messages.py          — ModelMessage, Role
│   ├── events.py            — SSE event types
│   └── approvals.py         — ApprovalRecord dataclass
├── core/
│   ├── session.py           — Session runtime (pub/sub, state, event log)
│   ├── store.py             — SessionStore protocol + PostgresSessionStore
│   ├── engine/
│   │   ├── loop.py          — main agentic loop (run / resume after restart)
│   │   ├── llm.py           — LLM streaming via the OpenAI-compatible provider (core/providers)
│   │   └── tools.py         — tool execution, approval gating, webhook dispatch
│   └── mcp/
│       └── client.py        — MCP Streamable HTTP client + policy parser
├── api/
│   ├── deps.py              — auth + session store dependencies
│   └── routes/
│       ├── chat.py          — chat endpoints (message, stream, confirm)
│       ├── sessions.py      — session CRUD
│       └── approvals.py     — high-risk escalation endpoints
├── db/
│   └── database.py          — SQLAlchemy async engine + schema init
├── mcp_example_server/
│   └── server.py            — Accounts Payable demo MCP server
├── scripts/
│   ├── chat.py              — interactive CLI client
│   ├── webhook_approver.py  — demo webhook receiver for high-risk approvals
│   ├── test_basic_chat.py   — integration test (low-risk tool)
│   └── test_tool_confirm.py — integration test (approval flow)
└── docker-compose.yml       — PostgreSQL 16
```

## Roadmap

- [ ] OAuth / Keycloak JWT auth with role-based approval routing
- [ ] Planning loop with structured plan objects and `plan.*` SSE events
- [ ] Session & agent management UI
- [ ] **Native workflow registry** — first-class `POST /workflows` / `GET /workflows` endpoints on the orchestrator itself; workflows stored centrally, auto-injected as tools (`list_workflows`, `get_workflow_instructions`) into every agent session without requiring MCP server changes. Currently implemented as an app-level pattern (see `CLAUDE.md → Workflows`).
- [ ] **Conversation logging** — persist full interaction traces (user messages, assistant turns, tool calls + args + results, approval decisions, token counts, duration) to a `conversation_logs` table at session completion. Expose `GET /logs`, `GET /logs/{session_id}`, and `GET /logs/export` (NDJSON) for analysis and research use.
- [x] **Docs endpoint** — `GET /docs/integration` serving the integration guide (CLAUDE.md) as structured JSON/markdown so a Claude agent with only orchestrator API access can discover how to wire up a frontend. Also expose `GET /docs/system-prompt-guide`, `GET /docs/ui-components`.
- [x] **npm package serving** — `@bitswan/orchestrator-ui` tarball served at `GET /packages/orchestrator-ui-latest.tgz`. Install via `"@bitswan/orchestrator-ui": "http://<orchestrator-host>/packages/orchestrator-ui-latest.tgz"`. Exports: `useOrchestratorChat`, `ApprovalCard`, `ToolCallBadge`, `MarkdownMessage`, `normalizeInternalPath`, and all TypeScript event types.
