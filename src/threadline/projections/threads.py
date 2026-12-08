"""Sessions, threads, and where your attention last went.

History (counts, first and last activity) takes every event. Present-tense
state, here ``focus``, takes only live and late events, and a late event only
when it is newer by source time than what is already held. A transcript import
or a stale spool can therefore never move the present.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING

from threadline.contracts.envelope import Arrival, Stored
from threadline.contracts.facts.agent import PromptSubmitted, SessionEnded, SessionStarted, TurnEnded, Workspace
from threadline.domain.threads import thread_id, thread_label

if TYPE_CHECKING:
    from threadline.projections.state import State


@dataclass(frozen=True, slots=True)
class Session:
    session_id: str
    harness: str
    thread_id: str
    first_at: datetime
    last_at: datetime
    prompts: int = 0
    turns: int = 0
    last_prompt_id: str | None = None
    last_prompt_at: datetime | None = None
    last_prompt_hash: str | None = None  # its text, in the content store
    last_turn_at: datetime | None = None
    config_dir: str | None = None
    live_starts: int = 0
    ended_at: datetime | None = None
    turn_secs: tuple[int, ...] = ()  # how long the agent worked on recent prompts: agent windows


@dataclass(frozen=True, slots=True)
class Thread:
    thread_id: str
    root: str
    branch: str
    label: str
    first_at: datetime
    last_at: datetime
    prompts: int = 0
    sessions: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Focus:
    """The thread your most recent prompt went to, by source time."""

    thread_id: str
    session_id: str
    prompt_id: str | None
    at: datetime


def reduce(state: State, stored: Stored) -> State:
    p = stored.payload
    sid = stored.event.session_id
    if sid is None or not isinstance(p, (SessionStarted, PromptSubmitted, TurnEnded, SessionEnded)):
        return state
    at = stored.occurred_at
    tid = stored.event.thread_id

    if isinstance(p, SessionEnded):
        s = state.sessions.get(sid)
        if s is None:
            return state
        return replace(
            state,
            sessions=state.sessions.set(sid, replace(s, ended_at=_max(s.ended_at, at), last_at=max(s.last_at, at))),
        )

    ws: Workspace = p.workspace
    tid = tid or thread_id(ws.root, ws.branch)
    state = _touch_thread(state, tid, ws, sid, at, prompt=isinstance(p, PromptSubmitted))

    s = state.sessions.get(sid) or Session(session_id=sid, harness=p.harness, thread_id=tid, first_at=at, last_at=at)
    s = replace(s, first_at=min(s.first_at, at), last_at=max(s.last_at, at))
    if isinstance(p, SessionStarted):
        s = replace(s, live_starts=s.live_starts + 1, config_dir=p.config_dir or s.config_dir)
    elif isinstance(p, PromptSubmitted):
        s = replace(s, prompts=s.prompts + 1, config_dir=p.config_dir or s.config_dir)
        if s.last_prompt_at is None or at >= s.last_prompt_at:
            s = replace(s, last_prompt_id=p.prompt_id, last_prompt_at=at, last_prompt_hash=p.text_hash, thread_id=tid)
        state = _maybe_focus(state, stored, Focus(thread_id=tid, session_id=sid, prompt_id=p.prompt_id, at=at))
        state = replace(state, prompt_trail=_trail(state.prompt_trail, at, tid))
    elif isinstance(p, TurnEnded):
        secs = s.turn_secs
        if (
            s.last_prompt_at is not None
            and at >= s.last_prompt_at
            and (s.last_turn_at is None or s.last_turn_at < s.last_prompt_at)
        ):
            secs = (*secs, int((at - s.last_prompt_at).total_seconds()))[-12:]
        s = replace(s, turns=s.turns + 1, last_turn_at=_max(s.last_turn_at, at), turn_secs=secs)
    return replace(state, sessions=state.sessions.set(sid, s))


def _touch_thread(state: State, tid: str, ws: Workspace, sid: str, at: datetime, *, prompt: bool) -> State:
    t = state.threads.get(tid) or Thread(
        thread_id=tid, root=ws.root, branch=ws.branch, label=thread_label(ws.root, ws.branch), first_at=at, last_at=at
    )
    t = replace(
        t,
        first_at=min(t.first_at, at),
        last_at=max(t.last_at, at),
        prompts=t.prompts + (1 if prompt else 0),
        sessions=t.sessions | {sid},
    )
    return replace(state, threads=state.threads.set(tid, t))


def _maybe_focus(state: State, stored: Stored, candidate: Focus) -> State:
    if stored.arrival is Arrival.HISTORICAL:
        return state
    if state.focus is not None and candidate.at < state.focus.at:
        return state  # a late event older than what we hold
    return replace(state, focus=candidate)


TRAIL = 600


def _trail(trail: tuple[tuple[datetime, str], ...], at: datetime, tid: str) -> tuple[tuple[datetime, str], ...]:
    """The most recent prompts by source time, whatever order they arrive in."""
    if trail and at >= trail[-1][0]:
        out = (*trail, (at, tid))
    else:
        out = tuple(sorted((*trail, (at, tid)), key=lambda x: x[0]))
    return out[-TRAIL:]


def _max(a: datetime | None, b: datetime) -> datetime:
    return b if a is None or b > a else a
