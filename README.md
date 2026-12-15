# Orchestrator

A backend that adds an AI assistant to an existing application without giving the model the
keys. The model calls the app's tools through [MCP](https://modelcontextprotocol.io); the
orchestrator decides which calls run, which wait for the user's confirmation, and which wait
for an approver, and tells each tool server who the call is for.

![Architecture: the app frontend talks to the orchestrator, which calls the LLM and the tool servers](docs/architecture.png)

- **Risk tiers per tool.** `low` runs, `medium` waits for the user's confirmation, `high` waits
  for an approver with another role. The tool server declares a tier; an administrator can raise it.
- **Default-deny.** A tool is usable only by the roles an administrator allows, and the model
  never sees the tools its user may not call.
- **Identity for tool servers.** Each call carries a short-lived ES256 token naming the user,
  their roles and the target server, so the server can scope records by user.
- **Durable approvals.** A high-risk request survives a restart, can expire, and can be withdrawn;
  its approver can read the conversation behind it.
- **Audit.** JSON log lines name the user and session; every decision is logged.

## Run the demo

Needs Docker and an API key for any OpenAI-compatible LLM endpoint.

```bash
cp .env.example .env              # set LLM_API_KEY (and LLM_BASE_URL / LLM_MODEL if not Requesty)
docker compose up --build         # port 5432 taken? POSTGRES_PORT=5434 docker compose up --build
```

Open <http://localhost:5173> and sign in. Each password is the username.

| User | Try |
|---|---|
| `test-user` | "What can you do?" (read tools only; the example data has none of their invoices) |
| `test-manager` | "Approve INV-001" (medium: a confirmation card), then "Pay INV-001" (high: waits for an approver) |
| `test-admin` | Approve the payment in the admin panel; manage agents and tool policies |

Stop it with `scripts/demo_down.sh` (lists what it removes and asks; `--keep-data` keeps the database).

## Develop

```bash
uv sync
docker compose up -d postgres keycloak
# .env: uncomment the "host" section of .env.example and generate MCP_IDENTITY_PRIVATE_KEY
uv run python mcp_example_server/server.py      # terminal 1, :8001
uv run python src/main.py                       # terminal 2, :8000
uv run python scripts/seed_demo.py              # once: the demo agent and its tool policies
cd demo-dashboard && cp .env.example .env && npm ci && npm run dev    # :5173
```

Tests (unit tests run without a database; the integration tests need the disposable one):

```bash
./scripts/testdb_up.sh && uv run pytest; ./scripts/testdb_down.sh
```

`scripts/bench_overhead.py` measures what the orchestrator adds to a tool call.

## Integrate an app

[`AGENTS.md`](AGENTS.md) is the integration guide, written for a coding agent and readable by
people: the MCP server, agent registration and tool policies, Keycloak login, the chat
component, the SSE events and the full API reference. The chat UI comes from the
`@bitswan/orchestrator-ui` package ([`docs/ui-components-spec.md`](docs/ui-components-spec.md));
[`demo-dashboard/`](demo-dashboard) is a working app built on it.

## Configuration

Settings are environment variables (or `.env`); all of them are in [`src/config.py`](src/config.py).
The main ones:

| Variable | Meaning |
|---|---|
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | The OpenAI-compatible LLM endpoint |
| `DATABASE_URL` | PostgreSQL (`postgresql+asyncpg://…`), required |
| `OIDC_ISSUER_URL` (or `OIDC_ISSUER_URLS`), `OIDC_AUDIENCE` | Accepted token issuer(s) and the audience tokens must carry |
| `MCP_IDENTITY_PRIVATE_KEY` | EC P-256 key (PEM) signing the identity sent to tool servers |
| `MCP_SERVER_URL` | Tool server for agents that name none |
| `WEBHOOK_URL`, `WEBHOOK_SECRET` | Optional: notify approvers; each body is HMAC-SHA256 signed |
| `AUTH_DISABLED=true` | Local development without Keycloak; only with `HOST_URL=127.0.0.1` |

The database schema is created on start. There are no migrations: a database made by an older
version must be recreated.

## Repository

```
src/                  the orchestrator (entry point main.py, settings config.py)
  api/                HTTP routes and auth dependencies
  core/engine/        the agent loop, LLM streaming, tool execution and approvals
  core/mcp/           MCP client and the identity tokens for tool servers
  core/auth/          token verification and role mapping
  core/store/         PostgreSQL repositories
  db/, models/        schema and data models
mcp_example_server/   accounts-payable tool server used by the demo
demo-dashboard/       React demo app: chat, approvals, admin panel
packages/orchestrator-ui/   React components and hooks for the chat UI
keycloak/             development realm with the demo users
scripts/              demo seed and teardown, test database, benchmark
tests/                unit and integration tests
```

## Future work

- **Context management.** A session's history grows without limit and is sent whole on every
  LLM call; long sessions need summarizing or trimming within a token budget.
- **Tool selection.** Every tool the user may call is sent on every call; large tool servers
  need tools loaded on demand or found by search.
- **Approvals.** Approvers are a role plus an optional webhook; next are approvers mapped from
  the identity provider, delivery through Slack, e-mail or ticketing, and risk that depends on
  the arguments (e.g. a payment's amount).
- **Structure.** The engine, the LLM client and the MCP client as injected services, a flatter
  agent loop, plans and `ask_user` outside the tool-call path, and MCP sessions reused across calls.
- **Tool servers.** A reusable base that verifies the identity and declares policies, so a
  new tool server is only its tools.
- **Hardening.** One-time identity tokens (`jti` with a replay cache), LLM retries and more
  provider quirks, and schema migrations.

## License

[Apache License 2.0](LICENSE). Copyright 2026 Jachym Dolezal; see [`NOTICE`](NOTICE).
