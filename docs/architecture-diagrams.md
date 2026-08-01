# Architecture Diagrams

Reflects the **full target architecture** from `docs/security-requirements.md`,
including pieces not built yet (escalation service, dashboard OAuth login) —
not just what's implemented in code today. Where a diagram depicts something
not yet enforced in code, it's called out explicitly rather than implied.

Roles used throughout: **Basic User** (baseline authenticated caller),
**Manager** (elevated business role — can use restricted tools per policy,
often the configured `approver_role`), **Admin** (bypasses all tool
restrictions, owns tool role policy and agent config), **External Approver**
(resolves high-risk escalations via the escalation service — may never log
into the dashboard at all).

1. [Use case diagram](#1-use-case-diagram)
2. Sequence diagrams
   - [Admin creates a new agent](#2a-admin-creates-a-new-agent)
   - [User chats in a new session](#2b-user-chats-in-a-new-session)
   - [User uses a low-risk tool](#2c-user-uses-a-low-risk-tool)
   - [User uses a medium-risk tool](#2d-user-uses-a-medium-risk-tool)
   - [High-risk escalation](#2e-high-risk-escalation)
   - [Blocked / unauthorized tool call](#2f-blocked--unauthorized-tool-call)
3. [System component diagram](#3-system-component-diagram)

---

## 1. Use case diagram

Mermaid has no native UML use-case shape, so this is a flowchart approximation:
actors on the left, use cases as pill-shaped nodes inside the system boundary.

```mermaid
flowchart LR
    actor_user(("Basic User"))
    actor_manager(("Manager"))
    actor_admin(("Admin"))
    actor_approver(("External Approver"))

    subgraph sys["AI Orchestrator Platform"]
        uc_login(["Log in via OIDC (Keycloak)"])
        uc_session(["Start / manage own chat sessions"])
        uc_chat(["Chat with an agent"])
        uc_lowrisk(["Use an unrestricted (low-risk) tool"])
        uc_restricted(["Use a role-restricted tool"])
        uc_medium(["Confirm a medium-risk action"])
        uc_trigger_high(["Trigger a high-risk action"])
        uc_view_own(["View / delete own sessions"])
        uc_manage_agents(["Register / configure agents"])
        uc_manage_policy(["Assign tool role policy"])
        uc_view_all(["View / manage all sessions"])
        uc_resolve_escalation(["Review & resolve escalation"])
    end

    actor_user --> uc_login
    actor_user --> uc_session
    actor_user --> uc_chat
    actor_user --> uc_lowrisk
    actor_user --> uc_medium
    actor_user --> uc_trigger_high
    actor_user --> uc_view_own

    actor_manager --> uc_login
    actor_manager --> uc_session
    actor_manager --> uc_chat
    actor_manager --> uc_lowrisk
    actor_manager --> uc_restricted
    actor_manager --> uc_medium
    actor_manager --> uc_trigger_high
    actor_manager --> uc_view_own
    actor_manager -.->|"if configured as approver_role"| uc_resolve_escalation

    actor_admin --> uc_login
    actor_admin --> uc_session
    actor_admin --> uc_chat
    actor_admin --> uc_restricted
    actor_admin --> uc_medium
    actor_admin --> uc_trigger_high
    actor_admin --> uc_view_all
    actor_admin --> uc_manage_agents
    actor_admin --> uc_manage_policy
    actor_admin -.->|"admin bypasses all tool restrictions"| uc_restricted

    actor_approver --> uc_resolve_escalation
```

Note: `uc_manage_agents` is drawn as admin-only by design intent (same
governance model as tool role policy), but agent CRUD isn't actually
role-gated in code yet — see the note on the first sequence diagram.

---

## 2. Sequence diagrams

### 2a. Admin creates a new agent

```mermaid
sequenceDiagram
    actor Admin
    participant FE as Dashboard
    participant ORCH as Orchestrator
    participant DB as Database

    Admin->>FE: Fill in agent form (name, system_prompt, mcp_servers, allowed_roles)
    FE->>ORCH: POST /agents {name, system_prompt, mcp_servers, allowed_roles}<br/>Authorization: Bearer access_token
    ORCH->>ORCH: require_auth() -> TokenVerifier + RoleMapper -> AuthContext
    Note right of ORCH: Not yet role-gated in code —<br/>agent CRUD should be admin-only<br/>by design, same as tool policy (§3.6)
    ORCH->>DB: INSERT INTO agents (...)
    DB-->>ORCH: agent row
    ORCH-->>FE: 201 {agent_id, name, allowed_roles, ...}
    FE-->>Admin: Agent created
```

### 2b. User chats in a new session

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant KC as Keycloak
    participant ORCH as Orchestrator
    participant DB as Database
    participant LLM as LLM Provider

    User->>FE: Open app
    FE->>KC: Authorization Code + PKCE redirect
    User->>KC: Log in
    KC-->>FE: access_token (aud=orchestrator, roles claim)

    User->>FE: Type first message
    FE->>ORCH: POST /sessions {agent_id}<br/>Authorization: Bearer access_token
    ORCH->>ORCH: require_auth() -> AuthContext{user_id, roles}
    ORCH->>DB: get_agent(agent_id)
    ORCH->>ORCH: check agent.allowed_roles ∩ AuthContext.roles
    ORCH->>DB: create_session(user_id, roles, agent config)
    ORCH-->>FE: 201 {session_id}

    FE->>ORCH: POST /chat/{session_id}/message {message}
    ORCH-->>FE: 202 accepted
    FE->>ORCH: GET /chat/{session_id}/stream (SSE)

    ORCH->>ORCH: list_tools(mcp_servers, roles, store) — role-filtered manifest
    ORCH->>LLM: stream_llm(messages, tools)
    LLM-->>ORCH: text chunks
    ORCH-->>FE: SSE text_delta (x N)
    ORCH-->>FE: SSE session.completed
```

### 2c. User uses a low-risk tool

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant ORCH as Orchestrator
    participant MCP as MCP Server
    participant LLM as LLM Provider

    Note over ORCH,LLM: Continuing an active session — tool list already role-filtered
    LLM-->>ORCH: tool_call(list_pending_invoices)
    ORCH->>ORCH: handle_tool(): is_tool_allowed(tool, roles, store) -> true
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: mint_identity_assertion(user_id, roles) — signed, 60s TTL
    ORCH->>MCP: call_tool via streamable-http<br/>header X-Orchestrator-Identity: jwt
    MCP->>MCP: verify identity signature
    MCP->>MCP: apply object-level scoping (§3.8)<br/>e.g. WHERE submitted_by = caller
    MCP-->>ORCH: result
    ORCH-->>FE: SSE tool_call.result
    ORCH->>LLM: continue with tool result
    LLM-->>ORCH: final answer
    ORCH-->>FE: SSE text_delta, session.completed
```

### 2d. User uses a medium-risk tool

Self-confirmation — the same user who triggered the call approves it.

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant ORCH as Orchestrator
    participant MCP as MCP Server
    participant LLM as LLM Provider

    LLM-->>ORCH: tool_call(approve_invoice) — risk=medium
    ORCH->>ORCH: is_tool_allowed() -> true
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: _confirm_with_user(): create approval_future
    ORCH-->>FE: SSE approval_request.created<br/>{risk: medium, approver_role: "user"}
    FE-->>User: Inline approval card, input disabled

    User->>FE: Click Approve
    FE->>ORCH: POST /chat/{session_id}/confirm {approved: true}
    ORCH->>ORCH: resolve approval_future
    ORCH-->>FE: SSE approval_request.resolved {decision: approved}

    ORCH->>MCP: call_tool with identity assertion
    MCP-->>ORCH: result
    ORCH-->>FE: SSE tool_call.result
    ORCH->>LLM: continue
    LLM-->>ORCH: final answer
    ORCH-->>FE: SSE text_delta, session.completed
```

### 2e. High-risk escalation

Two distinct identities are in play: the **original user** (whose action is
pending) and the **approver** (a separately-verified identity). The executed
tool call carries the original user's identity forward, never the approver's.

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant ORCH as Orchestrator
    participant ESC as Escalation Service
    participant KC as Keycloak
    actor Approver as External Approver
    participant MCP as MCP Server
    participant LLM as LLM Provider

    LLM-->>ORCH: tool_call(process_payment) — risk=high
    ORCH->>ORCH: is_tool_allowed() -> true
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: _escalate(): create ApprovalRecord<br/>(approver_role from orchestrator policy, §3.6)
    ORCH-->>FE: SSE approval_request.created<br/>{risk: high} — "waiting for external approval", no buttons

    ORCH->>ESC: Signed webhook (HMAC)<br/>{approval_id, tool, args, approver_role, scoped chat context}
    ESC->>ESC: verify HMAC signature
    ESC->>Approver: Notify (Slack / email / ticket) per deployment config

    Approver->>ESC: Open approval link
    ESC->>KC: Redirect to SSO login
    Approver->>KC: Log in
    KC-->>ESC: Approver's own verified access_token

    Approver->>ESC: Review args + context, click Approve
    ESC->>ORCH: POST /approvals/{id}/respond<br/>service credential + forwarded approver token

    ORCH->>ORCH: verify service credential
    ORCH->>ORCH: verify approver token — role vs required approver_role
    ORCH->>ORCH: resolve approval_future
    ORCH-->>FE: SSE approval_request.resolved {decided_by: approver}

    ORCH->>MCP: call_tool with ORIGINAL user's identity assertion<br/>(not the approver's)
    MCP-->>ORCH: result
    ORCH-->>FE: SSE tool_call.result
    ORCH->>LLM: continue
    LLM-->>ORCH: final answer
    ORCH-->>FE: SSE text_delta, session.completed
```

### 2f. Blocked / unauthorized tool call

Defense in depth: `handle_tool` re-checks the role even though the tool list
sent to the LLM was already filtered — this path only fires if the model
calls something outside that list (e.g. hallucination, prompt injection) or
an admin changed the tool's policy mid-session.

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant ORCH as Orchestrator
    participant LLM as LLM Provider

    LLM-->>ORCH: tool_call(delete_everything)
    ORCH->>ORCH: handle_tool(): is_tool_allowed(tool, roles, store) -> false
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: log warning — BLOCKED, roles not permitted
    ORCH->>ORCH: record tool result:<br/>"Tool 'delete_everything' is not permitted for your role."
    ORCH-->>FE: SSE tool_call.result (denial)
    ORCH->>ORCH: failure_budget -= 1
    ORCH->>LLM: continue with denial as tool result
    LLM-->>ORCH: Apologizes / suggests alternative
    ORCH-->>FE: SSE text_delta, session.completed
```

---

## 3. System component diagram

Not UML — just every component and how they actually talk to each other,
grouped by trust boundary.

```mermaid
flowchart TB
    subgraph browser["Untrusted — internet-facing"]
        FE["Dashboard (React SPA)<br/>OAuth client: Auth Code + PKCE"]
    end

    subgraph idp["Identity provider"]
        KC[("Keycloak<br/>realm, composite roles,<br/>2 registered clients")]
    end

    subgraph core["Orchestrator — trusted core"]
        AUTH["TokenVerifier + RoleMapper<br/>(core/auth/)"]
        API["FastAPI routes<br/>(api/routes/)"]
        ENGINE["Engine loop<br/>(core/engine/)"]
        MCPC["MCP client<br/>(core/mcp/) — tool policy<br/>enforcement, identity minting"]
        DB[("Postgres<br/>sessions - agents - approvals -<br/>tool_role_policies")]
    end

    subgraph mcplayer["MCP layer — network-isolated"]
        MCP1["MCP server<br/>(e.g. invoice-processor)"]
        BIZDB[("Backing app DB /<br/>business service")]
    end

    subgraph escsvc["Escalation service — separate, per-customer"]
        ESC["Escalation service<br/>own service credential"]
        NOTIFY["Slack / email / ticketing"]
    end

    LLM[("LLM provider<br/>via litellm")]
    Approver(("External Approver"))

    FE -->|"HTTPS + Bearer access_token"| API
    FE -->|"Auth Code + PKCE / OIDC"| KC
    API --> AUTH
    AUTH -->|"JWKS (public keys)"| KC
    API --> ENGINE
    ENGINE --> MCPC
    API --> DB
    ENGINE --> DB
    ENGINE -->|"prompt / tool schema"| LLM
    MCPC -->|"streamable-http +<br/>signed X-Orchestrator-Identity header"| MCP1
    MCP1 --> BIZDB
    ENGINE -->|"signed HMAC webhook"| ESC
    ESC -->|"POST /approvals/id/respond<br/>service credential + approver token"| API
    ESC --> NOTIFY
    ESC -->|"SSO login"| KC
    NOTIFY --> Approver
    Approver -->|"reviews & decides"| ESC
```

**Trust boundary notes:**
- `browser -> core`: the only internet-facing hop; gets full OIDC/JWT verification on every request.
- `core -> mcplayer`: network-restricted (only the orchestrator can reach MCP ports) *and* carries a signed identity assertion — isolation alone is a mitigation, not a substitute for verification (§3.9).
- `escsvc`: a genuinely separate, swappable deployable per customer — trusted via its own service credential, not the network path it arrived on.
