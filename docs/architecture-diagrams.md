# Architecture Diagrams

Reflects **what the code does today**. Pieces from `docs/security-requirements.md`
that aren't built yet (escalation service, approver SSO, role check on
`/approvals/{id}/respond`) are drawn dashed or marked **PLANNED** / **GAP**,
never implied as working.

Roles used throughout: **Basic User** (baseline authenticated caller),
**Manager** (elevated business role — can use restricted tools per policy,
often the configured `approver_role`), **Finance Manager** (`approver_role`
for `process_payment`; deliberately not a `manager`), **Admin** (bypasses all tool
restrictions, owns tool role policy and agent config), **External Approver**
(planned: resolves high-risk escalations via the escalation service — today
escalations are resolved via `scripts/webhook_approver.py` or the dashboard's
admin panel).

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
    actor_finance(("Finance Manager"))
    actor_admin(("Admin"))
    actor_approver(("External Approver"))

    subgraph sys["AI Orchestrator Platform"]
        uc_login(["Log in via OIDC (Keycloak)"])
        uc_session(["Start / manage own chat sessions"])
        uc_chat(["Chat with an agent"])
        uc_lowrisk(["Use an unrestricted (low-risk) tool"])
        uc_restricted(["Use a role-restricted tool<br/>(per tool_role_policies)"])
        uc_medium(["Confirm a medium-risk action"])
        uc_trigger_high(["Trigger a high-risk action"])
        uc_view_own(["View / delete own sessions"])
        uc_manage_agents(["Register / configure agents"])
        uc_manage_policy(["Assign tool role policy"])
        uc_view_all(["View / manage all sessions"])
        uc_resolve_escalation(["Review & resolve escalation"])
    end

    %% Basic User
    actor_user --> uc_login
    actor_user --> uc_session
    actor_user --> uc_chat
    actor_user --> uc_lowrisk
    actor_user --> uc_view_own
    actor_user -.->|"GAP: not role-gated yet"| uc_manage_agents
    actor_user -.->|"GAP: /respond has no role check"| uc_resolve_escalation

    %% Manager
    actor_manager --> uc_login
    actor_manager --> uc_session
    actor_manager --> uc_chat
    actor_manager --> uc_lowrisk
    actor_manager --> uc_restricted
    actor_manager --> uc_medium
    actor_manager --> uc_trigger_high
    actor_manager --> uc_view_own

    %% Finance Manager
    actor_finance --> uc_login
    actor_finance --> uc_session
    actor_finance --> uc_chat
    actor_finance --> uc_lowrisk
    actor_finance --> uc_view_own
    actor_finance -.->|"approver_role of process_payment"| uc_resolve_escalation

    %% Admin
    actor_admin --> uc_login
    actor_admin --> uc_session
    actor_admin --> uc_chat
    actor_admin --> uc_lowrisk
    actor_admin --> uc_medium
    actor_admin --> uc_trigger_high
    actor_admin --> uc_view_all
    actor_admin --> uc_manage_agents
    actor_admin --> uc_manage_policy
    actor_admin --> uc_resolve_escalation
    actor_admin -.->|"admin bypasses all tool restrictions"| uc_restricted

    %% External Approver
    actor_approver -.->|"planned: escalation service"| uc_resolve_escalation

    %% Persona colours (nodes + their arrows)
    classDef user fill:#2563eb,stroke:#2563eb,color:#fff,font-weight:bold
    class actor_user user
    classDef manager fill:#16a34a,stroke:#16a34a,color:#fff,font-weight:bold
    class actor_manager manager
    classDef finance fill:#ea580c,stroke:#ea580c,color:#fff,font-weight:bold
    class actor_finance finance
    classDef admin fill:#7c3aed,stroke:#7c3aed,color:#fff,font-weight:bold
    class actor_admin admin
    classDef approver fill:#6b7280,stroke:#6b7280,color:#fff,font-weight:bold
    class actor_approver approver
    linkStyle 0,1,2,3,4,5,6 stroke:#2563eb,stroke-width:2px,color:#2563eb
    linkStyle 7,8,9,10,11,12,13,14 stroke:#16a34a,stroke-width:2px,color:#16a34a
    linkStyle 15,16,17,18,19,20 stroke:#ea580c,stroke-width:2px,color:#ea580c
    linkStyle 21,22,23,24,25,26,27,28,29,30,31 stroke:#7c3aed,stroke-width:2px,color:#7c3aed
    linkStyle 32 stroke:#6b7280,stroke-width:2px,color:#6b7280
