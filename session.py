import asyncio
from typing import Optional
from models import ModelMessage, UIMessage, ToolCallInfo, EventData


class Session:

    def __init__(self, session_id: str):
        self.session_id = session_id

        # Message history
        self.messages: list[ModelMessage] = []
        self.ui_messages: list[UIMessage] = []

        # State machine: active | awaiting_user_confirmation | completed | error
        self.state: str = "active"

        # Set when engine pauses for user confirmation
        self.pending_tool_call: Optional[ToolCallInfo] = None
        self.approval_future: Optional[asyncio.Future] = None

        # Background task reference (Option B)
        self.agent_task: Optional[asyncio.Task] = None

        # SSE pub/sub — each connected client gets its own queue
        self._client_queues: list[asyncio.Queue] = []

        # Event log for Last-Event-ID replay
        self._event_log: list[EventData] = []
        self._event_counter: int = 0

    # --- SSE pub/sub ---

    def subscribe(self) -> asyncio.Queue:
        """Register a new SSE client. Returns its dedicated queue."""
        q: asyncio.Queue = asyncio.Queue()
        self._client_queues.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        """Remove a client queue on disconnect."""
        self._client_queues.remove(q)

    async def emit(self, event: EventData) -> None:
        """Assign an id, log the event, and fan out to all connected clients."""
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

    # --- State helpers ---

    def set_state(self, state: str) -> None:
        self.state = state

    def is_busy(self) -> bool:
        """True if the agent loop is currently running."""
        return self.agent_task is not None and not self.agent_task.done()

    # --- Lifecycle ---

    def reset(self) -> None:
        """Clear conversation state for a new session without restarting the server."""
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
        self._event_log = []
        self._event_counter = 0
        # keep existing client queues connected — they'll just get new events
