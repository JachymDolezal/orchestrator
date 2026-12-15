# Orchestrator — Integration Guide for Coding Agents

You are reading this because you are adding an AI assistant to an existing application.
The orchestrator handles all AI runtime concerns: streaming, approval gates, plan tracking,
audit trail, and session persistence. Your job is to generate thin integration pieces:

1. **MCP server** — a separate Python service that exposes the app's data as tools
2. **Frontend chat component** — a self-contained React component added to the existing UI
3. **Agent registration** — one API call that registers the assistant with its system prompt,
   plus one tool policy per tool (who may use it, who approves it)

Do not re-implement streaming, approval logic, or session management. Those are handled by
the orchestrator. Only generate what is listed here.

---

## Step-by-step integration flow

```
1. Understand the app: read its data models and decide what the assistant should do
2. Generate the MCP server (tools connecting the app's backend to the orchestrator)
3. Write the system prompt  →  save as docs/agent-system-prompt.md in the app's repo
4. Register the agent (POST /agents — system prompt + MCP server URL + allowed_roles, admin token)
5. Set a tool policy for every tool (PUT /tool-policies/{tool}?server=...) — tools are closed until then
6. Add a public Keycloak client for the app + PKCE login in its frontend
7. Generate the frontend chat component (wired to the orchestrator SSE API, sends the user's token)
8. Update the frontend to create sessions with that agent_id
```

