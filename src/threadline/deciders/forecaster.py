"""Does the day fit? Crude, as slice 1 intends: the human attention the plan
needs against your remaining time, minus a buffer. Agent time never counts as
your capacity. When it doesn't fit: one question (which intention to protect),
then the concession ladder, each change listed.
"""

from __future__ import annotations

from collections.abc import Sequence

from threadline.contracts.decisions import Concession, ForecastComputed
from threadline.contracts.envelope import Payload, Stored
from threadline.deciders.contexts import layout
from threadline.deciders.rules import DayRules, window_minutes_left
from threadline.projections.day import Day
from threadline.projections.selectors import growth_minutes, live_candidates, waiting_threads
from threadline.projections.state import State

TRIGGERS = frozenset(
    {
        "graph.proposed",
        "link.rejected",
        "candidate.kind_changed",
        "candidate.edited",
        "change.accepted",
        "candidate.removed",
        "suggestion.accepted",
        "suggestion.dismissed",
        "carryover.decided",
        "protection.chosen",
        "intake.windows_set",
        "day.condition_assigned",
        "grouping.set",
        "context.set",
        "relation.rejected",
        "relation.added",
    }
)


class Forecaster:
    name = "forecaster"
    version = "4"
    triggers = TRIGGERS
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        workday = getattr(trigger.payload, "workday", None)
        d = state.days.get(workday) if workday else None
        if d is None or d.condition == "comparison" or d.accepted_plan_id or not live_candidates(d):
            return ()
        return (forecast(state, d, trigger, settings),)


def forecast(
    state: State, d: Day, trigger: Stored, rules: DayRules, *, accepted: bool = False, fixed_extra: int = 0
) -> ForecastComputed:
    """``accepted``: the day is under way. Its estimates are what you accepted,
    so the verdict is firm, and an overload is met with the ladder rather than
    by asking you to choose what to protect. ``fixed_extra``: attention already
    committed, such as what is left of the active block."""
    available = window_minutes_left(d.windows or rules.default_windows, d.workday, trigger.recorded_at, rules)
    usable = round(available * (1 - rules.buffer))
    cands = live_candidates(d)
    # Blocks follow contexts, and learning that shares a context with work fills
    # agent windows, so it takes none of your scheduled time.
    groups = layout(d, (), rules)
    in_windows = {c.candidate_id for g in groups for c in g.concurrent}
    # An intention longer than one block is scheduled for one block today; the rest carries over.
    items: dict[str, int] = {
        c.candidate_id: min(c.eff_est, rules.max_block_min) for c in cands if c.candidate_id not in in_windows
    }
    premiums: dict[str, int] = {
        c.candidate_id: growth_minutes(d, c.candidate_id) for c in cands if c.candidate_id in items
    }
    blocks = len(groups) + 1 + (1 if waiting_threads(state, trigger.recorded_at) else 0)
    fixed = rules.batch_min + rules.transition_min * max(0, blocks - 1)
    fixed += rules.dispatch_min if waiting_threads(state, trigger.recorded_at) else 0
    fixed += fixed_extra

    deferred: list[str] = []
    efficient: list[str] = []
    concessions: list[Concession] = []

    def need() -> int:
        return (
            fixed
            + sum(v for k, v in items.items() if k not in deferred)
            + sum(v for k, v in premiums.items() if k not in deferred and k not in efficient)
        )

    def title(cid: str) -> str:
        return d.candidates[cid].eff_title

    has_commitment = any(c.eff_kind == "commitment" for c in cands)
    choosable = [c for c in cands if c.eff_kind != "commitment"]
    # A verdict needs a reviewed grouping and estimates with a basis: yours,
    # stated, or sized from reading the code. Until then the numbers are a
    # sketch, and no concessions are made from guesses.
    defaults = [c.candidate_id for c in cands if c.basis == "default" and c.candidate_id in items]
    reasons = []
    if accepted:
        pass
    elif not d.grouping_reviewed:
        reasons.append("You haven't confirmed the grouping yet.")
    if defaults and not accepted:
        reasons.append(f"{len(defaults)} of {len(items)} estimates are defaults, not yours.")
    firm = not reasons
    needs_choice = False
    if firm and need() > usable:
        if d.protection is None and len(choosable) > 1 and not accepted:
            needs_choice = True
        else:
            protected = {d.protection} if d.protection else set()
            # Rung 1: nonurgent intentions, optional first, most recently said first.
            for kind in ("optional", "intention"):
                for c in reversed(cands):
                    if need() <= usable:
                        break
                    if c.eff_kind == kind and c.candidate_id not in protected:
                        deferred.append(c.candidate_id)
                        concessions.append(
                            Concession(rung=1, item=c.candidate_id, text=f"{title(c.candidate_id)} → tomorrow")
                        )
            # Rung 2: efficient mode for lower-value integrated learning.
            for c in cands:
                if need() <= usable:
                    break
                cid = c.candidate_id
                if premiums[cid] and cid not in deferred and cid not in protected and c.eff_kind != "commitment":
                    efficient.append(cid)
                    concessions.append(Concession(rung=2, item=cid, text=f"{title(cid)}: efficient mode"))
            # Rung 3: defer dedicated learning.
            for c in reversed(cands):
                if need() <= usable:
                    break
                if c.eff_kind == "development" and c.candidate_id not in protected and c.candidate_id in items:
                    deferred.append(c.candidate_id)
                    concessions.append(
                        Concession(rung=3, item=c.candidate_id, text=f"{title(c.candidate_id)} → deferred")
                    )
            # Rung 4: efficient mode for higher-value learning, only to protect a commitment.
            if has_commitment:
                for c in cands:
                    if need() <= usable:
                        break
                    cid = c.candidate_id
                    if premiums[cid] and cid not in deferred and cid not in efficient:
                        efficient.append(cid)
                        concessions.append(
                            Concession(
                                rung=4, item=cid, text=f"{title(cid)}: efficient mode, to protect the commitment"
                            )
                        )
    total = need()
    return ForecastComputed(
        workday=d.workday,
        available_min=available,
        usable_min=usable,
        need_min=total,
        over_min=total - usable,
        needs_choice=needs_choice,
        concessions=tuple(concessions),
        deferred=tuple(deferred),
        efficient=tuple(efficient),
        confidence="firm" if firm else "provisional",
        reasons=tuple(reasons),
        default_estimates=tuple(defaults),
    )
