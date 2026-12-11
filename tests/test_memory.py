import json

import pytest

from cue.memory import Memory


@pytest.fixture
def mem(tmp_path):
    return Memory(tmp_path / "data")


def test_capture_appends_one_line(mem):
    mem.capture("  call the   dentist \n")
    items = mem.inbox_items()
    assert len(items) == 1
    assert items[0].endswith("call the dentist")


def test_capture_rejects_empty(mem):
    with pytest.raises(ValueError):
        mem.capture("   ")


def test_capture_logs_event_and_commits(mem):
    mem.capture("buy stamps")
    events = [json.loads(l) for l in mem.events.read_text().splitlines()]
    assert events[-1]["kind"] == "capture"
    import subprocess
    log = subprocess.run(["git", "-C", str(mem.root), "log", "--oneline"], capture_output=True, text=True).stdout
    assert "Capture to inbox" in log


def test_pause_and_resume(mem):
    assert not mem.paused
    mem.set_paused(True)
    assert mem.paused
    mem.set_paused(False)
    assert not mem.paused


def test_reopen_keeps_inbox(tmp_path):
    Memory(tmp_path / "d").capture("first")
    assert len(Memory(tmp_path / "d").inbox_items()) == 1
