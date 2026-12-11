"""The choose step: inbox to tasks, then a brief with a maximum of 3 tasks."""

import re

from . import llm
from .memory import Memory
from .tasks import Task, TaskStore

_PREFIX = re.compile(r"^- \[[^\]]*\] ")


def _note_text(line: str) -> str:
    return _PREFIX.sub("", line, count=1).lstrip("- ")


def process_inbox(memory: Memory, store: TaskStore, client, budget: llm.TokenBudget) -> tuple[list[Task], int, str]:
    """Turn all inbox items into tasks or notes. Return (new tasks, notes kept, "llm" or "fallback")."""
    lines = memory.inbox_items()
    if not lines:
        return [], 0, "none"
    notes = [_note_text(l) for l in lines]
    items, how = llm.parse_notes(client, budget, notes)

    tasks = [
        {**i, "source": notes[i["note_index"]]} for i in items if i.get("is_task") and i.get("title", "").strip()
    ]
    used = {i["note_index"] for i in items if i.get("is_task")}
    # Notes the model skipped or marked as ideas go to notes.md, so nothing is lost.
    kept = [notes[n] for n in range(len(notes)) if n not in used]
    if kept:
        with (memory.root / "notes.md").open("a", encoding="utf-8") as f:
            f.writelines(f"- {k}\n" for k in kept)

    added = store.add(tasks)
    memory.clear_inbox_items(lines)
    memory.log("process_inbox", items=len(lines), tasks=len(added), notes=len(kept), how=how)
    memory.commit(f"Process inbox: {len(added)} tasks, {len(kept)} notes")
    return added, len(kept), how


def format_task(n: int, t: Task) -> str:
    est = f" (~{t.estimate_minutes} min)" if t.estimate_minutes else ""
    line = f"{n}. {t.title}{est}"
    if t.first_step:
        line += f"\n   First step: {t.first_step}"
    return line


def brief_text(candidates: list[Task]) -> str:
    if not candidates:
        return "Your list is empty. Send me anything that is on your mind."
    body = "\n".join(format_task(n, t) for n, t in enumerate(candidates, 1))
    return f"Good morning. Pick one to start:\n\n{body}"