```

Note: agent CRUD (and `/agents/tools/reload`) is meant to be admin-only, but
isn't role-gated in code yet — any authenticated user can call it (dashed GAP
edge). Same for `/approvals/{id}/respond`: no `approver_role` check yet.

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
    KC-->>FE: access_token (aud=orchestrator-api, realm_access.roles)

    User->>FE: Type first message
    FE->>ORCH: POST /sessions {agent_id}<br/>Authorization: Bearer access_token
    ORCH->>ORCH: require_auth() -> AuthContext{user_id, roles}
    ORCH->>DB: get_agent(agent_id)
    ORCH->>ORCH: agent.allowed_roles empty, admin, or ∩ roles — else 403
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
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: handle_tool(): is_tool_allowed(tool, roles, store) -> true
    ORCH->>ORCH: mint_identity_assertion(user_id, roles, server) — ES256, aud = server, MCP_IDENTITY_TTL_SECONDS
    ORCH->>MCP: call_tool via streamable-http<br/>header X-Orchestrator-Identity: jwt
    MCP->>MCP: verify identity (public key from /identity/jwks.json, aud = itself)
    MCP->>MCP: apply object-level scoping (§3.8)<br/>non-manager: submitted_by == sub
    Note right of MCP: Known gap: sub is a Keycloak UUID,<br/>mock submitted_by is an email — never matches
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
    participant FE as Dashboard<br/>(useOrchestratorChat + ApprovalCard)
    participant ORCH as Orchestrator
    participant MCP as MCP Server
    participant LLM as LLM Provider

    LLM-->>ORCH: tool_call(approve_invoice) — risk=medium
    ORCH-->>FE: SSE tool_call.started
    FE-->>User: ToolCallBadge (running)
    ORCH->>ORCH: is_tool_allowed() -> true
    ORCH->>ORCH: _confirm_with_user(): create approval_future<br/>state = awaiting_user_confirmation (in-memory only, no DB record)
    ORCH-->>FE: SSE approval_request.created<br/>{request_id, risk: medium, approver_role: "user"}
    FE-->>User: Inline ApprovalCard (state: pending)<br/>Approve / Reject / Edit args

    alt Approve (optionally with edited args)
        User->>FE: Click Approve
        FE->>FE: optimistic update → approved
        FE->>ORCH: POST /chat/{session_id}/confirm {approved: true, args: edited | null}
        ORCH->>ORCH: get_session() — owner or admin, else 404
        ORCH->>ORCH: resolve approval_future
        ORCH-->>FE: SSE approval_request.resolved {decision: approved, decided_by: "user"}
        ORCH->>MCP: call_tool(edited args or original) with identity assertion
        MCP-->>ORCH: result
        ORCH->>ORCH: if args edited: prefix result with<br/>"[User edited args before approving. Original… Used…]"
    else Reject
        User->>FE: Click Reject
        FE->>ORCH: POST /chat/{session_id}/confirm {approved: false}
        ORCH-->>FE: SSE approval_request.resolved {decision: rejected}
        ORCH->>ORCH: result = "Tool '…' was rejected by the user." (not a failure)
    end

    Note over FE,ORCH: On non-2xx: FE reverts card to pending + shows error.<br/>If the SSE closed meanwhile, FE reconnects with Last-Event-ID.
    ORCH-->>FE: SSE tool_call.result
    ORCH->>LLM: continue
    LLM-->>ORCH: final answer
    ORCH-->>FE: SSE text_delta, session.completed
```

### 2e. High-risk escalation

