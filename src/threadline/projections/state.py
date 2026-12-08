"""State, holding every projection, and ``fold``.

State is derived only from the log and can be rebuilt from it. It is immutable
all the way down: frozen dataclasses, tuples, frozensets and ``FrozenMap``.
``fold`` returns a new state and never changes the one it was given, which is
what lets the reactor discard a candidate state when a step fails.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime

from threadline.contracts.envelope import Stored
from threadline.domain.immutable import FrozenMap
from threadline.projections import day, labels, threads, work
from threadline.projections.day import Day, Evidence, Objective
from threadline.projections.labels import Labels
from threadline.projections.threads import Focus, Session, Thread
from threadline.projections.work import Work

_EMPTY: FrozenMap = FrozenMap()


@dataclass(frozen=True, slots=True)
class State:
    last_seq: int = 0
    now: datetime | None = None  # recorded time of the latest event
    events_by_type: FrozenMap[str, int] = _EMPTY
    sessions: FrozenMap[str, Session] = _EMPTY
    threads: FrozenMap[str, Thread] = _EMPTY
    focus: Focus | None = None
    days: FrozenMap[date, Day] = _EMPTY
    objectives: FrozenMap[str, Objective] = _EMPTY
    growth_threads: frozenset[str] = frozenset()
    growth_declined: frozenset[str] = frozenset()  # you turned growth mode off here: the fast check stays out
    growth_until: FrozenMap[str, datetime] = _EMPTY  # thread -> the agreed reveal, when growth mode is time-boxed
    # Each time friction held a prompt and you let it wait (no switch): trust,
    # which the reassurance fades with.
    trusted_holds: tuple[datetime, ...] = ()
    evidence: Evidence = Evidence()
    work: Work = Work()  # agent sessions' needs, discovered work, proposed changes
    labels: Labels = Labels()  # your labels on Threadline's judgments, and your profile
    prompt_trail: tuple[tuple[datetime, str], ...] = ()  # (when, thread) of recent prompts, by time
    criteria: tuple[str, str] | None = None  # (sha256, path) once registered


def fold(state: State, stored: Stored) -> State:
    if stored.seq <= state.last_seq:
        raise ValueError(f"fold out of order: seq {stored.seq} after {state.last_seq}")
    now = stored.recorded_at if state.now is None or stored.recorded_at > state.now else state.now
    counts = state.events_by_type.set(stored.type, state.events_by_type.get(stored.type, 0) + 1)
    state = replace(state, last_seq=stored.seq, now=now, events_by_type=counts)
    state = threads.reduce(state, stored)
    state = day.reduce(state, stored)
    state = work.reduce(state, stored)
    state = labels.reduce(state, stored)
    return state


def fold_all(events, state: State | None = None) -> State:
    state = state or State()
    for stored in events:
        state = fold(state, stored)
    return state
