"""One occurrence is one event, however often it's observed."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from tests.conftest import World, hook_body, make_repo, t_prompt, t_stop, t_tool_result, write_transcript
from threadline.contracts.envelope import Channel
from threadline.metrics.switching import prompt_thread_changes


def _session(w: World, tmp_path):
    """Two prompts in thread A, one in thread B, as hooks and as a transcript."""
    a, b = make_repo(tmp_path, "a"), make_repo(tmp_path, "b")
    t = w.clock.at - timedelta(minutes=30)
    steps = [
        ("p1", "s1", a, t),
        ("p2", "s2", b, t + timedelta(minutes=5)),
        ("p3", "s1", a, t + timedelta(minutes=10)),
    ]
    hooks, entries = [], {"s1": [], "s2": []}
    for pid, sid, repo, at in steps:
        hooks.append(hook_body("UserPromptSubmit", at=at, cwd=repo, session=sid, prompt_id=pid, prompt=f"q {pid}"))
        stop_at = at + timedelta(minutes=2)
        hooks.append(hook_body("Stop", at=stop_at, cwd=repo, session=sid, prompt_id=pid, last_assistant_message="done"))
        entries[sid] += [
            t_prompt(pid, at + timedelta(milliseconds=40), repo, session=sid, text=f"q {pid}"),
            t_tool_result(pid, at + timedelta(seconds=30), repo, session=sid),
            t_stop(stop_at + timedelta(seconds=1), repo, session=sid),
        ]
    projects = tmp_path / "projects"
    for sid, es in entries.items():
        write_transcript(projects, "proj", sid, es)
    return hooks, projects


def _import(w: World, projects):
    return list(w.service.import_claude_code(str(projects)))


@pytest.mark.parametrize("order", ["live_then_import", "import_then_live"])
def test_live_hook_and_importer_record_each_prompt_once(tmp_path, order):
    w = World(tmp_path)
    hooks, projects = _session(w, tmp_path)
    if order == "live_then_import":
        for body in hooks:
            w.hook(body, Channel.SPOOL)  # same day, late; replayed from the spool
        _import(w, projects)
    else:
        _import(w, projects)
        for body in hooks:
            w.hook(body, Channel.SPOOL)

    prompts = w.of_type("agent.prompt_submitted")
    turns = w.of_type("agent.turn_ended")
    assert sorted(p.payload.prompt_id for p in prompts) == ["p1", "p2", "p3"]
    assert sorted((t.payload.prompt_id, t.payload.stop_index) for t in turns) == [("p1", 0), ("p2", 0), ("p3", 0)]

    [row] = prompt_thread_changes(w.store.read())
    assert (row.prompts, row.threads, row.changes) == (3, 2, 2)


def test_import_twice_adds_nothing(tmp_path):
    w = World(tmp_path)
    _hooks, projects = _session(w, tmp_path)
    first = _import(w, projects)
    second = _import(w, projects)
    assert sum(r.new for r in first) == 6
    assert sum(r.new for r in second) == 0


def test_retried_observation_is_recognised_by_its_id(world, tmp_path):
    repo = make_repo(tmp_path, "a")
    obs = uuid.uuid7()
    start = hook_body("SessionStart", at=world.clock(), cwd=repo, obs=obs, source="startup")
    assert len(world.hook(start)) == 1
    assert world.hook(start, Channel.SPOOL) == []  # the shim timed out, then spooled it


def test_retried_stop_does_not_become_a_second_turn(world, tmp_path):
    repo = make_repo(tmp_path, "a")
    world.hook(hook_body("UserPromptSubmit", at=world.clock(), cwd=repo, prompt_id="p1"))
    stop = hook_body("Stop", at=world.clock.advance(seconds=30), cwd=repo, prompt_id="p1")
    world.hook(stop)
    world.hook(stop, Channel.SPOOL)
    again = hook_body("Stop", at=world.clock.advance(seconds=20), cwd=repo, prompt_id="p1")  # a real second stop
    world.hook(again)
    assert [t.payload.stop_index for t in world.of_type("agent.turn_ended")] == [0, 1]


def test_importer_aligns_with_a_live_path_that_missed_a_stop(tmp_path):
    w = World(tmp_path)
    repo = make_repo(tmp_path, "a")
    t = w.clock.at - timedelta(minutes=20)
    # Three real stops; the live path saw only the second.
    w.hook(hook_body("UserPromptSubmit", at=t, cwd=repo, prompt_id="p1"), Channel.SPOOL)
    w.hook(hook_body("Stop", at=t + timedelta(minutes=2), cwd=repo, prompt_id="p1"), Channel.SPOOL)
    projects = tmp_path / "projects"
    write_transcript(
        projects,
        "proj",
        "s1",
        [
            t_prompt("p1", t, repo),
            t_stop(t + timedelta(minutes=1), repo),
            t_stop(t + timedelta(minutes=2, seconds=1), repo),
            t_stop(t + timedelta(minutes=3), repo),
        ],
    )
    _import(w, projects)
    turns = sorted(w.of_type("agent.turn_ended"), key=lambda s: s.occurred_at)
    assert len(turns) == 3
    assert turns[1].event.source.channel is Channel.SPOOL  # the live one was kept, not duplicated
