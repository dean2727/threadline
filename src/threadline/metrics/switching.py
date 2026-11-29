"""Prompt-level thread changes: how often your next prompt went to a different
thread than the one before it.

This is what transcripts can show. It can't show that you glanced at another
session, read its response, or lost your train of thought. It's the only
switching measure that exists in all three conditions (before Threadline, days
without it, days with it), so it's the one the stop criteria can compare.

Pure: give it stored events from any source, the live log, an import or an
experiment file. The log guarantees one event per prompt, so nothing here
deduplicates.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise

from threadline.contracts.envelope import Stored

PROMPT = "agent.prompt_submitted"


@dataclass(frozen=True)
class DayThreadChanges:
    day: date
    prompts: int
    threads: int
    sessions: int
    changes: int  # consecutive prompts, by source time, that went to different threads

    @property
    def changes_per_10_prompts(self) -> float:
        return 0.0 if self.prompts < 2 else round(10 * self.changes / (self.prompts - 1), 2)


def prompt_thread_changes(events: Iterable[Stored]) -> list[DayThreadChanges]:
    by_day: dict[date, list[tuple[datetime, str, str]]] = defaultdict(list)
    for s in events:
        if s.type == PROMPT and s.event.thread_id and s.event.session_id:
            by_day[s.event.day].append((s.occurred_at, s.event.thread_id, s.event.session_id))
    rows = []
    for day in sorted(by_day):
        prompts = sorted(by_day[day])
        changes = sum(1 for a, b in pairwise(prompts) if a[1] != b[1])
        rows.append(
            DayThreadChanges(
                day=day,
                prompts=len(prompts),
                threads=len({p[1] for p in prompts}),
                sessions=len({p[2] for p in prompts}),
                changes=changes,
            )
        )
    return rows
