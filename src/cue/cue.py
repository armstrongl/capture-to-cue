"""The cue step: one nudge to start the picked task, at the time you chose.

The cue time lives in state.json, so a restart or a sleeping Mac does not
lose it. Plain code decides everything here. The LLM is not called.
"""

import json
from datetime import datetime, timedelta, timezone

from .memory import Memory
from .tasks import Task, TaskStore

SNOOZE_MINUTES = 15
START_OPTIONS = [0, 15, 60, 120]  # Minutes from now, shown as buttons after a pick.
LATE_LIMIT = timedelta(hours=2)  # A cue later than this after a restart is logged as missed, not sent.


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Cues:
    def __init__(self, memory: Memory, store: TaskStore):
        self.memory = memory
        self.store = store
        self.path = memory.root / "state.json"

    def _state(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def _write(self, state: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def schedule(self, task_id: int, minutes: int, reason: str = "picked") -> datetime:
        at = _utcnow() + timedelta(minutes=minutes)
        state = self._state()
        state.update(active_task=task_id, cue_at=at.isoformat(timespec="seconds"), cue_sent_at=None)
        self._write(state)
        self.memory.log("cue_scheduled", task=task_id, minutes=minutes, reason=reason)
        self.memory.commit(f"Cue task {task_id} in {minutes} min")
        return at

    def pending(self) -> tuple[Task, datetime] | None:
        """The scheduled cue that is not sent yet, if any."""
        state = self._state()
        if not state.get("cue_at") or state.get("cue_sent_at"):
            return None
        task = self.store.get(state.get("active_task"))
        if task is None or task.status != "now":
            return None
        return task, datetime.fromisoformat(state["cue_at"])

    def due_action(self, now: datetime | None = None) -> tuple[str, Task | None, int]:
        """Decide what to do with the pending cue: ("send", task, late), ("missed", ...), ("paused", ...), or ("none", None, 0)."""
        pending = self.pending()
        if pending is None:
            return "none", None, 0
        task, at = pending
        late = max(int(((now or _utcnow()) - at).total_seconds() // 60), 0)
        if self.memory.paused:
            return "paused", task, late
        if late > LATE_LIMIT.total_seconds() // 60:
            return "missed", task, late
        return "send", task, late

    def mark_sent(self, task_id: int, late_minutes: int = 0) -> None:
        state = self._state()
        state["cue_sent_at"] = _utcnow().isoformat(timespec="seconds")
        self._write(state)
        self.memory.log("cue_sent", task=task_id, late_minutes=late_minutes)
        self.memory.commit(f"Cue sent for task {task_id}")

    def mark_missed(self, task_id: int, late_minutes: int) -> None:
        self.clear()
        self.memory.log("cue_missed", task=task_id, late_minutes=late_minutes)
        self.memory.commit(f"Cue missed for task {task_id}")

    def clear(self) -> None:
        state = self._state()
        state.update(cue_at=None, cue_sent_at=None)
        self._write(state)

    def reply(self, task_id: int, outcome: str) -> Task:
        """Record your answer to a cue: done, snooze, or not_today."""
        state = self._state()
        sent = state.get("cue_sent_at")
        latency = int((_utcnow() - datetime.fromisoformat(sent)).total_seconds()) if sent else None
        self.memory.log("cue_reply", task=task_id, outcome=outcome, reply_seconds=latency)
        if outcome == "done":
            task = self.store.set_status(task_id, "done")
            self.clear()
        elif outcome == "not_today":
            task = self.store.set_status(task_id, "open")
            self.clear()
        elif outcome == "snooze":
            task = self.store.get(task_id)
            self.schedule(task_id, SNOOZE_MINUTES, reason="snooze")
            return task
        else:
            raise ValueError(outcome)
        self.memory.commit(f"Cue reply for task {task_id}: {outcome}")
        return task


def cue_text(task: Task) -> str:
    step = f"\nFirst step: {task.first_step}" if task.first_step else ""
    return f"Time to start: {task.title}{step}"


def start_label(minutes: int) -> str:
    if minutes == 0:
        return "Now"
    if minutes < 60:
        return f"In {minutes} min"
    return f"In {minutes // 60} h"
