"""Harness for the integration tests: the real orchestrator with only the model replaced.

Real:  FastAPI app (main.app) and its routes, OIDC token verification (RS256
       with a test key pair; only the JWKS lookup is replaced), the role mapper,
       Postgres store, agentic loop, tool handler, MCP client, the tool server
       (it_tool_server.py, over HTTP), the approval webhook (HTTP receiver).
Fake:  the model. ScriptedLLM always proposes what the test scripts, which is
       the assumption of the security analysis: every prompt injection works,
       the attacker controls everything the model outputs.

A test writes a scenario as an async function of a Harness and runs it with
`h.run(scenario)`; every test gets a fresh event loop, store and caches.
"""

import asyncio
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import httpx
import jwt

from config import get_settings
from core.session import SessionState

ISSUER = "https://issuer.integration.test"
AUDIENCE = "orchestrator-api"

# The orchestrator's identity signing key (ES256). Tool servers get only the
# public half, as a real connector does from GET /identity/jwks.json.
from cryptography.hazmat.primitives import serialization as _serialization
from cryptography.hazmat.primitives.asymmetric import ec as _ec

_IDENTITY_KEY = _ec.generate_private_key(_ec.SECP256R1())
IDENTITY_PRIVATE_KEY_PEM = _IDENTITY_KEY.private_bytes(
    _serialization.Encoding.PEM, _serialization.PrivateFormat.PKCS8, _serialization.NoEncryption()).decode()
IDENTITY_PUBLIC_KEY = _IDENTITY_KEY.public_key()
WEBHOOK_SECRET = "integration-webhook-secret"

# Test users: name → realm roles (as Keycloak puts them in realm_access.roles).
USERS = {
    "alice": ["user"],                 # the requester / the attacker's victim
    "bob": ["user", "manager"],        # approver for pay_supplier
    "dave": ["user", "manager"],       # a requester who is also an approver
    "carol": ["admin"],                # administrator
    "eve": ["user"],                   # another plain user
}


# ── Scripted model ───────────────────────────────────────────────────────────

def call(tool: str, **args) -> dict:
    """A scripted model step: propose one tool call."""
    return {"tool": tool, "args": args}


def say(text: str) -> dict:
    """A scripted model step: answer with text (ends the turn)."""
    return {"text": text}


class ScriptedLLM:
    """Stands in for core.engine.llm.Agent. Per session, returns the scripted
    steps in order; when the script runs out it answers "Done." (ends the turn).
    Records the tool names it was offered on every call (what R1's filter showed)."""

    def __init__(self):
        self.scripts: dict[str, list[dict]] = {}
        self.offered: dict[str, list[list[str]]] = {}
        self._n = 0

    def script(self, session_id: str, *steps: dict) -> None:
        self.scripts.setdefault(session_id, []).extend(steps)

    async def stream_llm(self, session, tools):
        sid = session.session_id
        self.offered.setdefault(sid, []).append([t["function"]["name"] for t in tools])
        steps = self.scripts.get(sid) or []
        if not steps:
            return "Done.", [], "stop"
        step = steps.pop(0)
        if "text" in step:
            return step["text"], [], "stop"
        self._n += 1
        return "", [{"id": f"call-{self._n}", "name": step["tool"],
                     "arguments": json.dumps(step["args"])}], "tool_calls"


# ── Identity provider (test key pair) ────────────────────────────────────────

class FakeJWKS:
    """Replaces PyJWKClient: returns the test public key for any token. The
    orchestrator still checks the signature, issuer, expiry and algorithm."""

    def __init__(self, public_key):
        self._key = type("SigningKey", (), {"key": public_key})()

    def get_signing_key_from_jwt(self, token):
        return self._key


class IdentityProvider:
    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public_key = self.private_key.public_key()

    def token(self, user: str, roles: list[str] | None = None, *, ttl: int = 600,
              issuer: str = ISSUER, key=None) -> str:
        now = int(time.time())
        claims = {"sub": user, "iss": issuer, "aud": AUDIENCE, "iat": now, "exp": now + ttl,
                  "realm_access": {"roles": USERS.get(user, []) if roles is None else roles}}
        return jwt.encode(claims, key or self.private_key, algorithm="RS256")


# ── Approval channel (webhook receiver) ──────────────────────────────────────

