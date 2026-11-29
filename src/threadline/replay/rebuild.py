"""Faithful rebuild: fold the log into a fresh state. No LLM calls, ever."""

from __future__ import annotations

import time
from dataclasses import dataclass

from threadline.log.store import EventStore
from threadline.projections.state import State, fold_all


@dataclass(frozen=True)
class RebuildReport:
    events: int
    seconds: float
    state: State
    deterministic: bool | None  # None when not checked


def rebuild(store: EventStore, *, check: bool = False) -> RebuildReport:
    start = time.perf_counter()
    events = list(store.read())
    state = fold_all(events)
    seconds = time.perf_counter() - start
    deterministic = None
    if check:
        deterministic = fold_all(store.read()) == state
    return RebuildReport(events=len(events), seconds=round(seconds, 3), state=state, deterministic=deterministic)
