from __future__ import annotations

import uuid
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

class Status(str, Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"

@dataclass
class PlanStep:
    id: str
    description: str
    status: Status = Status.pending


@dataclass
class Plan:
    id: str
    goal: str
    steps: list[PlanStep]
    status: Status = Status.running
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def get_step(self, step_id: str) -> Optional[PlanStep]:
        return next((s for s in self.steps if s.id == step_id), None)

    def current_step(self) -> Optional[PlanStep]:
        """Return the step currently marked as running, if any."""
        return next((s for s in self.steps if s.status == "running"), None)

    def start_step(self, step_id: str) -> Optional[PlanStep]:
        """Auto-complete any running step, then mark step_id as running."""
        current = self.current_step()
        if current:
            current.status = Status.completed
        step = self.get_step(step_id)
        if step:
            step.status = Status.running
        return step

    def fail_current(self) -> Optional[PlanStep]:
        """Mark the currently running step as failed."""
        step = self.current_step()
        if step:
            step.status = Status.failed
        return step

    def complete(self) -> None:
        """Auto-complete any running step and mark the plan done."""
        current = self.current_step()
        if current:
            current.status = Status.completed
        self.status = Status.completed
