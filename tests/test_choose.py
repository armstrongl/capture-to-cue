from types import SimpleNamespace

import pytest

from cue import choose, llm
from cue.memory import Memory
from cue.tasks import NOW_LIMIT, NowListFull, TaskStore


class FakeClient:
    """Stands in for anthropic.Anthropic. Returns a fixed tool call."""

    def __init__(self, items=None, fail=False):
        self.items = items or []
        self.fail = fail
        self.calls = 0
        self.messages = self

    def create(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("API down")
        assert kwargs["tool_choice"] == {"type": "tool", "name": "save_tasks"}
        block = SimpleNamespace(type="tool_use", input={"items": self.items})
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=100, output_tokens=50))


@pytest.fixture
def env(tmp_path):
    mem = Memory(tmp_path / "data")
    store = TaskStore(mem)
    budget = llm.TokenBudget(mem.root / "usage.json", daily_cap=10_000)
    return mem, store, budget


def test_llm_turns_notes_into_tasks_and_keeps_ideas(env):
    mem, store, budget = env
    mem.capture("call dentist about the crown")
    mem.capture("idea: a podcast about maps")
    client = FakeClient(
        [
            {"note_index": 0, "is_task": True, "title": "Call the dentist", "first_step": "Open Contacts", "estimate_minutes": 10},
            {"note_index": 1, "is_task": False, "title": "Podcast idea"},
        ]
    )
    added, kept, how = choose.process_inbox(mem, store, client, budget)
    assert how == "llm"
    assert [t.title for t in added] == ["Call the dentist"]
    assert added[0].first_step == "Open Contacts"
    assert kept == 1
    assert "podcast" in (mem.root / "notes.md").read_text()
    assert mem.inbox_items() == []
    assert budget.used_today() == 150


def test_fallback_without_client(env):
    mem, store, budget = env
    mem.capture("pay the water bill")
    added, kept, how = choose.process_inbox(mem, store, None, budget)
    assert how == "fallback"
    assert added[0].title == "pay the water bill"
    assert added[0].first_step == ""


def test_fallback_when_api_fails_keeps_nothing_lost(env):
    mem, store, budget = env
    mem.capture("renew passport")
    added, _, how = choose.process_inbox(mem, store, FakeClient(fail=True), budget)
    assert how == "fallback"
    assert added[0].title == "renew passport"


def test_token_cap_stops_calls(tmp_path):
    mem = Memory(tmp_path / "d")
    store = TaskStore(mem)
    budget = llm.TokenBudget(mem.root / "usage.json", daily_cap=100)
    budget.add(100)
    client = FakeClient([])
    mem.capture("x")
    _, _, how = choose.process_inbox(mem, store, client, budget)
    assert how == "fallback"
    assert client.calls == 0


def test_out_of_range_note_index_is_ignored(env):
    mem, store, budget = env
    mem.capture("one")
    client = FakeClient([{"note_index": 5, "is_task": True, "title": "Ghost"}])
    added, kept, _ = choose.process_inbox(mem, store, client, budget)
    assert added == []
    assert kept == 1


def test_brief_shows_now_first_then_oldest_max_three(env):
    mem, store, _ = env
    store.add([{"title": f"T{i}"} for i in range(1, 6)])
    store.pick(4)
    assert [t.title for t in store.brief_candidates()] == ["T4", "T1", "T2"]


def test_now_limit(env):
    mem, store, _ = env
    store.add([{"title": f"T{i}"} for i in range(1, NOW_LIMIT + 2)])
    for i in range(1, NOW_LIMIT + 1):
        store.pick(i)
    with pytest.raises(NowListFull):
        store.pick(NOW_LIMIT + 1)


def test_pick_sets_active_task(env):
    mem, store, _ = env
    store.add([{"title": "Write report", "first_step": "Open the doc"}])
    store.pick(1)
    assert store.active_task().title == "Write report"


def test_brief_text_empty_and_full(env):
    mem, store, _ = env
    assert "empty" in choose.brief_text([])
    store.add([{"title": "Call mom", "first_step": "Pick up the phone", "estimate_minutes": 15}])
    text = choose.brief_text(store.brief_candidates())
    assert "1. Call mom (~15 min)" in text
    assert "First step: Pick up the phone" in text