**Before writing the system prompt, read [System Prompt Writing Guide](#system-prompt-writing-guide)
below.** The orchestrator already handles approvals, streaming and session persistence, so the
prompt must not repeat that logic.

---

## MCP Server

The MCP server is a **separate Python service** that the orchestrator calls to execute tools.
It runs alongside the app's backend and has direct access to the app's database or API.

### File structure

```
mcp_server/
  main.py          ← entry point
  tools.py         ← tool definitions
  requirements.txt ← mcp[cli], fastapi, uvicorn, sqlalchemy, asyncpg (or whatever the app uses)
```

### Complete example

```python
# tools.py
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("my-app")

@mcp.tool()
async def list_records(status: str = "") -> str:
    """List records from the database, optionally filtered by status.

    ::policy::{"risk": "low"}
    """
    # query your database here
    return '[{"id": "1", "name": "Example"}]'


@mcp.tool()
async def update_record(record_id: str, field: str, value: str) -> str:
    """Update a single field on a record.

    ::policy::{"risk": "medium"}
    """
    # update your database here
    return f'{{"updated": "{record_id}", "field": "{field}", "value": "{value}"}}'


@mcp.tool()
async def delete_record(record_id: str) -> str:
    """Permanently delete a record and all related data.

    ::policy::{"risk": "high"}
    """
    # delete from your database here
    return f'{{"deleted": "{record_id}"}}'
```

```python
# main.py
from tools import mcp

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8001)
```

### Tool writing rules

**Names:** `snake_case`, descriptive — `list_employees` not `get_data`.

**Risk policy** (embed in the docstring after `::policy::`):
- `low` — read-only queries, no side effects
- `medium` — single-record writes (update one field, create one record); the user confirms
- `high` — destructive or bulk operations (delete, bulk update); an approver decides

A missing or invalid marker counts as `high`. The tool server only declares the risk: who may
use the tool and who approves it are set by an administrator (see [Tool policies](#tool-policies)),
and an administrator can raise the risk, never lower it.

**Return value:** always a plain string. For structured data return JSON as a string.

**Always return IDs and navigation links.** The LLM cannot construct entity URLs on its own — it will hallucinate IDs. Every tool that touches a named entity must return the entity's database ID and a pre-built `link` field the LLM can copy verbatim into its response:

```python
# Read tool — include id and link in every row
return _j([{
    "id": str(r["id"]),
    "name": r["name"],
    "link": f"/records/{r['id']}",   # ← points to the most relevant page for this tool
    "status": r["status"],
    ...
} for r in rows])

# Write tool — include id and link in the success response
return _j({
    "success": True,
    "id": str(record_id),
    "link": f"/records/{record_id}",  # ← most relevant tab / view after this action
    "name": record_name,
    ...
})
```

The `link` value should point to the most contextually relevant page:
- a read tool for hours → link to the hours/projects tab
- a write tool that updates a contract → link to the contracts tab
- a create tool → link to the newly created record

Then in the system prompt, tell the LLM: *"Use the `link` field from tool results verbatim. Never construct entity URLs from memory."*

**Errors:** return a JSON string with `"error"` and `"suggestion"` keys so the LLM can self-correct:
```python
return '{"error": "Record not found", "suggestion": "Call list_records to find the correct id"}'
```

**Input schema:** every parameter must have a type annotation. Use `str`, `int`, `float`, `bool`.
Add a docstring line for each parameter explaining valid values.

### Verifying who is calling

Every request the orchestrator sends to an MCP server carries an
`X-Orchestrator-Identity` header: a short-lived ES256 JWT with `sub` (the user the call is
for), `roles`, and `aud` (this server's URL, exactly as the agent lists it in
`mcp_servers`). A tool **list** carries one too, with `sub` = `service:orchestrator` and no
roles. Verify it on every request, and refuse requests without a valid one — a server that
answers anyone is reachable by anything on its network, past every tool policy:

```python
import os
import jwt
from jwt import PyJWKClient

ORCHESTRATOR_URL = os.environ["ORCHESTRATOR_URL"]  # e.g. http://localhost:8000
SELF_URL = os.environ["MCP_SELF_URL"]              # e.g. http://localhost:8001, as in mcp_servers
_keys = PyJWKClient(f"{ORCHESTRATOR_URL}/identity/jwks.json")  # public key; cached

def caller(ctx) -> tuple[str, list[str]]:
    """(user, roles) of a tool call; raises jwt.PyJWTError when it does not verify."""
    req = ctx.request_context.request
    token = req.headers.get("x-orchestrator-identity") if req is not None else None
    if not token:
        raise jwt.InvalidTokenError("missing identity")
    key = _keys.get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["ES256"], audience=SELF_URL,
                        options={"require": ["exp", "iat", "sub", "aud"]})
    return claims["sub"], claims.get("roles", [])
```

Take the user only from this, never from a tool argument (the model fills arguments, and a
prompt injection can put any name there). The server holds only the public key, so it can
verify identities but never mint one; `aud` stops it replaying an identity it received
against another server.

### Running the MCP server

```bash
cd mcp_server
pip install -r requirements.txt
python main.py
# Server starts at http://localhost:8001
# Orchestrator will connect to http://localhost:8001/mcp
```

### Workflows (recommended)

If the app has multi-step operations that should always execute in the same way (monthly reports, onboarding sequences, bulk contract renewals), add a `workflows` table to the app's database and expose two tools:

```python
@mcp.tool()
async def list_workflows() -> str:
    """List all active workflow definitions. Call this when the user requests a
    multi-step operation to check whether a predefined procedure exists.

    ::policy::{"risk": "low"}
    """
    rows = await pool.fetch(
        "SELECT name, body FROM workflows WHERE is_active = TRUE ORDER BY name"
    )
    if not rows:
        return '{"workflows": [], "message": "No workflows defined."}'
    return json.dumps([{
        "name": r["name"],
        "preview": (r["body"] or "")[:150].strip(),
    } for r in rows])


@mcp.tool()
async def get_workflow_instructions(name: str) -> str:
    """Get full step-by-step instructions for a named workflow (partial match).
    Execute the steps in order. Ask the user for missing info before starting.

    ::policy::{"risk": "low"}
    """
    rows = await pool.fetch(
        "SELECT name, body FROM workflows WHERE is_active = TRUE AND name ILIKE $1 LIMIT 1",
        f"%{name}%",
    )
    if not rows:
        available = await pool.fetch("SELECT name FROM workflows WHERE is_active = TRUE")
        return json.dumps({
            "error": f"Workflow '{name}' not found",
            "available": [r["name"] for r in available],
            "suggestion": "Call list_workflows and use the exact name.",
        })
    return json.dumps({"name": rows[0]["name"], "instructions": rows[0]["body"]})
```

Then in your system prompt, add a **Workflows** section:

```
## Workflows

Named workflows define exact steps for common operations. Before performing any
multi-step task, call list_workflows to check if one exists. If it does, call
get_workflow_instructions and follow those steps exactly, in order.
If the user asks "can you see the workflows?", always call list_workflows and show them.
```

The `workflows` table minimal schema:
```sql
CREATE TABLE workflows (
    id         TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
    name       TEXT NOT NULL,
    body       TEXT NOT NULL DEFAULT '',
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Workflow `body` is plain markdown. Users edit it in the app's Settings UI. The AI reads and executes it verbatim — no parsing or interpretation needed.

---

## Frontend Chat Component

> **Shared UI components — read [`docs/ui-components-spec.md`](docs/ui-components-spec.md) first.**
> The orchestrator defines a standard set of React components (approval card, tool badge,
> markdown renderer, SSE streaming hook) that every integration must use consistently.
> They ship as the `@bitswan/orchestrator-ui` package (`packages/orchestrator-ui`);
> `demo-dashboard/src/ChatPage.tsx` is a working app built on it.
> Do not invent your own approval UI or markdown renderer — use the package.

Generate a self-contained React component. Copy it into the existing app's component directory.
Do not create a separate package. The component must handle all orchestrator communication internally.

### Authentication (Keycloak, Authorization Code + PKCE)

The orchestrator has **no static API key**. Every request carries the logged-in user's own
Keycloak access token: `Authorization: Bearer {access_token}`. The orchestrator only verifies
it (signature via JWKS, `iss`, `aud`, `exp`). It never runs a login flow itself.

Never put a secret in a `VITE_*` variable — those are baked into the public JS bundle.

To wire up a new app:

1. **Keycloak client** — add one per app in `keycloak/realm-export.json` (dev) or the
   Keycloak admin console. Copy the `dashboard` client: `publicClient: true`, standard flow
   on, `directAccessGrantsEnabled: false`, `pkce.code.challenge.method: S256`, and set
   `redirectUris` / `webOrigins` to the app's URL.
   **Keep the `orchestrator-audience` mapper** (`included.custom.audience: orchestrator-api`) —
   without it the token's `aud` doesn't include the orchestrator and every call returns 401.
2. **Login in the frontend** — add `react-oidc-context` and wrap the app in `AuthProvider`.
   Reference config: `demo-dashboard/src/authConfig.ts` (PKCE is the library's default for a
   public client).
3. **Send the token** — the chat component reads `auth.user?.access_token` from `useAuth()`
   and sends it as the bearer (see the template below). Read it at request time, not once at
   mount: `oidc-client-ts` silently renews it, and a captured value goes stale after
   `accessTokenLifespan` (5 min in the dev realm).

For local development without Keycloak, run the orchestrator with `AUTH_DISABLED=true`
(requires `HOST_URL=127.0.0.1`); any placeholder bearer is then accepted. See
`demo-dashboard/.env.example` (`VITE_DEV_NO_AUTH`).

### API contract

All requests require: `Authorization: Bearer {access_token}` (the user's Keycloak token, see above)

| Action | Method | Path | Body | Response |
|--------|--------|------|------|----------|
| Create session | POST | `/sessions` | `{"agent_id": "..."}` | `{"session_id": "..."}` |
| Send message | POST | `/chat/{session_id}/message` | `{"message": "..."}` | 202 accepted |
| Stream events | GET | `/chat/{session_id}/stream` | — | SSE stream |
| Confirm approval | POST | `/chat/{session_id}/confirm` | `{"approved": bool, "args": {}}` | 200 |
| Cancel | POST | `/chat/{session_id}/cancel` | — | 200 |

### SSE event reference

Connect with `fetch` + `ReadableStream`. Every event has `event:` and `data:` fields.
Parse `data` as JSON. Handle each event type:

| `event` | `data` fields | What to do |
|---------|---------------|------------|
| `text_delta` | `text: string` | Append to the current streaming assistant bubble |
| `tool_call.started` | `call_id, tool, args` | Show an inline "using tool…" indicator |
| `tool_call.result` | `call_id, tool, result` | Hide the indicator |
| `approval_request.created` | `request_id, tool, args, call_id, risk, approver_role` | Push an approval card into the message list; disable input |
| `approval_request.resolved` | `request_id, decision, decided_by` | Update the card to show the decision (`approved`, `rejected`, `time_out` or `withdrawn`) |
| `plan.created` | `plan_id, goal, steps: [{id, description}]` | Show a plan tracker with all steps |
| `plan.step.started` | `plan_id, step_id, description` | Highlight the current step |
| `plan.step.completed` | `plan_id, step_id` | Mark step as done |
| `plan.step.failed` | `plan_id, step_id, reason` | Mark step as failed |
| `plan.failed` | `plan_id, message` | Show failure, dismiss tracker |
| `plan.cancelled` | `plan_id` | Dismiss tracker |
| `session.completed` | `message` | End streaming, re-enable input |
| `session.cancelled` | — | Re-enable input |
| `session.awaiting_input` | `question` | Re-enable input (agent is waiting for user reply) |
| `session.iteration_limit` | `message` | Conversation hit iteration limit — show iteration limit prompt (see below), disable input until user chooses an action |
| `error` | `message` | Show error in message list, re-enable input |

### Key design rule — approvals are inline, not modal

When `approval_request.created` arrives, **push an approval card into the message list**
at the current position — do not use a modal, a footer bar, or a text prompt.
The conversation pauses visually at that card. When the user clicks Approve or Reject,
POST to `/confirm` and update the card in place to show the outcome. Streaming then resumes.

For `risk: "high"` the card shows "Waiting for external approval…" with no buttons
(the decision comes via webhook from an external system).

### Session management — iteration limit

When `session.iteration_limit` arrives, the session has hit `MAX_ITERATIONS` and the engine
will not process any further messages in that session. Disable the input and show a prompt
**above the text field** (not a modal, not a toast) with two choices:

**"Summarize & continue"** — keeps the conversation going without losing context:
1. Extract text content from the current `items` list (user + assistant messages only).
2. Truncate if the history is very long (e.g. keep the last 5 000 characters).
3. Clear all local state (session ID, message list, busy flag).
4. Create a new session via `POST /sessions`.
5. Send a hidden bootstrap message:
   ```
   You are resuming a conversation that hit its iteration limit.
   Below is the conversation history from the previous session:

   <history>

   Briefly acknowledge that you have this context and are ready to continue.
   ```
6. Stream the AI's acknowledgment response normally — that becomes the first visible message.

**"New conversation"** — hard reset: clear state, delete the session reference, start fresh.

The input stays disabled while the summarize bootstrap is streaming. After the AI acknowledges,
input is re-enabled and the user continues as normal.

**Do not** store the bootstrap message as a visible user bubble — only the AI's acknowledgment
should appear in the message list. This avoids showing a wall of raw conversation history.

```tsx
// Minimal summarize implementation
const handleSummarize = useCallback(async () => {
  const parts: string[] = []
  for (const item of items) {
    if (item.kind === 'text' && item.content.trim())
      parts.push(`${item.role === 'user' ? 'User' : 'Assistant'}: ${item.content.trim()}`)
  }
  let history = parts.join('\n\n')
  if (history.length > 5000) history = '[Earlier messages omitted]\n\n' + history.slice(-5000)

  const ctxMsg =
    `You are resuming a conversation that hit its iteration limit. ` +
    `Below is the conversation history:\n\n${history}\n\n` +
    `Briefly acknowledge you have this context and are ready to continue.`

  // Reset state, create new session, send bootstrap, stream response
  sessionStorage.removeItem('orchestrator-session-id')
  setIterationLimitReached(false)
  setItems([])
  setBusy(true)

  const abortCtrl = new AbortController()
  const sessResp = await fetch(`${ORCHESTRATOR_URL}/sessions`, { method: 'POST', headers: h, body: JSON.stringify({ agent_id: AGENT_ID }) })
  const { session_id: sid } = await sessResp.json()
  sessionStorage.setItem('orchestrator-session-id', sid)
  setSessionId(sid)

  await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/message`, { method: 'POST', headers: h, body: JSON.stringify({ message: ctxMsg }) })
  await runSSEStream(sid, abortCtrl.signal)  // your shared SSE reader function
  setBusy(false)
}, [items, runSSEStream])
```

### Component template

```tsx
// OrchestratorChat.tsx
import { useState, useRef } from 'react'
import { useAuth } from 'react-oidc-context'

const ORCHESTRATOR_URL = import.meta.env.VITE_ORCHESTRATOR_URL ?? 'http://localhost:8000'
const AGENT_ID         = import.meta.env.VITE_ORCHESTRATOR_AGENT_ID ?? ''

// ── Message types ─────────────────────────────────────────────────────────────

type TextMessage = { kind: 'text'; role: 'user' | 'assistant'; content: string }
type ApprovalMessage = {
  kind: 'approval'
  request_id: string
  tool: string
  args: Record<string, unknown>
  risk: string
  approver_role: string
  state: 'pending' | 'approved' | 'rejected' | 'waiting_external'
  decided_by?: string
}
type ChatMessage = TextMessage | ApprovalMessage

// ── Component ─────────────────────────────────────────────────────────────────

export default function OrchestratorChat() {
  const [sessionId, setSessionId]   = useState<string | null>(null)
  const [messages, setMessages]     = useState<ChatMessage[]>([])
  const [input, setInput]           = useState('')
  const [busy, setBusy]             = useState(false)
  const abortRef                    = useRef<AbortController | null>(null)
  const auth                        = useAuth()

  // Rebuilt every render, so each request picks up the silently-renewed token
  const h = { Authorization: `Bearer ${auth.user?.access_token ?? ''}`, 'Content-Type': 'application/json' }

  // ── Session init ───────────────────────────────────────────────────────────

  async function getOrCreateSession(): Promise<string> {
    if (sessionId) return sessionId
    const res = await fetch(`${ORCHESTRATOR_URL}/sessions`, {
      method: 'POST', headers: h,
      body: JSON.stringify({ agent_id: AGENT_ID }),
    })
    const { session_id } = await res.json()
    setSessionId(session_id)
    return session_id
  }

  // ── Send message ───────────────────────────────────────────────────────────

  async function sendMessage() {
    if (!input.trim() || busy) return
    const text = input.trim()
    setInput('')
    setMessages(m => [...m, { kind: 'text', role: 'user', content: text }])
    setBusy(true)

    const sid = await getOrCreateSession()
    await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/message`, {
      method: 'POST', headers: h, body: JSON.stringify({ message: text }),
    })

    abortRef.current = new AbortController()
    await streamEvents(sid, abortRef.current.signal)
  }

  // ── SSE stream ─────────────────────────────────────────────────────────────

  async function streamEvents(sid: string, signal: AbortSignal) {
    const res = await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/stream`, { headers: h, signal })
    const reader = res.body!.getReader()
    const dec = new TextDecoder()
    let buf = '', eventType = '', eventData = ''

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() ?? ''

        for (const line of lines) {
          if (line.startsWith('event: '))      eventType = line.slice(7).trim()
          else if (line.startsWith('data: '))  eventData = line.slice(6).trim()
          else if (line === '' && eventType) {
            handleEvent(sid, eventType, eventData ? JSON.parse(eventData) : {})
            eventType = ''; eventData = ''
          }
        }
      }
    } catch (e: any) {
      if (e?.name !== 'AbortError') {
        setMessages(m => [...m, { kind: 'text', role: 'assistant', content: `Connection error: ${e?.message}` }])
      }
    } finally {
      setBusy(false)
    }
  }

  // ── Event handler ──────────────────────────────────────────────────────────

  function handleEvent(sid: string, type: string, data: any) {
    switch (type) {

      case 'text_delta':
        setMessages(m => {
          const last = m[m.length - 1]
          if (last?.kind === 'text' && last.role === 'assistant') {
            return [...m.slice(0, -1), { ...last, content: last.content + data.text }]
          }
          return [...m, { kind: 'text', role: 'assistant', content: data.text }]
        })
        break

      // Approval card pushed inline into the message list
      case 'approval_request.created': {
        const isExternal = data.risk === 'high'
        const card: ApprovalMessage = {
          kind: 'approval',
          request_id: data.request_id,
          tool: data.tool,
          args: data.args,
          risk: data.risk,
          approver_role: data.approver_role,
          state: isExternal ? 'waiting_external' : 'pending',
        }
        setMessages(m => [...m, card])
        break
      }

      case 'approval_request.resolved':
        setMessages(m => m.map(msg =>
          msg.kind === 'approval' && msg.request_id === data.request_id
            ? { ...msg, state: data.decision, decided_by: data.decided_by }
            : msg
        ))
        break

      case 'session.completed':
      case 'session.cancelled':
      case 'session.awaiting_input':
        setBusy(false)
        break

      case 'error':
        setMessages(m => [...m, { kind: 'text', role: 'assistant', content: `Error: ${data.message}` }])
        setBusy(false)
        break
    }
  }

  // ── Approval confirm ───────────────────────────────────────────────────────

  async function confirm(requestId: string, approved: boolean, args: Record<string, unknown>) {
    if (!sessionId) return
    // Optimistically update card state
    setMessages(m => m.map(msg =>
      msg.kind === 'approval' && msg.request_id === requestId
        ? { ...msg, state: approved ? 'approved' : 'rejected' }
        : msg
    ))
    await fetch(`${ORCHESTRATOR_URL}/chat/${sessionId}/confirm`, {
      method: 'POST', headers: h,
      body: JSON.stringify({ approved, args }),
    })
  }

  // ── Cancel ─────────────────────────────────────────────────────────────────

  async function cancel() {
    if (!sessionId) return
    abortRef.current?.abort()
    await fetch(`${ORCHESTRATOR_URL}/chat/${sessionId}/cancel`, { method: 'POST', headers: h })
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>

      {/* Message list */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
        {messages.map((msg, i) => {
          if (msg.kind === 'text') {
            return (
              <div key={i} style={{ textAlign: msg.role === 'user' ? 'right' : 'left', marginBottom: 8 }}>
                <span style={{
                  display: 'inline-block',
                  background: msg.role === 'user' ? '#f60' : '#f0f0f0',
                  color: msg.role === 'user' ? '#fff' : '#000',
                  padding: '8px 14px', borderRadius: 12, maxWidth: '75%',
                  whiteSpace: 'pre-wrap', textAlign: 'left',
                }}>
                  {msg.content}
                </span>
              </div>
            )
          }

          // Approval card — inline in the message flow
          if (msg.kind === 'approval') {
            const resolved = msg.state === 'approved' || msg.state === 'rejected'
            const waiting  = msg.state === 'waiting_external'
            return (
              <div key={i} style={{
                margin: '12px 0', padding: 14, borderRadius: 10,
                border: `1px solid ${resolved ? (msg.state === 'approved' ? '#4caf50' : '#f44336') : '#ff9800'}`,
                background: resolved ? (msg.state === 'approved' ? '#f1fff1' : '#fff1f1') : '#fff8e1',
              }}>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>
                  {waiting ? '⏳ Waiting for external approval' : resolved ? `✓ ${msg.state}` : '⚠ Approval required'}
                  {msg.decided_by && <span style={{ fontWeight: 400, marginLeft: 8 }}>by {msg.decided_by}</span>}
                </div>
                <div style={{ fontSize: 13, marginBottom: 8 }}>
                  <strong>Tool:</strong> {msg.tool} &nbsp;
                  <span style={{ color: '#888' }}>risk: {msg.risk}</span>
                  {msg.approver_role && msg.approver_role !== 'user' &&
                    <span style={{ color: '#888' }}> · approver: {msg.approver_role}</span>}
                </div>
                <pre style={{ fontSize: 12, background: '#f5f5f5', padding: 8, borderRadius: 6, overflowX: 'auto' }}>
                  {JSON.stringify(msg.args, null, 2)}
                </pre>
                {msg.state === 'pending' && (
                  <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                    <button
                      onClick={() => confirm(msg.request_id, true, msg.args)}
                      style={{ padding: '6px 18px', background: '#4caf50', color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer' }}
                    >
                      Approve
                    </button>
                    <button
                      onClick={() => confirm(msg.request_id, false, msg.args)}
                      style={{ padding: '6px 18px', background: '#f44336', color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer' }}
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            )
          }
        })}
      </div>

      {/* Input bar */}
      <div style={{ display: 'flex', gap: 8, padding: 12, borderTop: '1px solid #ddd' }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !e.shiftKey && sendMessage()}
          disabled={busy}
          placeholder="Ask the assistant…"
          style={{ flex: 1, padding: '8px 12px', borderRadius: 8, border: '1px solid #ccc' }}
        />
        {busy
          ? <button onClick={cancel} style={{ padding: '8px 16px', borderRadius: 8 }}>Cancel</button>
          : <button onClick={sendMessage} style={{ padding: '8px 16px', borderRadius: 8 }}>Send</button>
        }
      </div>
    </div>
  )
}
```

### Environment variables (add to the app's `.env`)

```
VITE_ORCHESTRATOR_URL=http://localhost:8000
VITE_OIDC_ISSUER=http://localhost:8080/realms/orchestrator
VITE_OIDC_CLIENT_ID=my-app            # the app's public Keycloak client
VITE_ORCHESTRATOR_AGENT_ID=uuid-from-post-agents
```

None of these are secrets — that is the point. There is no `VITE_ORCHESTRATOR_API_KEY`.

---

## Agent Registration

After the MCP server is running, register the agent once. `/agents` writes require the
`admin` (or `agent-author`) realm role. Pick the credential by who is calling:

- **A human** — log in to the dashboard as an admin and create the agent in the admin
  panel (`demo-dashboard/src/AdminPanel.tsx`). It uses that admin's own PKCE token, so no
  curl or extra credential is needed.
- **A script or CI** — use the **client-credentials** grant with a confidential Keycloak
  client whose service account holds `admin`. The dev realm ships one:
  `orchestrator-automation` / `dev-automation-secret`. In real deployments, keep the
  secret in the CI secret store, never in the repo or a frontend.

Never use the password grant: it is disabled on the public `dashboard` client.

```bash
TOKEN=$(curl -sf -X POST http://localhost:8080/realms/orchestrator/protocol/openid-connect/token \
  -d grant_type=client_credentials \
  -d client_id=orchestrator-automation \
  -d client_secret="$KC_AUTOMATION_CLIENT_SECRET" | jq -r .access_token)

curl -X POST http://localhost:8000/agents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My App Assistant",
    "system_prompt": "You are an AI assistant embedded in My App...",
    "mcp_servers": ["http://localhost:8001"],
    "allowed_roles": ["user"],
    "metadata": {"app": "my-app"}
  }'
# Response: {"agent_id": "uuid-here", ...}
# Set AGENT_ID in the frontend component to this value.
```

`allowed_roles` says who may start a session with the agent: `"*"` = anyone signed in,
empty = admins only.

### Tool policies

Every tool is **closed until an administrator sets its policy**: without one, only admins
may call it. A policy belongs to a tool on one server (`server` = the URL exactly as the agent
lists it) and says who may call it and, for a high-risk tool, who approves:

```bash
curl -X PUT "http://localhost:8000/tool-policies/delete_record?server=http://localhost:8001" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"allowed_roles": ["manager"], "approver_role": "admin", "approval_timeout": 86400}'
```

- `allowed_roles` — who may call it (`"*"` = anyone signed in)
- `approver_role` — who decides its high-risk calls; required for a high-risk tool
- `risk` — optional, raises the tool's declared tier, never lowers it
- `approval_timeout` — seconds a high-risk call waits (`0` = never expires; omitted = server default)

A policy can be set only for a tool the server currently offers (`GET /tools` lists them;
`POST /agents/tools/reload` refreshes the list). Admins can also set policies in the
dashboard's admin panel.

A full working example of both steps is `scripts/seed_demo.py`.

---

## System Prompt Writing Guide

The system prompt is the single most important thing for assistant quality.

**Do not put the orchestrator's job in the prompt.** It pauses every medium- and high-risk
tool call for the user's confirmation or an approver's decision, according to the tool's
policy; the model only sees the result, or that the call was rejected. So never write "ask
the user to confirm before calling a write tool" or "escalate to a manager": the model would
ask twice, or refuse to call the tool. Likewise nothing about streaming, remembering earlier
sessions, or plan states. Just call the tool.

Include:

**1. Role and context** — what the app is, who the user is, what the assistant can help with.

**2. Tool usage rules:**
- Always query the database before answering questions about data (never invent)
- For write operations: say what will change, then call the tool (the orchestrator asks for confirmation when the policy requires it)
- After any write: immediately call a read tool to verify the change was saved
- If a tool returns an error with a `suggestion`, follow it

**3. Data format rules** — currency symbols, date formats, language (if not English).

**4. Boundaries** — what the assistant should not do (e.g. "do not modify payroll records directly").

**Example:**
```
You are an AI assistant embedded in the Workforce HR platform. You help HR managers
query and update employee records, contracts, and payroll data.

Rules:
- Always query the database before answering questions — never guess at data values
- Before updating any record: tell the user what you are about to change, then call the tool;
  the orchestrator asks for confirmation when one is needed
- After any update: call a read tool to confirm the change was saved correctly
- If a tool returns {"error": ...}, read the "suggestion" field and follow it
- Respond in the same language the user writes in
- Format money as "60 000 CZK", dates as "DD.MM.YYYY"
```

---

## Orchestrator API Reference

Base URL: configured per deployment (e.g. `http://localhost:8000`)
Auth: `Authorization: Bearer {access_token}` on every request — a Keycloak access token
with `aud` containing `orchestrator-api` (user PKCE token from a browser, client-credentials
token from scripts/CI). See [Authentication](#authentication-keycloak-authorization-code--pkce).

### Agents

| Method | Path | Description |
|--------|------|-------------|
| POST | `/agents` | Create agent → 201 `{agent_id, name, system_prompt, mcp_servers, model, metadata}` |
| GET | `/agents` | List all agents |
| GET | `/agents/{agent_id}` | Get one agent |
| PUT | `/agents/{agent_id}` | Update agent (partial — only provided fields) |
| DELETE | `/agents/{agent_id}` | Delete agent → 204 |
| POST | `/agents/tools/reload` | Invalidate MCP tool cache; body `{"mcp_urls": []}` (empty = all) |

### Sessions

| Method | Path | Description |
|--------|------|-------------|
| POST | `/sessions` | Create session; body `{"agent_id": "...", "session_id": "optional", "metadata": {}}` |
| GET | `/sessions` | List sessions |
| GET | `/sessions/{session_id}` | Get session with message history |
| DELETE | `/sessions/{session_id}` | Delete session → 204; **409** while it runs or has a pending high-risk approval (withdraw it first). Show the `detail` to the user |

### Chat

| Method | Path | Description |
|--------|------|-------------|
| POST | `/chat/{session_id}/message` | Send message → 202 (async) |
| GET | `/chat/{session_id}/stream` | SSE event stream (use `Last-Event-ID` header for reconnect) |
| POST | `/chat/{session_id}/confirm` | Resolve medium-risk approval; body `{"approved": bool, "args": {}}` |
| POST | `/chat/{session_id}/cancel` | Cancel the running turn |

### Approvals (high-risk escalation)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/approvals/pending?role=manager` | List pending approvals for a role |
| GET | `/approvals/{approval_id}` | Get approval details |
| GET | `/approvals/{approval_id}/conversation` | The chat behind the request: user and agent messages, and tool calls with their arguments and results (no system prompt). The approver may read it while the request is pending; the requester and admins always may |
| POST | `/approvals/{approval_id}/respond` | Resolve; body `{"approved": bool, "decided_by": "name"}` |
| POST | `/approvals/{approval_id}/withdraw` | The requester takes back their own pending request (no body); the tool does not run |

### Tool policies (admin)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/tools` | Every tool of the agents' servers: tool, server, declared risk, policy, effective risk |
| GET | `/tool-policies` | Every policy |
| GET / PUT / DELETE | `/tool-policies/{tool}?server=<url>` | One tool's policy; PUT body `{allowed_roles, approver_role, risk, approval_timeout}` |

### Other

| Method | Path | Description |
|--------|------|-------------|
| GET | `/identity/jwks.json` | Public key MCP servers verify `X-Orchestrator-Identity` with (no auth) |
| GET | `/docs`, `/docs/{name}` | This guide (`integration`) and the UI spec (`ui-components`); `?format=md` for markdown |
| GET | `/packages/orchestrator-ui-latest.tgz` | The `@bitswan/orchestrator-ui` tarball (no auth) |
| GET | `/healthz` | Liveness |

A high-risk request expires after the tool policy's `approval_timeout` (seconds, set by an
admin; `0` = never). Give the user a way to withdraw a request they no longer need: the
UI package's `useOrchestratorChat` returns `withdraw(requestId)`, and `ApprovalCard` shows a
Withdraw button for a waiting request when you pass `onWithdraw`. The approver sees the
conversation that led to the request, and the card tells the requester so.

---

## Common Pitfalls

Issues discovered when integrating the orchestrator into real apps.

### 1. SSE requires fetch, not EventSource

The browser's native `EventSource` API cannot send custom headers, so
`Authorization: Bearer {access_token}` cannot be attached. Use `fetch` + `ReadableStream` for the
`/chat/{session_id}/stream` endpoint:

```tsx
const resp = await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/stream`, {
  headers: { Authorization: `Bearer ${auth.user?.access_token ?? ''}` },
  signal: abortController.signal,
})
const reader = resp.body!.getReader()
// parse SSE lines manually (see component template above)
```

Store the `AbortController` instead of the `EventSource` reference, and call `.abort()` on cancel or clear.

The token is checked only when the stream connects, so an open stream survives token
expiry. A **reconnect** must read the current `auth.user.access_token`. Don't reuse a value
captured when the first stream opened, or the reconnect gets a 401 once the token rotates.

### 2. MCP tools cannot import from the app's backend internals

The MCP server is a separate Python process. It cannot do `from app.routers.x import y`.

**For read operations:** connect to the same PostgreSQL database directly with `asyncpg` or
SQLAlchemy. Define only the tables you need — you don't need to duplicate all ORM models.

**For operations that require complex business logic** (PDF generation, template rendering,
tax calculations): expose a dedicated HTTP endpoint in the app's backend and call it from
the MCP tool using `httpx`:

```python
@mcp.tool()
async def generate_document(employee_id: str, contract_id: str) -> str:
    """Generate a PDF document via the backend service.
    ::policy::{"risk": "medium"}
    """
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{HR_BACKEND_URL}/hr/employees/{employee_id}/contracts/{contract_id}/generate-document",
            json={"doc_type": "contract"},
        )
        return resp.text
```

### 3. FastMCP optional parameters — use empty-string defaults

FastMCP does not cleanly support `Optional[str] = None` parameters. Use empty strings
as defaults and convert to `None` inside the implementation:

```python
# Do this:
@mcp.tool()
async def search_records(name: str = "", status: str = "") -> str:
    return await _search(name=name or None, status=status or None)

# Not this (may cause schema issues):
@mcp.tool()
async def search_records(name: Optional[str] = None) -> str: ...
```

### 4. Agent ID bootstrapping

The `VITE_ORCHESTRATOR_AGENT_ID` env var must be set **after** the agent is registered.
The typical workflow:

```bash
# 1. Start the MCP server
cd mcp-server && uv run python main.py

# 2. Start the orchestrator
cd orchestrator && uv run python src/main.py

# 3. Register the agent (one-time) — via the admin panel, or with a
#    client-credentials token (see "Agent Registration")
curl -X POST http://localhost:8000/agents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "HR Assistant", "system_prompt": "...", "mcp_servers": ["http://localhost:8001"]}'
# → {"agent_id": "abc-123", ...}

# 4. Set in frontend .env
echo "VITE_ORCHESTRATOR_AGENT_ID=abc-123" >> .env

# 5. Rebuild / restart the frontend dev server
```

For development, it is fine to leave `VITE_ORCHESTRATOR_AGENT_ID` empty — the frontend
will create an agent-less session that uses the orchestrator's default model with no system prompt.

### 5. asyncpg vs SQLAlchemy in the MCP server

For a brand-new MCP server with raw SQL:
- **asyncpg** — simpler, no ORM overhead, works great for SELECT and parameterised INSERT/UPDATE
- **SQLAlchemy async** — better if you want query building helpers or already have models

Both are fine. The example in this guide uses asyncpg. Use `$1, $2, ...` for positional
parameters (asyncpg style), not `?` (sqlite style) or `%(name)s` (psycopg2 style).
