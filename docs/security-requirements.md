# Security Requirements — OAuth2/OIDC + RBAC for Orchestrator Core

Status: **in progress** — the §3 checkboxes track what's done. This document is a self-contained reference
for implementing real authentication and role-based access control in the orchestrator
and its MCP servers. It came out of a codebase audit + design discussion; read this doc
top to bottom if you're picking the work back up cold.

**Scope:** orchestrator core (`api/`, `core/`, `models/`, `db/`) and the MCP server
contract (`core/mcp/client.py` and any MCP server implementation).

---

## 1. Current state (why this is needed)

Snapshot from the initial audit, kept for context. Resolved items are marked inline.
For current progress, see the §3 checkboxes.

An audit of the codebase found:

- **No user identity anywhere.** `api/deps.py::require_auth` checks a single static
  `API_KEY` shared bearer token for the entire app. There's no concept of "who is
  calling" at any layer. **Resolved:** OIDC token verification replaced the static
  key (§3.1).
- **No data isolation.** `api/routes/sessions.py::list_sessions` returns every session
  for every caller — no ownership field exists on `Session` or `AgentRecord` to scope by.
- **No authorization, only approval.** The risk-tiered approval flow in
  `core/engine/tools.py` (low/medium/high risk → auto-run / confirm / escalate) answers
  "does a human need to bless this call," not "is this identity allowed to call this
  tool at all." That second question isn't asked anywhere today.
- **No trust boundary between orchestrator and MCP servers.** `core/mcp/client.py`
  calls MCP server URLs with no auth headers — anything that can reach the port can
  execute any tool.
- **Approver role is unverified.** `approver_role` in tool policy metadata and
  `decided_by` in `models/approvals.py` are trusted as free text, never checked against
  the actual resolving user's real roles.
- **Frontend ships a static secret.** `VITE_ORCHESTRATOR_API_KEY` is baked into the
  browser bundle — visible to any client, and fundamentally can't be per-user.
  **Resolved:** browsers log in with Auth Code + PKCE, and scripts use client
  credentials (§3.13).

---

## 2. Target architecture (agreed direction)

- **Identity provider:** Keycloak first (self-hosted, free, fully OIDC-compliant, good
  for local dev via Docker), but built generically against the OIDC protocol so other
  providers (Azure AD/Entra ID, Okta, etc.) can be added later without touching the
  core verification code.
- **Split verification from role-mapping.** One shared, provider-agnostic
  `TokenVerifier` (OIDC discovery → JWKS → signature/`iss`/`aud`/`exp` validation) that
  never changes per provider, plus a thin, swappable `RoleMapper` per provider that only
  extracts/normalizes roles from already-verified claims. See §4 for why mixing these
  is a security risk, not just a design nicety.
