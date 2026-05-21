"""Simple in-memory background task tracking with log lines."""

import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field


@dataclass
class LogEntry:
    level: str
    message: str
    ts: str


@dataclass
class Task:
    task_id: str
    status: str = "running"  # running | done | error
    logs: list[LogEntry] = field(default_factory=list)

    def log(self, message: str, level: str = "log"):
        self.logs.append(LogEntry(level=level, message=message, ts=datetime.now(timezone.utc).isoformat()))

    def warn(self, message: str):
        self.log(message, "warn")

    def error(self, message: str):
        self.log(message, "error")

    def finish(self, status: str = "done"):
        self.status = status


# In-memory store — only keeps last 20 tasks
_tasks: dict[str, Task] = {}
_MAX_TASKS = 20


def create_task() -> Task:
    task_id = uuid.uuid4().hex[:12]
    task = Task(task_id=task_id)
    _tasks[task_id] = task
    # Evict old tasks
    if len(_tasks) > _MAX_TASKS:
        oldest = list(_tasks.keys())[: len(_tasks) - _MAX_TASKS]
        for k in oldest:
            del _tasks[k]
    return task


def get_task(task_id: str) -> Task | None:
    return _tasks.get(task_id)
