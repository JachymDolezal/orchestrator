"""JSON log lines, each carrying the user and session it happened for (R10).

The user and session are bound once per request (require_auth) and per agent
turn (Engine._loop) in context variables, so every log call in between carries
them without passing them around.
"""

import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone

_user_id: ContextVar[str | None] = ContextVar("log_user_id", default=None)
_session_id: ContextVar[str | None] = ContextVar("log_session_id", default=None)

# Attributes every LogRecord has; anything else came in through `extra=`.
_STANDARD = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}


def bind(*, user_id: str | None = None, session_id: str | None = None) -> None:
    """Attach a user and/or session to every log line from here on in this task."""
    if user_id is not None:
        _user_id.set(user_id)
    if session_id is not None:
        _session_id.set(session_id)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if (user_id := _user_id.get()) is not None:
            line["user_id"] = user_id
        if (session_id := _session_id.get()) is not None:
            line["session_id"] = session_id
        line.update({k: v for k, v in vars(record).items() if k not in _STANDARD and not k.startswith("_")})
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str, ensure_ascii=False)


def configure(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    # basicConfig leaves an already configured root alone (e.g. pytest's capture).
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), handlers=[handler])