- **Dashboard = OAuth client; orchestrator = OAuth resource server.** The dashboard
  performs the actual login (Authorization Code + PKCE against Keycloak, no client
  secret — it's a public/browser client). The orchestrator never does a login flow and
  never sees a password — it only validates bearer tokens it receives, against
  Keycloak's public JWKS. Register **two Keycloak clients**: a public client for the
  dashboard, and the orchestrator as its own audience (bearer-only/confidential client,
  or a resource + audience mapper on the dashboard's client scope) so the orchestrator's
  `aud` check confirms a token was actually meant for it.
- **Machine callers (scripts, CI) use client credentials, never a static key or a
  user's password.** A separate confidential client (`orchestrator-automation` in the
  dev realm) has a service account holding the roles it needs, and the same audience
  mapper. The password grant is disabled on the public dashboard client. Rule: browser =
  PKCE, server/script = client credentials, static keys nowhere.
- **Authorization model: RBAC + inline attribute checks — not a policy engine, not
  ReBAC.** Function-level ("can this role call this tool") is plain RBAC, enforced in
  the orchestrator, mapped onto Keycloak roles/composite roles. Object-level ("can this
  role touch this specific record") is a lightweight attribute comparison baked into
  each MCP tool's query (`WHERE owner_id = :caller_id`, etc.) using the identity the
  orchestrator forwards — this is "ABAC" in the loose sense, not a dedicated policy
  engine. A full ReBAC/relationship-graph system is deliberately out of scope unless a
  backing app's ownership model turns out to be genuinely multi-hop/graph-shaped — don't
  build it speculatively.
- **Tool role policy is owned by the orchestrator, not declared by the MCP server.**
  MCP servers only declare a tool's `risk` (approval-workflow tier) and `restricted`
  (whether it needs role assignment at all — see §3.5). The actual `allowed_roles`
  mapping is orchestrator-side config, editable without redeploying an MCP server. See
  §3.6 for why: policy changes faster than code, is often owned by a different
  team/person than the tool author, and centralizing it means one place to audit "what
  can role X do" instead of reading N MCP server codebases.
- **Trust boundary priority:** React app → Orchestrator is the internet-facing boundary
  and gets the full OIDC/JWT treatment. Orchestrator → MCP servers can assume more
  network isolation, but still needs (a) network-level restriction so only the
  orchestrator can reach MCP ports, and (b) a *verifiable* forwarded identity assertion
  — not a trusted-blindly plain field — because network isolation is a mitigation, not
  a substitute for authorization.
- **Escalation (high-risk approval) is a separate, swappable microservice — but it's a
  privileged component, not a dumb notifier.** Customers have different requirements
  for how approval requests get routed (Slack, email, ServiceNow, etc.), so that logic
  shouldn't be built into the orchestrator. But the service handles sensitive context
  (chat history) and asserts binding approve/decline decisions back to the orchestrator,
  so it needs its own registered service credential and its decisions need to be
  auditable. See §3.10.

---

## 3. Requirements checklist

### 3.1 Token verification (`TokenVerifier`)
- [x] Replace the static-key check in `api/deps.py::require_auth` with real OIDC
      validation.
- [x] OIDC discovery (`{issuer}/.well-known/openid-configuration`) → fetch/cache JWKS
      per issuer.
- [x] Validate signature, `exp`, `nbf`, and an explicit `iss`/`aud` allowlist. Never
      disable audience validation for convenience (a past integration in this repo did
      this — don't repeat it).
- [x] New config in `config.py::Settings`: `OIDC_ISSUER_URL`, `OIDC_AUDIENCE`,
      `OIDC_CLIENT_ID`, `AUTH_PROVIDER`.
- [ ] Apply the auth dependency globally (router/app level), not opt-in per route —
      a forgotten per-route dependency silently means "unauthenticated," which is the
      wrong default. Any endpoint that must stay public needs an explicit, deliberate
      opt-out.
- [ ] Local-dev auth bypass: a single `AUTH_DISABLED` setting, read once from env at
      startup — never derived from a header, query param, or anything else in the
      request. Default `False` (fail closed if unset). When enabled, inject a fixed
      dev identity (e.g. `user_id="local-dev"` + a chosen role) rather than skipping
      the dependency outright, so authorization logic still runs in dev. Add a startup
      guardrail so it can't accidentally end up live — e.g. refuse to start unless
      paired with `ENV=local`, or refuse to bind to anything but `127.0.0.1` while
      active.

### 3.2 Role mapping (`RoleMapper`)
- [ ] Define a `RoleMapper` interface: `get_roles(claims: dict, access_token: str) -> list[str]`.
- [ ] Implement `KeycloakRoleMapper` (reads `realm_access.roles`).
- [ ] Select the mapper via static deployment config (`AUTH_PROVIDER=keycloak`) — never
      derive it from the incoming request or token. Provider selection driven by
      request data is an issuer-confusion vulnerability.
- [ ] Fail closed: missing/malformed roles claim → `[]` (no permissions), never a
      default/fallback role.
- [ ] Leave the interface open for `AzureRoleMapper`, `OktaRoleMapper` later — no
      changes to `TokenVerifier` should be needed to add one.

### 3.3 Internal role model / hierarchy
- [ ] Decide: consume Keycloak's flattened composite-role list directly, or maintain an
      internal role→permission table that maps IdP role names to internal roles (needed
      regardless of Keycloak, for portability, and to keep tool policies decoupled from
      raw IdP role strings like `"HR-Managers-EMEA"`).
- [ ] Note: Keycloak composite roles already provide hierarchy natively (a role can
      include other roles, recursively, flattened before you see the token) — you likely
      don't need to build your own hierarchy engine unless supporting an IdP that lacks
      this.

### 3.4 Session & Agent ownership (currently missing entirely)
- [ ] `core/session.py::Session` — add `user_id` + a snapshot of roles at session
      creation.
- [ ] `models/agents.py::AgentRecord` — add `allowed_roles` (which roles may start a
      session with this agent).
- [ ] `api/routes/sessions.py` — scope `list_sessions` / `get_session` /
      `delete_session` to the caller's `user_id`, unless they hold an admin-tier role.
      This closes an active cross-user data leak, not just a hardening item.
- [x] Non-owner access to a resource ID returns **404, not 403** — 403 confirms the
      resource exists, which is itself information leakage (ID enumeration). Applies to
      sessions, agents, and any other resource-by-ID route. Done
- [ ] `db/database.py` — schema migration for the above.

### 3.5 Tool metadata declared by the MCP server (small surface, code-owned)
- [ ] Tool policy annotation keeps `risk` (`low`/`medium`/`high` — approval-workflow
      tier, unchanged meaning) and gains one new field: `restricted` (bool).
      `restricted: false` = usable by any authenticated caller, no policy entry needed.
      `restricted: true` = needs an `allowed_roles` entry configured in the
      orchestrator (§3.6) before anyone can see or call it.
- [ ] **Default when `restricted` is not declared at all: `true`.** A tool author
      forgetting to set it must fail closed, not default to open — "low risk" alone is
      not sufficient justification for open-by-default, since `risk` describes
      execution safety, not data sensitivity. Only an explicit
      `risk: low, restricted: false` gets the "open to all" treatment.
- [ ] This is the only piece of role-related config that lives in MCP server code —
      everything about *which* roles are allowed lives in the orchestrator (§3.6).

### 3.6 Tool role policy — owned and enforced by the orchestrator
- [ ] New policy table: `(mcp_server or agent_id, tool_name) → allowed_roles[]`
      (+ `approver_role` for high-risk tools), managed via an admin API/UI in the
      orchestrator — not parsed from MCP tool docstrings.
- [ ] **Default-deny on registration:** when a new MCP server is registered or
      `tools/reload` discovers new tools, any `restricted: true` tool with no policy
      entry yet is uncallable and invisible to the LLM — full stop — until an admin
      explicitly assigns roles. No entry ≠ open; it means nobody.
- [ ] Same fail-closed rule applies to the high-risk approver role specifically: a
      high-risk tool with `allowed_roles` set but no `approver_role` configured must
      still be uncallable, not escalate to an undefined approver.
- [ ] Admin endpoints for managing this policy need their own elevated role tier (e.g.
      `platform-admin`, distinct from business-domain roles like `hr-manager`) so
      compromising a domain role never grants policy-write access. Every write should
      be captured in the audit trail (§3.11) — old value, new value, who, when. (A
      maker-checker/two-admin-approval step for policy writes is a reasonable future
      hardening pass, not required for the initial build.)

### 3.7 Function-level enforcement (defense in depth, two places)
- [ ] `core/mcp/client.py::list_tools` — filter the tool list per session's role
      *before* it's sent to the LLM, using the orchestrator's policy table + each
      tool's `restricted` flag.
- [ ] `core/engine/tools.py::handle_tool` — re-check role at execution time. Don't
      trust that the model only calls tools it was shown.

### 3.8 Object-level authorization (attribute checks, in the MCP/backing service)
- [ ] Ensure forwarded identity (§3.9) reaches MCP tool implementations so they can
      apply their own row/record-level scoping (`WHERE owner_id = :caller_id`, etc.).
      This can't be done centrally in the orchestrator — it doesn't have the ownership
      graph. This is genuine per-tool application code, not a config change.

### 3.9 Orchestrator ↔ MCP trust boundary
- [ ] Network: restrict MCP server ports so only the orchestrator can reach them
      (firewall / security group), not just "not publicly exposed."
- [ ] Identity forwarding: pass a signed, short-lived assertion of `user_id` + roles
      into every tool call — a self-issued JWT, or pass-through of the original OIDC
      token if the MCP server can validate against the same IdP. Never a bare unsigned
      field the MCP server trusts blindly. MCP server verifies the signature before
      trusting it for object-level scoping.
- [ ] Identity must travel out-of-band from tool arguments (e.g. a transport header set
      by the orchestrator), never as a regular tool parameter — tool arguments are
      LLM-controlled and could be spoofed (e.g. a prompt injection passing a different
      `user_id`).
- [ ] Extend `core/mcp/client.py::call_tool`'s signature to carry this identity
      assertion through to the MCP server call.

### 3.10 Escalation / approval — orchestrator policy + a privileged escalation service
- [ ] `core/engine/tools.py::_escalate` and `models/approvals.py` — verify the
      responder's actual roles (from their own verified token at
      `POST /approvals/{id}/respond`) against the tool's required `approver_role`
      (respecting hierarchy), instead of trusting `decided_by` as free text.
- [ ] Escalation delivery/routing (Slack, email, ServiceNow, etc.) lives in a separate,
      per-customer-swappable microservice, built against the existing webhook contract
      (`WEBHOOK_URL`/`WEBHOOK_SECRET` in `core/engine/tools.py::_fire_webhook`) — the
      orchestrator doesn't need to know how notification happens.
- [ ] The escalation service needs its **own registered service credential** (separate
      from the outbound webhook HMAC secret) to call `POST /approvals/{id}/respond` —
      the orchestrator needs to know *which* escalation service instance asserted a
      decision, scoped and revocable per deployment.
- [ ] Prefer routing the approving human through the same Keycloak SSO so a real,
      directly-verifiable token reaches `/respond`. If a customer's escalation service
      uses its own identity mechanism instead (Slack identity, email link), that's an
      acceptable but deliberately weaker link — document it as such, don't let it be
      accidental.
- [ ] If the escalation service can auto-approve/decline via its own rules (no human in
      the loop), that's a real authorization decision happening outside the
      orchestrator's policy system — treat the service's own access controls and audit
      trail as equally load-bearing as the orchestrator's for that path.
- [ ] Audit trail must distinguish decision source: human via Keycloak SSO, human via
      the escalation service's own auth, or the service auto-deciding. Don't collapse
      these into one `decided_by` string.
- [ ] Chat history/context sent to the escalation service should be scoped (e.g. last N
      relevant turns), not the full raw history by default — treat "how much context
      crosses this boundary" as its own config, sent over the same signed channel as
      the rest of the webhook payload.

### 3.11 Audit trail
- [ ] Tie every approval and tool-call record to a verified `user_id` + roles at time
      of action, not free-text names, so the audit trail is forensically trustworthy.
- [ ] Include decision source for approvals (see §3.10) and old/new values for policy
      writes (see §3.6).

### 3.12 Token lifetime & revocation
- [ ] Short access-token lifetime (minutes, not hours) — primary lever for limiting the
      blast radius of a stolen token, since a bare JWT is a bearer credential valid
      until `exp` with no server-side revocation by default.
- [ ] Pair with a revocable refresh token (Keycloak's default session model) so a
      detected compromise can be killed without waiting out the access token's TTL.
- [ ] Know Keycloak's emergency levers: per-user "logout all sessions," and the
      realm-wide "not-before" policy (reject all tokens issued before timestamp T) for
      incident response.
- [ ] Frontend token storage: avoid `localStorage` (readable by any injected script —
      XSS turns into full token theft). Prefer an httpOnly `Secure` `SameSite` cookie,
      or in-memory storage with silent refresh via an httpOnly refresh-token cookie.

### 3.13 Frontend
- [x] Replace the static `VITE_ORCHESTRATOR_API_KEY` baked into the JS bundle with a
      real login flow (Keycloak Authorization Code + PKCE), so each browser client gets
      its own token.
- [x] `POST /sessions` and all subsequent calls send the user's own token; orchestrator
      validates per request.
- [x] Disable the password grant (`directAccessGrantsEnabled`) on the public dashboard
      client — PKCE is the only way a browser gets a token.
- [x] Non-browser callers (seed scripts, CI) authenticate with client credentials
      against a confidential client (`orchestrator-automation`) whose service account
      holds `admin` — see `scripts/seed_test_frontend.sh`.
- [x] Integration guide (`CLAUDE.md`) documents PKCE + client credentials instead of the
      static key.
- [ ] Every existing host-app frontend (e.g. HR module) migrated off the static key.

### 3.14 Tool policy cache — unknown tool means deny
The declared policy (`risk`, `restricted`, `approver_role`) only exists in the
in-memory cache in `core/mcp/client.py`, filled by `list_tools`. It is empty after a
restart or `POST /agents/tools/reload`. The old fallback treated a miss as
`risk: "medium"`, so `PUT /tool-policies` could save a high-risk tool without an
`approver_role` (§3.6). Rule: a tool we can't resolve is denied, never defaulted.

- [x] `get_tool_policy` returns `None` for an unknown tool or cold cache instead of a
      medium-risk default.
- [x] `resolve_tool_policy` refreshes on a miss (`refresh_known_servers` warms every
      agent's MCP servers) and looks again. `set_tool_policy` returns 404 if the tool
      is still unknown.
- [x] `is_tool_allowed` denies an unknown tool.
- [x] `_escalate` returns an error result (no approval row, no webhook) if the policy
      disappeared mid-turn.
- [ ] Test: with an empty cache, `PUT` a high-risk tool with no approver must get 400,
      not 200.
- [ ] `is_tool_allowed` checks the admin role before the unknown-tool check, so an
      admin session can still call an unknown tool. Admin should bypass role checks,
      not existence checks.
- [ ] `call_tool` routes an unknown tool to `urls[0]` (the existing TODO). Together
      with the `medium` default in `handle_tool`'s `risk_map.get`, an unknown name still
      runs behind only the user's own confirm. Deny instead.
- [ ] Unknown and forbidden tools should return the same result to the LLM, so the
      difference can't be used to discover hidden tool names. The reason goes only to
      the log.
- [ ] Drift: the check runs only at write time. If an MCP server later changes a tool
      to `"risk": "high"`, an existing row with no `approver_role` stays. Decide whether
      reload should flag these rows or escalation should deny them.
- [ ] Refresh failure: one unreachable MCP server makes `refresh_known_servers` raise
      and the write returns 500. Fails closed, but blocks policy writes for tools on
      healthy servers.
- [ ] Known gap, accepted: with zero agents, `refresh_known_servers` skips
      `settings.MCP_SERVER_URL`, so tools on the default server (used by agent-less
      sessions) can't get a policy until an agent exists. Fails closed (404).

---

## 4. Security rules to hold the line on

These came up repeatedly during design discussion — worth keeping visible since they're
the easiest things to accidentally erode under implementation pressure:

1. **Provider selection is static deployment config, never request-derived.** Same rule
   applies identically to `AUTH_PROVIDER`, `AUTH_DISABLED`, and JWKS issuer resolution —
   letting any of them be influenced by request data is the same class of bug
   (issuer confusion / auth bypass) each time.
2. **Never relax `iss`/`aud` validation "to make it easier."**
3. **Role mappers fail closed.** A mapper bug should mean "user can do nothing," never
   "user is accidentally admin." Same principle for tool policy: an undeclared
   `restricted` value or a missing policy-table entry means nobody can call the tool.
4. **Don't build JWKS URLs from request-controlled data** (SSRF risk) — issuer is fixed
   config.
5. **Function-level checks (which tools) and object-level checks (which records) are
   different concerns enforced in different layers** — don't assume one covers the
   other.
6. **Network isolation between orchestrator and MCP is a mitigation, not a
   substitute for verifying forwarded identity.** If any other internal service can
   reach an MCP port, an unverified identity field becomes a full bypass.
7. **Tool role policy lives in the orchestrator, not in MCP server code.** MCP servers
   declare facts about a tool (`risk`, `restricted`); only the orchestrator decides
   which roles are actually allowed — keeps policy changeable without a code deploy and
   auditable in one place across every MCP server.
8. **The escalation service is a privileged participant, not a dumb notifier.** It
   handles sensitive context and asserts binding decisions — it needs its own
   credential and its decisions need to be distinguishable in the audit trail from a
   directly-verified human approval.

---

## 5. Testing plan

- Local Keycloak (Docker) as the dev IdP: create a realm, test users, and composite
  roles that mirror the target production hierarchy (e.g. `admin` ⊇ `manager` ⊇
  `employee`).
- Build and validate the `TokenVerifier` + role-filtering logic entirely against this
  local Keycloak instance — sufficient for verifying protocol-level correctness.
- Before considering the OAuth work "done" for a real deployment: smoke-test against
  one external free-tier IdP (Okta or Azure AD both offer free developer tenants)
  specifically to catch claim-shape differences (e.g. Azure AD's group-overage
  behavior, where group membership is omitted from the token above ~150–200 groups and
  requires a Microsoft Graph API call to resolve). Keycloak's defaults are permissive
  enough that they won't surface these issues on their own.

---

## 6. Background reading

Recommended order (see conversation history for full annotations, if available):

1. [FastAPI: OAuth2 with JWT Bearer tokens](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)
2. [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
3. [OWASP API1:2023 — Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/)
4. [OWASP API5:2023 — Broken Function Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa5-broken-function-level-authorization/)
5. [Keycloak Realm Roles guide](https://www.devsecopsnow.com/keycloak-realm-roles-a-comprehensive-guide-for-developers/)
6. [Red Hat: Assigning permissions using roles and groups](https://docs.redhat.com/en/documentation/red_hat_build_of_keycloak/26.2/html/server_administration_guide/assigning_permissions_using_roles_and_groups)
7. [Stack Overflow: Authentication and authorization in MCP](https://stackoverflow.blog/2026/01/21/is-that-allowed-authentication-and-authorization-in-model-context-protocol/)
8. [MCP Authorization specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)

---

## 7. End-to-end sequence (reference)

Sketched during design discussion — covers login, message send, a high-risk tool
triggering escalation, approval, and resumed execution, with the auth check at each
step. Full diagrams (happy path + rejection + timeout + revoked-token-mid-session +
dev-bypass variants) to be generated once the flows are actually implemented, so they
document real behavior rather than the plan.

```
1.  User → Dashboard: logs in
    Dashboard → Keycloak: Auth Code + PKCE redirect
    Keycloak → Dashboard: access_token (aud=orchestrator, roles claim) + refresh_token
    (refresh_token never leaves the dashboard)

2.  Dashboard → Orchestrator: POST /sessions  [Bearer access_token]
    Orchestrator: TokenVerifier validates sig/iss/aud/exp via Keycloak JWKS
                  RoleMapper extracts roles → Session{user_id, roles} created
    ← session_id

3.  Dashboard → Orchestrator: POST /chat/{session_id}/message  [Bearer access_token]
    Orchestrator: re-verify token + session.user_id == token.sub → 202, engine starts

4.  Dashboard → Orchestrator: GET /chat/{session_id}/stream  [Bearer access_token]
    (same auth + ownership check) → SSE opens

5.  Orchestrator → LLM: message + tool list
    tool list pre-filtered: tool visible only if restricted=false,
    or restricted=true AND caller.role ∈ allowed_roles (policy table)

6.  LLM → Orchestrator: calls high-risk tool (e.g. delete_contract)

7.  Orchestrator (handle_tool): re-checks caller.role ∈ allowed_roles
    (execution-time check, not just trusting the filtered list)
    risk=high → escalate

8.  Orchestrator: creates ApprovalRecord (approver_role from policy table, not MCP-declared)
    → emits approval_request.created SSE → Dashboard shows inline "waiting" card

9.  Orchestrator → Escalation Service: signed webhook (HMAC)
    payload: approval_id, tool, args, approver_role, risk, scoped chat context (not full history)

10. Escalation Service: verifies HMAC → routes notification to someone with approver_role
    (Slack/email/ServiceNow — customer-specific, its own config)

11. Approver → Keycloak: SSO login inside Escalation Service's UI
    → Escalation Service now holds the approver's own verified Keycloak token

12. Approver: reviews args + context → clicks Approve

13. Escalation Service → Orchestrator: POST /approvals/{id}/respond
    auth = (a) escalation service's own service credential (proves which service this is)
         + (b) forwarded approver's Keycloak token (proves who actually approved)

14. Orchestrator: validates service credential
                  independently verifies approver token (TokenVerifier + RoleMapper)
                  checks approver.role matches required approver_role (with hierarchy)
    → resolves pending approval

15. Orchestrator: audit record — decided_by=verified user_id, source=human-via-SSO
    → emits approval_request.resolved SSE → Dashboard updates card

16. Orchestrator → MCP server: call_tool(...)
    + signed short-lived identity assertion for the ORIGINAL requesting user
    (network: MCP port reachable only from orchestrator)

17. MCP server: verifies signature on forwarded identity
    applies object-level scoping (WHERE owner/department = caller's attribute)
    executes → returns result

18. Orchestrator → LLM: tool result → LLM produces final reply
    → text_delta events stream to Dashboard → session.completed
```

Note: two identities are in play at the approval step — the **original user** (whose
action is pending) and the **approver** (a separately-verified identity). The executed
tool call still carries the original user's identity forward, not the approver's.

---

## 8. Next step when resuming

Prototype the identity layer first, in isolation: replace `api/deps.py::require_auth`
with real OIDC token validation against local Keycloak. That's the smallest piece that
exercises the whole mechanism end-to-end (discovery, JWKS, signature validation) before
tackling role filtering, session ownership, tool policy, or MCP-side identity
forwarding.
