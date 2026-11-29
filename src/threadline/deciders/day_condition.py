"""Draws the weekly day without Threadline, once the stop criteria are registered.

The draw is deterministic: a hash of the criteria file and the ISO week picks
one weekday, so any assignment can be re-derived and audited. Before the
criteria are registered every day is a development day, which never enters
the comparison.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from threadline.contracts.decisions import DayConditionAssigned
from threadline.contracts.envelope import Payload, Stored
from threadline.deciders.rules import DayRules
from threadline.projections.state import State


class DayCondition:
    name = "day_condition"
    version = "1"
    triggers = frozenset({"intake.started", "clock.tick", "evening.started", "agent.prompt_submitted"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        workday = getattr(trigger.payload, "workday", None) or trigger.event.day
        if settings.workday(trigger.recorded_at) != workday:
            return ()  # only the current day is assigned
        d = state.days.get(workday)
        if d is not None and d.condition is not None:
            return ()
        if state.criteria is None:
            return (
                DayConditionAssigned(
                    workday=workday, condition="development", criteria_sha256=None, draw="criteria not registered"
                ),
            )
        sha = state.criteria[0]
        if workday.weekday() >= 5:
            return (DayConditionAssigned(workday=workday, condition="threadline", criteria_sha256=sha, draw="weekend"),)
        year, week, _ = workday.isocalendar()
        seed = hashlib.sha256(f"{sha}:{year}-W{week:02d}".encode()).hexdigest()
        off = int(seed[:8], 16) % 5
        condition = "comparison" if workday.weekday() == off else "threadline"
        draw = f"sha256(criteria:{year}-W{week:02d})[:8] % 5 = {off} (0 is Monday)"
        return (DayConditionAssigned(workday=workday, condition=condition, criteria_sha256=sha, draw=draw),)
