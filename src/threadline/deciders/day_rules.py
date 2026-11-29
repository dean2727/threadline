"""Small rule sets that hold a judgment each: the block clock, which reflection
questions are asked, and carryover at the end of the day."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel

from threadline.contracts.decisions import CarryoverApplied, CheckpointDue, ReflectionSelected
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.facts.user import CheckpointOpened, DayClosed, EveningStarted
from threadline.deciders.rules import DayRules
from threadline.projections.state import State


class BlockClock:
    """Soft timers: when the timebox runs out, a checkpoint is due. The block
    closes at your next natural breakpoint; nothing is interrupted."""

    name = "block_clock"
    version = "1"
    triggers = frozenset({"clock.tick"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        d = state.days.get(settings.workday(trigger.recorded_at))
        if d is None or d.active_block is None:
            return ()
        b, run = d.block(d.active_block), d.runs.get(d.active_block)
        if b is None or run is None or run.due:
            return ()
        if (trigger.recorded_at - run.started_at).total_seconds() >= b.minutes * 60:
            return (CheckpointDue(workday=d.workday, block_id=b.block_id, reason="timebox"),)
        return ()


class Bank(BaseModel):
    block: tuple[str, ...]
    batch: tuple[str, ...]
    daily: tuple[str, ...]


class ReflectionScheduler:
    name = "reflection_scheduler"
    version = "1"
    triggers = frozenset({"checkpoint.opened", "evening.started"})
    reacts_to_late = True

    def __init__(self, bank: Bank) -> None:
        self.bank = bank

    def settings(self) -> Bank:
        return self.bank

    def decide(self, state: State, trigger: Stored, settings: Bank) -> Sequence[Payload]:
        p = trigger.payload
        if isinstance(p, CheckpointOpened):
            b = state.days[p.workday].block(p.block_id)
            ids = settings.batch if b is None or b.kind in ("batch", "dispatch") else settings.block
            return (ReflectionSelected(cadence="block", scope=p.block_id, question_ids=ids),)
        if isinstance(p, EveningStarted):
            return (ReflectionSelected(cadence="daily", scope=p.workday.isoformat(), question_ids=settings.daily),)
        return ()


class Settings(BaseModel):
    archive_after_deferrals: int = 3


class Carryover:
    """Commitments carry forward. Everything else carries until it has been
    deferred a few times, then is archived. Nothing is deleted."""

    name = "carryover"
    version = "1"
    triggers = frozenset({"day.closed"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, DayClosed):
            return ()
        carried, archived = [], []
        for o in sorted(state.objectives.values(), key=lambda o: o.objective_id):
            if o.status != "open" or o.created_on > p.workday:
                continue
            if o.kind != "commitment" and o.deferrals + 1 >= settings.archive_after_deferrals:
                archived.append(o.objective_id)
            else:
                carried.append(o.objective_id)
        return (CarryoverApplied(workday=p.workday, carried=tuple(carried), archived=tuple(archived)),)


__all__ = ["Bank", "BlockClock", "Carryover", "EveningStarted", "ReflectionScheduler"]
