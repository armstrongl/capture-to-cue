"""Memory files: the only state the system has.

All files live in one data folder that is its own git repo. Each write is
followed by a commit, so a bad write or a lapse loses nothing.

Files:
    inbox.md      Raw captures, one bullet per item, newest last.
    events.jsonl  One JSON object per event, for the learner.
    PAUSED        Present when the system is paused. No cues go out.
"""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

INBOX_HEADER = "# Inbox\n\nRaw captures. The choose step reads these and turns them into tasks.\n\n"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Memory:
    def __init__(self, root: Path, commit: bool = True):
        self.root = root
        self.commit_enabled = commit
        self.inbox = root / "inbox.md"
        self.events = root / "events.jsonl"
        self.pause_flag = root / "PAUSED"
        self._init()

    def _init(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.inbox.exists():
            self.inbox.write_text(INBOX_HEADER, encoding="utf-8")
        self.events.touch(exist_ok=True)
        if self.commit_enabled and not (self.root / ".git").exists():
            self._git("init", "-q")
            self.commit("Initialize memory files")

    # Capture

    def capture(self, text: str, source: str = "telegram") -> str:
        """Add one item to the inbox. Return the line that was written."""
        clean = " ".join(text.split())
        if not clean:
            raise ValueError("Empty capture")
        line = f"- [{_now()}] {clean}\n"
        with self.inbox.open("a", encoding="utf-8") as f:
            f.write(line)
        self.log("capture", source=source, chars=len(clean))
        self.commit("Capture to inbox")
        return line

    def inbox_items(self) -> list[str]:
        return [l for l in self.inbox.read_text(encoding="utf-8").splitlines() if l.startswith("- ")]

    def clear_inbox_items(self, items: list[str]) -> None:
        """Remove processed items from the inbox. Git history keeps the old text."""
        done = set(items)
        lines = self.inbox.read_text(encoding="utf-8").splitlines(keepends=True)
        self.inbox.write_text("".join(l for l in lines if l.rstrip("\n") not in done), encoding="utf-8")

    # Pause

    @property
    def paused(self) -> bool:
        return self.pause_flag.exists()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self.pause_flag.write_text(_now() + "\n", encoding="utf-8")
        else:
            self.pause_flag.unlink(missing_ok=True)
        self.log("pause" if paused else "resume")
        self.commit("Pause" if paused else "Resume")

    # Event log

    def log(self, kind: str, **fields) -> None:
        record = {"ts": _now(), "kind": kind, **fields}
        with self.events.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # Git

    def _git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def commit(self, message: str) -> None:
        if not self.commit_enabled:
            return
        self._git("add", "-A")
        # Commit only when something changed. Use a fixed identity so it works on a bare server.
        status = subprocess.run(
            ["git", "-C", str(self.root), "status", "--porcelain"], capture_output=True, text=True, check=True
        )
        if status.stdout.strip():
            self._git("-c", "user.name=cue-bot", "-c", "user.email=cue-bot@localhost", "commit", "-q", "-m", message)
