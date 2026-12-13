"""
The orchestrator's persistence (PostgreSQL), one repository per kind of record:

    store.agents         AgentRepository        core/store/agents.py
    store.sessions       SessionRepository      core/store/sessions.py (+ messages, hot cache)
    store.approvals      ApprovalRepository     core/store/approvals.py
    store.tool_policies  ToolPolicyRepository   core/store/tool_policies.py

Build one Store per process, at startup: the session repository's hot cache
holds the running sessions, and a second instance would not see them.

TODO:
    - split the stores to separate files to deslopify it
    - the postgres store should be refactored to reduce loc and also make it less clunky
"""

from __future__ import annotations

from config import Settings
from core.store.agents import AgentRepository
from core.store.approvals import ApprovalRepository
from core.store.sessions import SessionRepository, SessionSummary
from core.store.tool_policies import ToolPolicyRepository

__all__ = [
    "Store", "SessionSummary",
    "AgentRepository", "ApprovalRepository", "SessionRepository", "ToolPolicyRepository",
]


class Store:

    def __init__(self, database_url: str, settings: Settings) -> None:
        from db.database import make_engine
        self._engine = make_engine(database_url)
        self.agents = AgentRepository(self._engine)
        self.sessions = SessionRepository(self._engine)
        self.approvals = ApprovalRepository(self._engine, settings)
        self.tool_policies = ToolPolicyRepository(self._engine)

    async def init(self) -> None:
        from db.database import init_db, wait_for_db
        await wait_for_db(self._engine)
        await init_db(self._engine)

    async def close(self) -> None:
        from db.database import close_db
        await close_db(self._engine)
