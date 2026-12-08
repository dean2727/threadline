"""Shared settings and time helpers for deciders. "Now" is always read from the
log: the trigger's recorded time, or ``state.now``."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

from threadline.contracts.facts.user import Window
from threadline.domain.time import workday as _workday


class DayRules(BaseModel):
    model_config = ConfigDict(frozen=True)

    tz: str = "UTC"
    boundary_hour: int = 4
    buffer: float = 0.10  # estimates run optimistic
    dispatch_min: int = 5
    batch_min: int = 30
    transition_min: int = 5
    max_block_min: int = 120
    living_plan: bool = True  # revisions apply at once, stay on the record, and can be put back
    engagement_every_min: int = 4  # the engagement planner runs at most this often for new agent work
    default_windows: tuple[Window, ...] = (Window(start="09:00", end="12:30"), Window(start="13:30", end="17:30"))

    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.tz)

    def workday(self, at: datetime) -> date:
        return _workday(at, self.zone(), self.boundary_hour)


def window_minutes_left(windows: tuple[Window, ...], workday: date, now: datetime, rules: DayRules) -> int:
    tz = rules.zone()
    total = 0
    for w in windows:
        start = datetime.combine(workday, _hm(w.start), tzinfo=tz)
        end = datetime.combine(workday, _hm(w.end), tzinfo=tz)
        if end <= start:
            end += timedelta(days=1)
        lo = max(start, now.astimezone(tz)) if rules.workday(now) == workday else start
        if end > lo:
            total += int((end - lo).total_seconds() // 60)
    return total


def _hm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))