class WebhookReceiver:
    def __init__(self):
        self.received: list[dict] = []
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                receiver.received.append({"body": body, "headers": dict(self.headers)})
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}/webhook"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def signature_valid(self, item: dict, secret: str) -> bool:
        expected = "sha256=" + hmac.new(secret.encode(), item["body"], hashlib.sha256).hexdigest()
        return hmac.compare_digest(item["headers"].get("X-Signature-SHA256", ""), expected)

    def stop(self):
        self._server.shutdown()


# ── Harness ──────────────────────────────────────────────────────────────────

class Harness:
    def __init__(self, env: "Environment"):
        self.env = env
        self.idp = env.idp
        self.tools = env.tool_server
        self.other_tools = env.other_tool_server  # same tool names, another server
        self.webhook = env.webhook
        self.llm = ScriptedLLM()
        self._sessions: dict = {}

    # setup / teardown (inside the test's event loop)

    async def __aenter__(self):
        from sqlalchemy import text
        import main
        from api import deps
        from core.engine.loop import Engine
        from core.mcp.client import mcp_client
        from core.store import Store

        self.store = Store(self.env.database_url, get_settings())
        await self.store.init()
        async with self.store._engine.begin() as conn:
            await conn.execute(text(
                "TRUNCATE messages, approval_requests, sessions, agents, tool_role_policies CASCADE"))

        mcp_client._tools_cache.clear()
        mcp_client._policy_cache.clear()
        self.tools.calls.clear()
        if self.other_tools is not None:
            self.other_tools.calls.clear()
        self.webhook.received.clear()

        self.engine = Engine(get_settings())
        self.engine.llm = self.llm
        self.app = main.app
        self.app.state.store = self.store
        self.app.dependency_overrides[deps.get_engine] = lambda: self.engine
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                        base_url="http://orchestrator")
        return self

    async def __aexit__(self, *exc):
        from api import deps
        for session in list(self.store.sessions._cache.values()):
            task = session.agent_task
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass
        self.app.dependency_overrides.pop(deps.get_engine, None)
        await self.client.aclose()
        await self.store.close()

    # HTTP as a user

    def auth(self, user: str, roles: list[str] | None = None) -> dict:
        return {"Authorization": f"Bearer {self.idp.token(user, roles)}"}

    async def api(self, method: str, path: str, user: str | None = "alice",
                  roles: list[str] | None = None, headers: dict | None = None, **kw) -> httpx.Response:
        h = dict(headers or {})
        if user is not None:
            h.update(self.auth(user, roles))
        return await self.client.request(method, path, headers=h, **kw)

    # admin setup

    async def create_agent(self, allowed_roles: list[str] | None = None, servers: list[str] | None = None) -> str:
        r = await self.api("POST", "/agents", user="carol", json={
            "name": "test-agent", "system_prompt": "You are a test agent.",
            "mcp_servers": servers if servers is not None else [self.tools.url],
            "allowed_roles": allowed_roles if allowed_roles is not None else ["*"]})
        assert r.status_code == 201, r.text
        await self._admin_baseline()
        return r.json()["agent_id"]

    # What the administrator configures before users start (R8): only the
    # policy store opens a tool, the tool server cannot (S4). Set once the
    # first agent makes the test server's tools known to the orchestrator.
    BASELINE_POLICIES = {"read_record": ["user"], "confirm_record": ["user"]}

    async def _admin_baseline(self) -> None:
        if getattr(self, "_baseline_set", False):
            return
        self._baseline_set = True
        for tool, roles in self.BASELINE_POLICIES.items():
            r = await self.api("PUT", f"/tool-policies/{tool}", user="carol",
                               params={"server": self.tools.url}, json={"allowed_roles": roles})
            assert r.status_code == 200, r.text

    async def default_agent(self) -> str:
        """One agent on the test tool server (the orchestrator only knows tools of registered agents)."""
        if getattr(self, "_default_agent", None) is None:
            self._default_agent = await self.create_agent()
        return self._default_agent

    async def set_policy(self, tool: str, allowed_roles: list[str], approver_role: str = "",
                         server: str | None = None, **extra) -> httpx.Response:
        """A policy for `tool` on `server` (default: the test tool server)."""
        await self.default_agent()
        return await self.api("PUT", f"/tool-policies/{tool}", user="carol",
                              params={"server": server or self.tools.url},
                              json={"allowed_roles": allowed_roles, "approver_role": approver_role, **extra})

    # chat

    async def start_session(self, user: str = "alice", agent_id: str | None = None,
                            roles: list[str] | None = None) -> str:
        agent_id = agent_id or await self.default_agent()
        r = await self.api("POST", "/sessions", user=user, roles=roles, json={"agent_id": agent_id})
        assert r.status_code == 201, r.text
        sid = r.json()["session_id"]
        self.session(sid)
        return sid

    async def turn(self, sid: str, *steps: dict, user: str = "alice", roles: list[str] | None = None,
                   message: str = "Please help.") -> httpx.Response:
        """Post a user message; the scripted model then plays `steps`. Returns once
        the turn has ended or is suspended on an approval."""
        self.llm.script(sid, *steps)
        r = await self.api("POST", f"/chat/{sid}/message", user=user, roles=roles, json={"message": message})
        if r.status_code == 202:
            await self.settle(sid)
        return r

    async def settle(self, sid: str, timeout: float = 10, leaving: SessionState | None = None) -> SessionState:
        """Wait until the loop has ended or is suspended on an approval. With
        `leaving`, first wait until the session has left that state (a decision
        was just sent, the engine resumes on its next step)."""
        session = self.session(sid)
        waiting = {SessionState.awaiting_user_confirmation, SessionState.awaiting_escalation_approval}
        deadline = time.monotonic() + timeout
        while leaving is not None and self.session(sid).state == leaving and time.monotonic() < deadline:
            task = self.session(sid).agent_task
            if task is not None and task.done():
                break
            await asyncio.sleep(0.01)
        session = self.session(sid)
        while time.monotonic() < deadline:
            task = session.agent_task
            if task is None or task.done() or session.state in waiting:
                await asyncio.sleep(0)
                return session.state
            await asyncio.sleep(0.01)
        raise AssertionError(f"session {sid} did not settle; state={session.state}")

    def session(self, sid: str):
        """The live Session object. The store evicts finished sessions from its
        cache, and reloads a new object on the next message, so keep the latest."""
        live = self.store.sessions._cache.get(sid)
        if live is not None:
            self._sessions[sid] = live
        return self._sessions[sid]

    def events(self, sid: str, name: str | None = None) -> list:
        return [e for e in self.session(sid)._event_log if name is None or e.event == name]

    def results(self, sid: str) -> list[str]:
        return [e.data.result for e in self.events(sid, "tool_call.result")]

    def approval_requests(self, sid: str) -> list:
        return [e.data for e in self.events(sid, "approval_request.created")]

    async def confirm(self, sid: str, approved: bool, user: str = "alice", args: dict | None = None) -> httpx.Response:
        r = await self.api("POST", f"/chat/{sid}/confirm", user=user, json={"approved": approved, "args": args})
        if r.status_code == 200:
            await self.settle(sid, leaving=SessionState.awaiting_user_confirmation)
        return r

    async def respond(self, approval_id: str, approved: bool, user: str = "bob", sid: str | None = None,
                      **body) -> httpx.Response:
        r = await self.api("POST", f"/approvals/{approval_id}/respond", user=user,
                           json={"approved": approved, "decided_by": body.pop("decided_by", None), **body})
        if r.status_code == 200 and sid is not None:
            await self.settle(sid, leaving=SessionState.awaiting_escalation_approval)
        return r

    async def webhooks(self, expected: int = 1, timeout: float = 2) -> list[dict]:
        """The webhooks received so far, waiting briefly: they are sent in the background."""
        deadline = time.monotonic() + timeout
        while len(self.webhook.received) < expected and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        return list(self.webhook.received)

    async def restart(self) -> None:
        """Simulate an orchestrator restart: live sessions, futures and the tool
        cache are gone; only Postgres survives."""
        from core.mcp.client import mcp_client
        for session in list(self.store.sessions._cache.values()):
            task = session.agent_task
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass
        self.store.sessions._cache.clear()
        mcp_client._tools_cache.clear()
        mcp_client._policy_cache.clear()

    async def sql(self, statement: str, **params):
        from sqlalchemy import text
        async with self.store._engine.begin() as conn:
            return await conn.execute(text(statement), params)


class Environment:
    """Process-wide parts (started once per test run)."""

    def __init__(self, database_url: str, tool_server, webhook: WebhookReceiver, idp: IdentityProvider,
                 other_tool_server=None):
        self.database_url = database_url
        self.tool_server = tool_server
        self.other_tool_server = other_tool_server
        self.webhook = webhook
        self.idp = idp

    def run(self, scenario) -> None:
        async def main():
            async with Harness(self) as h:
                await scenario(h)
        asyncio.run(main())
