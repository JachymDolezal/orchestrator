# UI Components Specification — Orchestrator Chat

Every app that integrates the orchestrator must use a consistent set of UI components
for the chat interface. This ensures approval cards, tool indicators, and message
formatting look and behave the same across all integrations.

## Status

These components ship as the `@bitswan/orchestrator-ui` package
(`packages/orchestrator-ui`). `demo-dashboard/src/ChatPage.tsx` is a working app built
on it. Do not design your own approval UI or markdown renderer — import them:

```tsx
import { ApprovalCard, ToolCallBadge, useOrchestratorChat } from '@bitswan/orchestrator-ui'
```

### Theming

The components read these CSS variables: `--surface`, `--surface2`, `--text`,
`--text-muted`, `--border`, `--primary`, `--success`, `--error`. Without them they
fall back to a light theme with dark text. An app with a dark mode must set them,
or the cards stay light. `demo-dashboard/src/index.css` maps them to its shadcn tokens.

---

## Required components

### 1. `ApprovalCard`

Renders inline in the message list when `approval_request.created` is received.
Never use a modal, a footer bar, or a text prompt for approvals.

**Must:**
- Show the action name in plain English (not the raw tool name — map `create_employee` → "Create employee")
- Show each argument as a labeled field/value row — no raw JSON
- Format field names from `snake_case` to readable labels (`hire_date` → "Hire date")
- Hide empty/null/undefined fields
- Show a risk badge (`Needs approval` for medium, `High risk` for high)
- Show Approve / Reject buttons when `state === 'pending'`
- Show a resolved state (✓ Approved / ✗ Rejected) after the decision, in place of the buttons
- Show "Waiting for external approval…" for `state === 'waiting_external'` with no buttons

**Must not:**
- Show raw JSON
- Use a modal or overlay
- Block the rest of the message list while pending

**Reference field label map** (extend as needed per app):

```ts
const FIELD_LABELS: Record<string, string> = {
  first_name: 'First name', last_name: 'Last name', name: 'Employee',
  employee_name: 'Employee', email_work: 'Work email', email_personal: 'Personal email',
  phone_work: 'Work phone', phone_personal: 'Personal phone',
  department: 'Department', position: 'Position', hire_date: 'Hire date',
  contract_type: 'Contract type', employer: 'Employer',
  hourly_rate: 'Hourly rate', monthly_rate: 'Monthly rate',
  valid_from: 'Valid from', valid_to: 'Valid to',
  weekly_hours: 'Weekly hours', field: 'Field', value: 'New value',
}
```

---

### 2. `ToolCallBadge`

Rendered inline in the message list between assistant turns when the agent calls a tool.

**Must:**
- Show a spinner while the tool is running (`done === false`)
- Show a checkmark when the tool completes (`done === true`)
- Show the tool name
- Optionally show a truncated result preview (≤ 60 chars) when done
- Never block the message list or show a loading overlay

---

### 3. Markdown renderer

Assistant messages must be rendered as markdown, not raw text.

**Must support:**
- `**bold**`
- `` `inline code` ``
- `[label](url)` links — internal SPA paths must use the app's router (`navigate()`), not full page reloads
- `## headings` (h1–h3)
- `- ` and `* ` bullet lists
- `1. ` numbered lists
- Pipe tables (`| col | col |` with `| --- | --- |` separator row)

**Must not:**
- Use `dangerouslySetInnerHTML` (XSS risk — tool results may contain user-generated text)
- Depend on an external markdown library (keep it self-contained)

---

### 4. SSE streaming hook / logic

The SSE connection must be opened with `fetch` + `ReadableStream`, not `EventSource`,
because `EventSource` cannot send the `Authorization` header.

**Must handle all event types** (see `CLAUDE.md` → SSE event reference):
`text_delta`, `tool_call.started`, `tool_call.result`,
`approval_request.created`, `approval_request.resolved`,
`plan.created`, `plan.step.started`, `plan.step.completed`, `plan.step.failed`,
`plan.failed`, `plan.cancelled`,
`session.completed`, `session.cancelled`, `session.awaiting_input`,
`session.iteration_limit`, `error`

**Must:**
- Stream text deltas into the current assistant bubble as they arrive
- Open a fresh stream per message (not one persistent connection)
- Abort the stream and call `POST /cancel` when the user clicks Stop
- Persist `session_id` in `sessionStorage` so page refreshes don't lose the session

---

### 5. `AgentPicker` (optional, package 0.3.0+)

For a page that lets the user choose between several agents. It renders the
agents it is given (`{agent_id, name, description?}`) and fetches nothing: the
app decides which agents a page offers. `GET /agents` already holds only the
agents the caller may start a session with, so a list built from it never
offers one that would refuse the user.

```tsx
<AgentPicker agents={agents} value={agentId} onChange={setAgentId} />
<Chat key={agentId} agentId={agentId} />   // remount per agent
```

A conversation belongs to one agent: remount the chat on a switch. The hook
keeps each agent's session under its own sessionStorage key
(`orchestrator-session-id:<agentId>`), so switching back restores it. While
`agentId` is `''` (still being looked up) the hook sends nothing and creates
no session (`agentPending`).

### 6. Session list (`useOrchestratorSessions`, package 0.4.0+)

`deleteSession(id)` resolves to `null` when the session was deleted, otherwise
to a message for the user. The orchestrator refuses while the session runs or
has a pending high-risk approval ("Withdraw the pending approval request
first."). Show that message, and clear the open chat only on success.

---

## Planned: `@bitswan/orchestrator-ui` package

The goal is to extract the above into a standalone npm package so integrations
do not need to copy code. The package should export:

```ts
// Components
export { ApprovalCard } from './ApprovalCard'
export { ToolCallBadge } from './ToolCallBadge'
export { MarkdownMessage } from './MarkdownMessage'

// Hook
export { useOrchestratorChat } from './useOrchestratorChat'

// Types
export type { ChatItem, TextMessage, ApprovalMessage, ToolCallMessage } from './types'

// Helpers
export { FIELD_LABELS, TOOL_LABELS, fieldLabel, fieldValue } from './labels'
```

The `useOrchestratorChat` hook should own all SSE streaming, session management,
approval confirmation, and cancel logic — the consuming component only handles layout.

Styling should be token-based (CSS variables) so each app can theme the components
without forking them.

**Until this package exists:** copy from the reference implementation, keep the
component structure identical to what's specified here, and add any app-specific
field/tool label mappings on top.
