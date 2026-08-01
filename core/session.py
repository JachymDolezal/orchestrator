import asyncio
from typing import Optional

from config import Settings
from models.events import EventData
from models.messages import ModelMessage, ToolCallInfo, UIMessage
from models.plan import Plan

_settings = Settings()


class Session:

    def __init__(self, session_id: str):
        self.session_id = session_id

        # Ownership — who created this session, and their roles at that time.
        # None only for sessions created before auth existed; never treated
        # as "owned by everyone."
        self.user_id: str | None = None
        self.roles: list[str] = []

        # Agent configuration (snapshotted at session creation)
        self.system_prompt: str = ""
        self.mcp_servers: list[str] = []
        self.model: str | None = None
        self.metadata: dict = {}

        # Message history
        self.messages: list[ModelMessage] = []
        self.ui_messages: list[UIMessage] = []

        # State machine:
        #   active | awaiting_user_confirmation | awaiting_escalation_approval
        #   awaiting_input | completed | failed | cancelled | error
        self.state: str = "active"

        # Set while the engine is paused waiting for user confirmation
        self.pending_tool_call: Optional[ToolCallInfo] = None
        self.approval_future: Optional[asyncio.Future] = None
        # Set for high-risk escalations so the /approvals route can resolve the future
        self.pending_approval_id: Optional[str] = None

        # Background task reference
        self.agent_task: Optional[asyncio.Task] = None

        # Plan tracking
        self.plan: Optional[Plan] = None
        self.cancel_requested: bool = False
        self.failure_budget: int = _settings.FAILURE_BUDGET

        # SSE pub/sub — each connected client gets its own queue
        self._client_queues: list[asyncio.Queue] = []

        # Event log for Last-Event-ID replay on reconnect
        self._event_log: list[EventData] = []
        self._event_counter: int = 0

    # ── SSE pub/sub ───────────────────────────────────────────────────────────

    def subscribe(self) -> asyncio.Queue:
        """Register a new SSE client. Returns its dedicated queue."""
        q: asyncio.Queue = asyncio.Queue()
        self._client_queues.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._client_queues.remove(q)

    async def emit(self, event: EventData) -> None:
        """Assign an id, persist to log, and fan out to all connected clients."""
        self._event_counter += 1
        event.id = str(self._event_counter)
        self._event_log.append(event)
        for q in self._client_queues:
            await q.put(event)

    def events_since(self, last_event_id: str) -> list[EventData]:
        """Return all events after last_event_id for reconnect replay."""
        try:
            after = int(last_event_id)
        except (ValueError, TypeError):
            return []
        return [e for e in self._event_log if int(e.id) > after]

    # ── State helpers ─────────────────────────────────────────────────────────

    def set_state(self, state: str) -> None:
        self.state = state

    def is_busy(self) -> bool:
        return self.agent_task is not None and not self.agent_task.done()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        """Clear conversation state without dropping connected SSE clients."""
        if self.agent_task and not self.agent_task.done():
            self.agent_task.cancel()
        if self.approval_future and not self.approval_future.done():
            self.approval_future.cancel()

        self.messages = []
        self.ui_messages = []
        self.state = "active"
        self.pending_tool_call = None
        self.approval_future = None
        self.agent_task = None
        self.plan = None
        self.cancel_requested = False
        self.failure_budget = _settings.FAILURE_BUDGET
        self._event_log = []
        self._event_counter = 0
