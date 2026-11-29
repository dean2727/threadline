"""Properties of fold over arbitrary sequences of agent events."""

from __future__ import annotations

from datetime import timedelta

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.conftest import World, hook_body, make_repo
from threadline.contracts.envelope import Channel
from threadline.domain.immutable import find_mutable
from threadline.projections.state import fold, fold_all

step = st.tuples(
    st.sampled_from(["UserPromptSubmit", "Stop", "SessionStart", "SessionEnd"]),
    st.integers(0, 2),  # session
    st.integers(0, 2),  # repo
    st.integers(-600, 600),  # seconds from now: past events are late
    st.integers(0, 4),  # prompt id
    st.sampled_from([Channel.LIVE, Channel.SPOOL]),
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(step, max_size=25))
def test_fold_is_pure_immutable_and_replayable(tmp_path_factory, steps):
    tmp = tmp_path_factory.mktemp("p")
    w = World(tmp)
    repos = [make_repo(tmp, f"r{i}") for i in range(3)]
    for event, s, r, offset, pid, channel in steps:
        w.clock.advance(seconds=1)
        at = w.clock.at + timedelta(seconds=min(offset, 0))
        w.hook(hook_body(event, at=at, cwd=repos[r], session=f"s{s}", prompt_id=f"p{pid}"), channel)

    events = list(w.store.read())
    assert w.reactor.state == fold_all(events)
    assert find_mutable(w.reactor.state) == []
    # Folding never changes the state it was given.
    if events:
        base = fold_all(events[:-1])
        snapshot = repr(base)
        fold(base, events[-1])
        assert repr(base) == snapshot
    # Prompts are unique by prompt ID.
    pids = [e.payload.prompt_id for e in events if e.type == "agent.prompt_submitted"]
    assert len(pids) == len(set(pids))