Two distinct identities are in play: the **original user** (whose action is
pending) and the **approver**. The executed tool call carries the original
user's identity forward, never the approver's. Today the approver is *not*
separately verified: `/respond` accepts any authenticated caller and takes
`decided_by` from the request body (GAP).

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard (chat)
    participant ORCH as Orchestrator
    participant DB as Database
    participant WH as Webhook receiver<br/>(scripts/webhook_approver.py)
    participant ADM as Dashboard<br/>Admin → Pending approvals
    actor Approver
    participant MCP as MCP Server
    participant LLM as LLM Provider

    LLM-->>ORCH: tool_call(process_payment) — risk=high
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: is_tool_allowed() -> true
    ORCH->>ORCH: _escalate(): approver_role from MCP ::policy:: docstring
    Note right of ORCH: tool_role_policies.approver_role<br/>is stored but NOT read here
    ORCH->>DB: create_approval(..., user_id, roles) — status pending
    ORCH-->>FE: SSE approval_request.created<br/>{risk: high, approver_role}
    FE-->>User: ApprovalCard state waiting_external — no buttons

    opt WEBHOOK_URL set (fire-and-forget, errors swallowed)
        ORCH->>WH: POST {approval_id, session_id, tool, args,<br/>risk, approver_role, policy, created_at}<br/>X-Signature-SHA256 if WEBHOOK_SECRET set
    end

    alt via webhook receiver
        Approver->>WH: y / n in terminal
        WH->>ORCH: POST /approvals/{id}/respond
    else via dashboard (admin role only — tab hidden otherwise)
        Approver->>ADM: type approver role filter (default "admin")
        ADM->>ORCH: GET /approvals/pending?role=…
        Note right of ADM: process_payment has approver_role finance-manager —<br/>invisible until the filter is changed.<br/>test-finance can't open this tab at all
        Approver->>ADM: Approve / Reject
        ADM->>ORCH: POST /approvals/{id}/respond<br/>{approved, decided_by: own username} — no patched_args
    end

    ORCH->>ORCH: require_auth() only — any authenticated user
    Note right of ORCH: GAP: no check of caller role vs approver_role,<br/>decided_by taken from request body,<br/>API accepts patched_args (UI never sends it)
    ORCH->>DB: resolve_approval(decided_by, patched_args)

    alt session future still live
        ORCH->>ORCH: resolve approval_future
        ORCH-->>FE: SSE approval_request.resolved {decided_by}
        ORCH->>MCP: call_tool(patched_args or args)<br/>with ORIGINAL user's identity assertion
        MCP-->>ORCH: result
        ORCH-->>FE: SSE tool_call.result
    else server restarted (no live future)
        ORCH->>MCP: call_tool with identity from persisted approval record
        MCP-->>ORCH: result
        ORCH->>DB: append tool result message
        ORCH->>ORCH: engine.resume(session)
    end

    ORCH->>LLM: continue
    LLM-->>ORCH: final answer
    ORCH-->>FE: SSE text_delta, session.completed

    Note over User,ORCH: BUG: POST /chat/{id}/confirm is not checked against session state —<br/>during an escalation it resolves the same future with {approved, args},<br/>_escalate then reads outcome["decision"] → KeyError, loop crashes, DB approval stays pending
    Note over WH,Approver: Planned: separate escalation service, approver SSO login,<br/>service credential + forwarded approver token, role check on /respond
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
    ORCH-->>FE: SSE tool_call.started
    ORCH->>ORCH: handle_tool(): is_tool_allowed(tool, roles, store) -> false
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
        KC[("Keycloak<br/>realm, composite roles,<br/>client 'dashboard' + aud mapper 'orchestrator-api'")]
    end

    subgraph core["Orchestrator — trusted core"]
        AUTH["TokenVerifier + RoleMapper<br/>(core/auth/)"]
        API["FastAPI routes<br/>(api/routes/)"]
        PKG["/packages — public, no auth"]
        ENGINE["Engine loop<br/>(core/engine/)"]
        PROV["LLM provider client<br/>(core/providers/requesty.py — OpenAI SDK)"]
        MCPC["MCP client<br/>(core/mcp/) — tool policy<br/>enforcement, identity minting"]
        DB[("Postgres<br/>sessions - agents - approvals -<br/>tool_role_policies")]
    end

    subgraph mcplayer["MCP layer — should be network-isolated (example binds 0.0.0.0)"]
        MCP1["MCP server<br/>(e.g. invoice-processor)"]
        BIZDB[("Backing app DB /<br/>business service")]
    end

    subgraph escsvc["Escalation — current: webhook stub / admin panel"]
        WH["Webhook receiver<br/>(scripts/webhook_approver.py)"]
        ESC["PLANNED: escalation service<br/>own service credential"]
        NOTIFY["PLANNED: Slack / email / ticketing"]
    end

    LLM[("LLM provider<br/>Requesty router")]
    Approver(("Approver"))

    FE -->|"HTTPS + Bearer access_token"| API
    FE -->|"Auth Code + PKCE / OIDC"| KC
    FE -->|"Admin → Pending approvals<br/>POST /approvals/id/respond"| API
    API --> AUTH
    AUTH -->|"discovery + JWKS (public keys)"| KC
    API --> ENGINE
    ENGINE --> MCPC
    ENGINE --> PROV
    PROV -->|"prompt / tool schema"| LLM
    API --> DB
    ENGINE --> DB
    MCPC -->|"streamable-http +<br/>signed X-Orchestrator-Identity header"| MCP1
    MCP1 --> BIZDB
    ENGINE -->|"webhook, HMAC if WEBHOOK_SECRET set<br/>(fire-and-forget)"| WH
    WH -->|"POST /approvals/id/respond<br/>(user Bearer only — no role check yet)"| API
    Approver --> WH
    Approver --> FE
    ESC -.->|"planned: service credential + approver token"| API
    ESC -.-> NOTIFY
    ESC -.->|"planned: SSO login"| KC
    NOTIFY -.-> Approver
```

**Trust boundary notes:**
- `browser -> core`: the only internet-facing hop; gets full OIDC/JWT verification on every request.
- `core -> mcplayer`: network-restricted (only the orchestrator can reach MCP ports) *and* carries a signed identity assertion — isolation alone is a mitigation, not a substitute for verification (§3.9).
- `escsvc` (**planned**): a genuinely separate, swappable deployable per customer — trusted via its own service credential, not the network path it arrived on. Today: a best-effort webhook to `scripts/webhook_approver.py`, which calls `/respond` like any user.
