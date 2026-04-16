# Orchestrator

An agentic backend that lets users chat with an LLM that can call tools, with a human-in-the-loop approval gate for medium/high-risk actions. Sessions are persisted in PostgreSQL and multiple users can run concurrently.

## Architecture

```
Client (CLI / React)
    │  REST + SSE
    ▼
Orchestrator (FastAPI)
    ├── core/engine    — agentic loop, LLM streaming, tool execution
    ├── core/store     — session store (in-memory or PostgreSQL)
    └── core/mcp       — MCP client (tool discovery + execution)
         │
         ▼
MCP Server (tools: get_weather, send_alert, ...)
```

## Quick Start

**1. Start PostgreSQL**
```bash
docker compose up -d
```

**2. Configure environment** — copy and edit `.env`:
```
LITELLM_MODEL=openai/gpt-4o
LITELLM_API_KEY=sk-...
API_KEY=dev-secret
DATABASE_URL=postgresql+asyncpg://orchestrator:orchestrator@localhost:5432/orchestrator
```

### CORS

By default all origins are allowed (`*`). To restrict to specific origins set `CORS_ORIGINS` in `.env`:
```
CORS_ORIGINS=["http://localhost:3000","https://app.example.com"]
```

**3. Install dependencies**
```bash
uv sync
```

**4. Start the MCP example server** (terminal 1)
```bash
uv run python mcp_example_server/server.py
```

**5. Start the orchestrator** (terminal 2)
```bash
uv run python main.py
```

**6. Chat** (terminal 3)
```bash
uv run python scripts/chat.py --session my-session
```

If `DATABASE_URL` is not set, the app falls back to an in-memory store (no persistence, data lost on restart).

## API

### Chat
```
POST /chat/{session_id}/message    — send a message (auto-creates session)
GET  /chat/{session_id}/stream     — SSE stream of events
POST /chat/{session_id}/confirm    — approve/reject a pending tool call
```

### Sessions
```
POST   /sessions                   — create a session
GET    /sessions                   — list all sessions
GET    /sessions/{session_id}      — session details + message history
DELETE /sessions/{session_id}      — delete a session
```

All endpoints require `Authorization: Bearer <API_KEY>`.

## SSE Events

The stream emits typed events the frontend can render:

| Event | When |
|---|---|
| `text_delta` | LLM text chunk |
| `tool_call.started` | Tool execution began |
| `tool_call.result` | Tool execution finished |
| `approval_request.created` | Agent paused, waiting for user approval |
| `session.completed` | Turn finished |
| `error` | Something went wrong |

On reconnect, send `Last-Event-ID` and missed events will be replayed.

## Project Structure

```
orchestrator/
├── main.py                  — FastAPI app + lifespan
├── config.py                — settings (pydantic-settings, reads .env)
├── models/
│   ├── messages.py          — ModelMessage, UIMessage, Role
│   └── events.py            — SSE event types
├── core/
│   ├── session.py           — Session runtime (pub/sub, state, event log)
│   ├── store.py             — InMemorySessionStore + PostgresSessionStore
│   ├── engine/
│   │   ├── loop.py          — main agentic loop
│   │   ├── llm.py           — LLM streaming (litellm)
│   │   └── tools.py         — tool execution + approval gating
│   └── mcp/
│       └── client.py        — MCP Streamable HTTP client
├── api/
│   ├── deps.py              — auth + session dependencies
│   └── routes/
│       ├── chat.py          — chat endpoints
│       ├── sessions.py      — session CRUD
│       └── approvals.py     — multi-party approval (stub)
├── mcp_example_server/
│   └── server.py            — example MCP server with two tools
├── scripts/
│   ├── chat.py              — interactive CLI client
│   ├── test_basic_chat.py   — integration test (low-risk tool)
│   └── test_tool_confirm.py — integration test (approval flow)
└── docker-compose.yml       — PostgreSQL 16
```

## Roadmap

- [ ] OAuth / Keycloak JWT auth
- [ ] Multi-party escalation (`/approvals/*` + webhook dispatch)
- [ ] Session & agent management UI endpoints
- [ ] Claude Code-style planning loop (`plan.created`, `plan.step.*` SSE events)
