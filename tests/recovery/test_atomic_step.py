"""A step lands whole or not at all, in the log and in memory."""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from tests.conftest import SETTINGS, Clock, NotingDecider, hook_body, make_repo
from threadline.domain.immutable import find_mutable
from threadline.log.memory import MemoryEventStore
from threadline.log.sqlite import SqliteEventStore
from threadline.projections.state import fold_all
from threadline.runtime.reactor import Reactor
from threadline.runtime.registry import Registry


class Boom(Exception):
    pass


class FailingStore:
    """Wraps a store; the Nth append inside the next transaction raises."""

    def __init__(self, inner, fail_on: int | None = None) -> None:
        self.inner = inner
        self.fail_on = fail_on

    @contextmanager
    def transaction(self):
        with self.inner.transaction() as tx:
            yield _FailingTx(tx, self)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class _FailingTx:
    def __init__(self, tx, owner: FailingStore) -> None:
        self.tx, self.owner, self.n = tx, owner, 0

    def append(self, ev, recorded_at, arrival):
        self.n += 1
        if self.owner.fail_on is not None and self.n == self.owner.fail_on:
            raise Boom(f"append {self.n} failed")
        return self.tx.append(ev, recorded_at, arrival)

    def find(self, **kw):
        return self.tx.find(**kw)


@pytest.mark.parametrize("backend", ["memory", "sqlite"])
def test_failed_third_append_leaves_log_and_memory_unchanged(tmp_path, backend):
    from threadline.adapters.claude_code.normalize import Context, normalize
    from threadline.log.memory import MemoryContentStore

    inner = MemoryEventStore() if backend == "memory" else SqliteEventStore(tmp_path / "t.db")
    store = FailingStore(inner)
    clock = Clock()
    reactor = Reactor(store, registry=Registry([NotingDecider(count=2)]), settings=SETTINGS, clock=clock)
    ctx = Context(store=store, content=MemoryContentStore(), settings=SETTINGS)
    repo = make_repo(tmp_path, "a")

    reactor.ingest(normalize(hook_body("UserPromptSubmit", at=clock(), cwd=repo, prompt_id="p1", prompt="one"), ctx))
    before_state, before_seq = reactor.state, store.last_seq()
    assert before_seq == 3  # the prompt and its two decisions

    # The prompt appends, the first decision appends, the second decision fails.
    store.fail_on = 3
    clock.advance(seconds=5)
    with pytest.raises(Boom):
        reactor.ingest(
            normalize(hook_body("UserPromptSubmit", at=clock(), cwd=repo, prompt_id="p2", prompt="two"), ctx)
        )

    assert store.last_seq() == before_seq, "the log rolled back"
    assert reactor.state is before_state, "memory was not replaced"
    assert reactor.state == fold_all(store.read()), "the running daemon equals a fresh replay"

    # The daemon keeps running, and the same event succeeds on retry.
    store.fail_on = None
    out = reactor.ingest(
        normalize(hook_body("UserPromptSubmit", at=clock(), cwd=repo, prompt_id="p2", prompt="two"), ctx)
    )
    assert [s.type for s in out] == ["agent.prompt_submitted", "test.noted", "test.noted"]
    assert reactor.state == fold_all(store.read())
    assert find_mutable(reactor.state) == []


def test_failing_decider_is_logged_and_does_not_undo_capture(world, tmp_path):
    class Broken(NotingDecider):
        name = "broken"

        def decide(self, state, trigger, settings):
            raise RuntimeError("bad rule")

    from tests.conftest import World

    w = World(tmp_path, deciders=(Broken(),))
    out = w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=make_repo(tmp_path, "r"), prompt_id="p1"))
    assert [s.type for s in out] == ["agent.prompt_submitted", "decider.failed"]
    assert out[1].event.caused_by == (out[0].id,)
