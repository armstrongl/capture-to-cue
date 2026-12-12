from datetime import datetime, timedelta, timezone

import pytest

from cue.cue import Cues, cue_text, start_label
from cue.memory import Memory
from cue.tasks import TaskStore


@pytest.fixture
def env(tmp_path):
    mem = Memory(tmp_path / "data")
    store = TaskStore(mem)
    store.add([{"title": "Write report", "first_step": "Open the doc"}, {"title": "Call bank"}])
    store.pick(1)
    return mem, store, Cues(mem, store)


def now():
    return datetime.now(timezone.utc)


def test_schedule_then_due(env):
    _, _, cues = env
    at = cues.schedule(1, 15)
    assert cues.due_action(now())[0] == "send"  # Not late, so it sends when the job fires.
    task, pending_at = cues.pending()
    assert task.id == 1 and pending_at == at.replace(microsecond=0)


def test_sent_cue_is_not_pending(env):
    _, _, cues = env
    cues.schedule(1, 0)
    cues.mark_sent(1)
    assert cues.pending() is None
    assert cues.due_action()[0] == "none"


def test_late_cue_is_missed(env):
    _, _, cues = env
    cues.schedule(1, 0)
    action, task, late = cues.due_action(now() + timedelta(hours=3))
    assert action == "missed" and late >= 180


def test_paused_cue_is_not_sent(env):
    mem, _, cues = env
    cues.schedule(1, 0)
    mem.set_paused(True)
    assert cues.due_action()[0] == "paused"


def test_done(env):
    _, store, cues = env
    cues.schedule(1, 0)
    cues.mark_sent(1)
    cues.reply(1, "done")
    assert store.get(1).status == "done"
    assert cues.pending() is None


def test_not_today_returns_task_to_list(env):
    _, store, cues = env
    cues.schedule(1, 0)
    cues.reply(1, "not_today")
    assert store.get(1).status == "open"
    assert cues.pending() is None


def test_snooze_reschedules_15_min(env):
    _, _, cues = env
    cues.schedule(1, 0)
    cues.mark_sent(1)
    cues.reply(1, "snooze")
    task, at = cues.pending()
    assert task.id == 1
    assert timedelta(minutes=14) < at - now() <= timedelta(minutes=15)


def test_cue_reply_is_logged_with_latency(env):
    mem, _, cues = env
    cues.schedule(1, 0)
    cues.mark_sent(1)
    cues.reply(1, "done")
    assert '"outcome": "done"' in mem.events.read_text()
    assert '"reply_seconds": 0' in mem.events.read_text()


def test_cue_for_task_no_longer_now_is_dropped(env):
    _, store, cues = env
    cues.schedule(1, 0)
    store.set_status(1, "dropped")
    assert cues.pending() is None


def test_state_survives_restart(env, tmp_path):
    mem, _, cues = env
    cues.schedule(1, 30)
    again = Cues(Memory(mem.root), TaskStore(Memory(mem.root)))
    assert again.pending()[0].id == 1


def test_text_and_labels():
    from cue.tasks import Task

    assert cue_text(Task(id=1, title="Call bank", first_step="Open the app")) == "Time to start: Call bank\nFirst step: Open the app"
    assert [start_label(m) for m in (0, 15, 60, 120)] == ["Now", "In 15 min", "In 1 h", "In 2 h"]
