"""Task store and the "Now" list.

Tasks live in tasks.json in the data folder. Plain code owns every rule here:
the LLM never decides what goes into "Now".

Status values:
    open     In the backlog. Not shown unless the brief picks it.
    now      In the "Now" list. A maximum of NOW_LIMIT tasks.
    done     Finished.
    dropped  Removed on purpose. Kept for the log.
"""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .memory import Memory

NOW_LIMIT = 3
BRIEF_SIZE = 3


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Task:
    id: int
    title: str
    first_step: str = ""
    estimate_minutes: int | None = None
    status: str = "open"
    created: str = field(default_factory=_now)
    source: str = ""


class NowListFull(Exception):
    pass


class TaskStore:
    def __init__(self, memory: Memory):
        self.memory = memory
        self.path = memory.root / "tasks.json"
        if not self.path.exists():
            self._save([])

    def _load(self) -> list[Task]:
        return [Task(**t) for t in json.loads(self.path.read_text(encoding="utf-8"))]

    def _save(self, tasks: list[Task]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(t) for t in tasks], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)  # Atomic, so a crash cannot leave half a file.

    def all(self) -> list[Task]:
        return self._load()

    def get(self, task_id: int) -> Task | None:
        return next((t for t in self._load() if t.id == task_id), None)

    def add(self, new: list[dict]) -> list[Task]:
        tasks = self._load()
        next_id = max((t.id for t in tasks), default=0) + 1
        added = []
        for item in new:
            t = Task(
                id=next_id,
                title=item["title"].strip(),
                first_step=(item.get("first_step") or "").strip(),
                estimate_minutes=item.get("estimate_minutes"),
                source=item.get("source", ""),
            )
            tasks.append(t)
            added.append(t)
            next_id += 1
        self._save(tasks)
        for t in added:
            self.memory.log("task_added", task=t.id)
        return added

    def now_list(self) -> list[Task]:
        return [t for t in self._load() if t.status == "now"]

    def brief_candidates(self) -> list[Task]:
        """Tasks for the morning brief: "Now" tasks first, then the oldest open tasks."""
        tasks = self._load()
        now = [t for t in tasks if t.status == "now"]
        open_ = [t for t in tasks if t.status == "open"]
        return (now + open_)[:BRIEF_SIZE]

    def set_status(self, task_id: int, status: str) -> Task:
        tasks = self._load()
        task = next((t for t in tasks if t.id == task_id), None)
        if task is None:
            raise KeyError(task_id)
        if status == "now" and task.status != "now":
            if sum(t.status == "now" for t in tasks) >= NOW_LIMIT:
                raise NowListFull()
        old = task.status
        task.status = status
        self._save(tasks)
        self.memory.log("task_status", task=task_id, old=old, new=status)
        return task

    def pick(self, task_id: int) -> Task:
        """You chose this task as the one to start next."""
        task = self.set_status(task_id, "now")
        state = self.memory.root / "state.json"
        state.write_text(json.dumps({"active_task": task_id, "picked_at": _now()}) + "\n", encoding="utf-8")
        self.memory.log("pick", task=task_id)
        self.memory.commit(f"Pick task {task_id}")
        return task

    def active_task(self) -> Task | None:
        state = self.memory.root / "state.json"
        if not state.exists():
            return None
        return self.get(json.loads(state.read_text(encoding="utf-8")).get("active_task"))
