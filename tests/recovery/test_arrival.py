"""Order and time: historical events never move the present or wake a rule."""

from __future__ import annotations

from datetime import timedelta

from tests.conftest import NotingDecider, World, hook_body, make_repo, t_prompt, write_transcript
from threadline.contracts.envelope import Arrival, Channel, Kind


def test_importing_a_past_day_wakes_nothing_and_leaves_today_alone(tmp_path):
    decider = NotingDecider(count=1)
    w = World(tmp_path, deciders=(decider,))
    today_repo, old_repo = make_repo(tmp_path, "today"), make_repo(tmp_path, "old")
    w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=today_repo, prompt_id="now"))
    calls, focus = decider.calls, w.reactor.state.focus
    decisions_before = [s for s in w.store.read() if s.event.kind is Kind.DECISION]

    monday = w.clock.at - timedelta(days=2)
    projects = tmp_path / "projects"
    write_transcript(
        projects,
        "proj",
        "old",
        [t_prompt(f"m{i}", monday + timedelta(minutes=i), old_repo, session="old") for i in range(5)],
    )
    results = list(w.service.import_claude_code(str(projects)))

    assert sum(r.new for r in results) == 5
    assert decider.calls == calls
    assert [s for s in w.store.read() if s.event.kind is Kind.DECISION] == decisions_before
    assert w.reactor.state.focus == focus
    assert all(
        s.arrival is Arrival.HISTORICAL for s in w.of_type("agent.prompt_submitted") if s.payload.prompt_id != "now"
    )
    assert w.reactor.state.sessions["old"].prompts == 5  # history still takes it


def test_a_spool_from_an_earlier_day_is_historical(world, tmp_path):
    repo = make_repo(tmp_path, "a")
    yesterday = world.clock.at - timedelta(days=1)
    [s] = world.hook(hook_body("UserPromptSubmit", at=yesterday, cwd=repo, prompt_id="y"), Channel.SPOOL)
    assert s.arrival is Arrival.HISTORICAL
    assert world.reactor.state.focus is None


def test_late_event_older_than_the_present_does_not_move_focus(world, tmp_path):
    a, b = make_repo(tmp_path, "a"), make_repo(tmp_path, "b")
    world.hook(hook_body("UserPromptSubmit", at=world.clock(), cwd=a, prompt_id="new"))
    [late] = world.hook(
        hook_body("UserPromptSubmit", at=world.clock.at - timedelta(minutes=10), cwd=b, prompt_id="old", session="s2"),
        Channel.SPOOL,
    )
    assert late.arrival is Arrival.LATE
    assert world.reactor.state.focus.prompt_id == "new"


def test_late_events_skip_deciders_that_act_in_the_moment(tmp_path):
    in_the_moment = NotingDecider(count=1, reacts_to_late=False)
    w = World(tmp_path, deciders=(in_the_moment,))
    repo = make_repo(tmp_path, "a")
    w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="spooled"), Channel.SPOOL)
    assert in_the_moment.calls == 0
    w.hook(hook_body("UserPromptSubmit", at=w.clock.advance(seconds=1), cwd=repo, prompt_id="live"))
    assert in_the_moment.calls == 1


def test_clock_never_runs_backwards(world, tmp_path):
    repo = make_repo(tmp_path, "a")
    world.hook(hook_body("UserPromptSubmit", at=world.clock(), cwd=repo, prompt_id="p1"))
    now = world.reactor.state.now
    world.clock.at = now - timedelta(minutes=5)  # the wall clock jumped back
    world.hook(hook_body("UserPromptSubmit", at=world.clock(), cwd=repo, prompt_id="p2"))
    assert world.reactor.state.now == now
