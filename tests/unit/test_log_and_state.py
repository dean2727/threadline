from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from tests.conftest import TZ, World, hook_body, make_repo
from threadline.contracts.envelope import Arrival
from threadline.domain.immutable import FrozenMap, find_mutable
from threadline.domain.time import workday
from threadline.log.sqlite import SqliteContentStore, SqliteEventStore


def test_sqlite_refuses_update_and_delete(tmp_path):
    store = SqliteEventStore(tmp_path / "t.db")
    w = World(tmp_path)
    [s] = w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=make_repo(tmp_path, "r"), prompt_id="p"))
    with store.transaction() as tx:
        tx.append(s.event, s.recorded_at, Arrival.LIVE)
    for sql in ("UPDATE events SET type = 'x'", "DELETE FROM events"):
        with pytest.raises(Exception, match="append-only"), store.engine.begin() as conn:
            conn.execute(text(sql))
    assert store.count() == 1


def test_sqlite_dedupes_by_source_key_and_reads_back(tmp_path):
    store = SqliteEventStore(tmp_path / "t.db")
    w = World(tmp_path)
    [s] = w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=make_repo(tmp_path, "r"), prompt_id="p"))
    with store.transaction() as tx:
        first, new1 = tx.append(s.event, s.recorded_at, Arrival.LIVE)
        again, new2 = tx.append(s.event, s.recorded_at, Arrival.LIVE)
    assert (new1, new2) == (True, False)
    assert again.seq == first.seq
    assert next(iter(store.read())).event == s.event
    assert store.with_key_prefix("claude_code:prompt:")[0].seq == first.seq


def test_content_store_round_trips(tmp_path):
    content = SqliteContentStore(SqliteEventStore(tmp_path / "t.db"))
    digest = content.put(b"hello" * 100)
    assert content.put(b"hello" * 100) == digest
    assert content.get(digest) == b"hello" * 100


def test_frozen_does_not_mean_immutable_and_the_walk_catches_it():
    class Leaky(BaseModel):
        model_config = ConfigDict(frozen=True)
        d: dict

    assert find_mutable(Leaky(d={"a": 1})) == ["state.d: dict"]
    assert find_mutable(FrozenMap({"a": (1, 2)})) == []
    with pytest.raises(AttributeError):
        FrozenMap({"a": 1})._d = {}  # type: ignore[misc]


def test_workday_boundary():
    late_night = datetime(2026, 11, 26, 8, 30, tzinfo=UTC)  # 2:30 am in Chicago
    assert workday(late_night, TZ, 4) == date(2026, 11, 25)


def test_threads_are_keyed_on_root_and_branch(world, tmp_path):
    repo = make_repo(tmp_path, "a", branch="main")
    (repo / "sub").mkdir()
    [x] = world.hook(hook_body("UserPromptSubmit", at=world.clock(), cwd=repo, prompt_id="p1"))
    [y] = world.hook(hook_body("UserPromptSubmit", at=world.clock.advance(seconds=1), cwd=repo / "sub", prompt_id="p2"))
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/feature\n")
    [z] = world.hook(hook_body("UserPromptSubmit", at=world.clock.advance(seconds=1), cwd=repo, prompt_id="p3"))
    assert x.event.thread_id == y.event.thread_id != z.event.thread_id


def test_duplicates_leave_no_gaps_in_seq(tmp_path):
    store = SqliteEventStore(tmp_path / "t.db")
    w = World(tmp_path)
    repo = make_repo(tmp_path, "r")
    [a] = w.hook(hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="a"))
    [b] = w.hook(hook_body("UserPromptSubmit", at=w.clock.advance(seconds=1), cwd=repo, prompt_id="b"))
    with store.transaction() as tx:
        tx.append(a.event, a.recorded_at, Arrival.LIVE)
        tx.append(a.event, a.recorded_at, Arrival.LIVE)
        tx.append(b.event, b.recorded_at, Arrival.LIVE)
    assert [s.seq for s in store.read()] == [1, 2]
