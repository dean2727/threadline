"""Slice 3: the day keeps its plan honest after you accept it.

As the day moves (blocks end, agents surface work, commitments arrive, the
clock runs), the replanner works out what is left, checks it against the time
you have, and keeps a forecast with a range. When the rest of the day should
look different, it proposes the new version and says why; your accepted plan
stands until you take it.

What is left: intentions not finished, not moved to tomorrow and not in the
active block, each at what remains of its estimate, plus work agents found
under it. What waits in the queue, and work agents found under nothing, sizes
the batch block. The active block keeps its time: it changes only through you
or the gate.

When it doesn't fit, the morning's ladder applies to what is left. Commitments
are constraints: a commitment due today goes first, and if even first it can't
land in time (its chain of work is the bottleneck), freeing time elsewhere
fixes nothing, so the only rung left is to renegotiate, early, with a heads-up
you can send. Nothing is sent for you.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from threadline.contracts.decisions import (
    AnalysisRequested,
    Block,
    CommitmentRisk,
    Concession,
    DayForecast,
    ForecastComputed,
    ReplanProposed,
)
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.deciders.block_planner import work_blocks
from threadline.deciders.contexts import layout
from threadline.deciders.forecaster import forecast
from threadline.deciders.rules import DayRules
from threadline.domain.immutable import FrozenMap
from threadline.domain.measures import calibration, estimate_ratio, switch_minutes
from threadline.projections.day import Candidate, Day
from threadline.projections.labels import growth_areas
from threadline.projections.selectors import (
    Demand,
    agent_windows,
    continuity,
    demands,
    effective_relations,
    estimate_pairs,
    growth_minutes,
    last_energy,
    live_candidates,
    prediction_bias,
    switch_reasons,
    thread_label,
)
from threadline.projections.state import State

SPREAD = {"yours": 0.15, "stated": 0.2, "researched": 0.25, "default": 0.5}
REPLAN_ON = frozenset(
    {
        "checkpoint.completed",
        "work.discovered",
        "change.accepted",
        "commitment.confirmed",
        "graph.proposed",
        "candidate.edited",
        "candidate.removed",
        "work.settled",
        "objective.completed",
        "objective.abandoned",
        "replan.dismissed",
        "turn.assessed",
        "opportunity.assessed",
    }
)
TRIGGERS = REPLAN_ON | {"clock.tick", "block.started", "replan.accepted", "plan.accepted"}


def _round5(m: float) -> int:
    return max(5, round(m / 5.0) * 5)


def _hm(at: datetime, rules: DayRules) -> str:
    return at.astimezone(rules.zone()).strftime("%-I:%M %p").lower().replace(":00 ", " ")


class Replanner:
    name = "replanner"
    version = "2"
    triggers = TRIGGERS
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        now = trigger.recorded_at
        p = trigger.payload
        workday: date = getattr(p, "workday", None) or settings.workday(now)
        d = state.days.get(workday)
        if d is None or d.plan is None or not d.accepted_plan_id or d.closed or d.condition == "comparison":
            return ()
        sit = situation(state, d, trigger, settings)
        rest, f = sit.rest, sit.f
        cal = calibration(_history(state))

        blocks = baseline_blocks(state, sit, settings, now)
        blocks = _commitments_first(rest, blocks, now)
        risks, chain_bound = _risks(rest, blocks, now, sit.active_left, cal, settings)

        # Judge the whole load, before the ladder moves anything: that's the question.
        spread = _spread(rest, ())
        need = f.need_min + sum(c.eff_est for c in live_candidates(rest) if c.candidate_id in f.deferred)
        low, high = round(need * cal * (1 - spread / 2)), round(need * cal * (1 + spread))
        left = f.usable_min
        status = "on_track" if high <= left else "at_risk" if low <= left else "over"
        if risks and status == "on_track":
            status = "at_risk"
        bottleneck = "chain" if chain_bound else ("time" if status != "on_track" else "none")
        concessions = list(f.concessions)
        for r in risks:
            if r.chain_min and r.finish_low > r.deadline:
                who = r.owed_to or "whoever needs it"
                concessions.append(
                    Concession(
                        rung=5,
                        item=r.candidate_id,
                        text=f"Renegotiate {r.title} with {who}: it can't land before {_hm(r.finish_low, settings)}",
                    )
                )
        fc = DayForecast(
            workday=workday,
            left_min=left,
            need_low=low,
            need_high=high,
            status=status,  # type: ignore[arg-type]
            bottleneck=bottleneck,  # type: ignore[arg-type]
            risks=tuple(risks),
            calibration=cal,
            switch_min=sit.switch,
        )
        out: list[Payload] = []
        if _changed(d.day_forecast, fc):
            out.append(fc)

        # A block that already ran keeps its record: what's left of it is a new block.
        blocks = [b if b.block_id not in d.runs else b.model_copy(update={"block_id": _again(b, d)}) for b in blocks]
        if sit.active is not None:
            blocks = [sit.active, *blocks]
        current = future_blocks(d)
        if engaged(d) and _items(current) == _items(blocks) and _deferred_same(d, f.deferred):
            # The engagement plan's shape stands; only its sizes follow the estimates.
            resized = [size(b, sit, settings) if b is not sit.active else b for b in current]
            changed = [b for b, r in zip(current, resized, strict=True) if abs(b.minutes - r.minutes) >= 10]
            replan = (
                self._replan(d, trigger, resized, concessions, f, fc, settings, reason="Estimates changed")
                if changed
                else None
            )
        else:
            replan = self._replan(d, trigger, blocks, concessions, f, fc, settings)
        if replan is not None:
            out.append(replan)
        ask = engagement_request(state, d, trigger, sit, replan.blocks if replan else tuple(current), settings)
        if ask is not None:
            out.append(ask)
        return out

    def _replan(
        self,
        d: Day,
        trigger: Stored,
        blocks: list[Block],
        concessions: list[Concession],
        f: ForecastComputed,
        fc: DayForecast,
        settings: DayRules,
        reason: str | None = None,
    ) -> ReplanProposed | None:
        assert d.plan is not None
        current = future_blocks(d)
        new_sig, cur_sig = _signature(blocks), _signature(current)
        if new_sig == cur_sig:
            return None
        replan_id = str(derived_id("replan", d.workday.isoformat(), new_sig))
        if replan_id in d.replans_dismissed or (d.replan is not None and d.replan.replan_id == replan_id):
            return None
        reason = reason or _reason(trigger, d, fc)
        if reason is None:
            return None
        return ReplanProposed(
            workday=d.workday,
            replan_id=replan_id,
            reason=reason,
            blocks=tuple(blocks),
            concessions=tuple(concessions),
            deferred=f.deferred,
            changes=tuple(_diff(d, current, blocks, f.deferred)),
            based_on=d.accepted_plan_id,
            applied=settings.living_plan,
        )


# --- the situation, shared with the engagement reconciler --------------------------------
@dataclass(frozen=True)
class Situation:
    rest: Day  # what is left of each intention
    active_left: int
    active: Block | None
    f: ForecastComputed
    demands: tuple[Demand, ...]
    switch: int  # measured minutes to get back into a thread
    energy: str | None
    growth_ok: frozenset[str]  # demand IDs whose growth premium the day can carry


def situation(state: State, d: Day, trigger: Stored, settings: DayRules) -> Situation:
    now = trigger.recorded_at
    rest, active_left, active = remaining(state, d, now, settings)
    dms = tuple(demands(state, rest, now))
    switch = switch_minutes(state.prompt_trail)
    groups = len(layout(rest, (), settings))
    # Agent work needs your attention too: demands beyond what the batch block
    # already holds, plus getting back into each context you move to.
    extra = max(0, sum(dm.minutes for dm in dms) - settings.batch_min) + switch * max(0, groups - 1)
    f = forecast(state, rest, trigger, settings, accepted=True, fixed_extra=active_left + extra)
    energy = last_energy(d)
    tired = energy in ("depleted", "fatigued")
    premiums = sum(dm.growth_minutes for dm in dms if dm.mode == "growth")
    fits = f.need_min + premiums <= f.usable_min
    ok = frozenset(
        dm.id
        for dm in dms
        if dm.mode == "growth"
        and (dm.value == "high" or (fits and not tired and dm.thread_id not in state.growth_declined))
    )
    return Situation(rest, active_left, active, f, dms, switch, energy, ok)


ENGAGE = {
    "directing": "Steer agents through known work",
    "design": "Shape a solution and weigh its trade-offs",
    "investigation": "Find out why before changing anything",
    "learning": "Understand something new",
    "review": "Judge work already done",
    "communication": "Write and talk it through",
}
DEMAND_ENGAGE = {
    "position": "Form your own view, then compare",
    "tradeoff": "Weigh trade-offs with lasting consequences",
    "understand_first": "Understand the concept, then respond",
    "gap": "Check your understanding, then respond",
}


def baseline_blocks(state: State, sit: Situation, settings: DayRules, now: datetime) -> list[Block]:
    """The rules' plan: one block per intellectual context, with every demand
    placed by the kind of thinking it asks for. Quick go-aheads that unblock
    agents go first; calls to own go into the block of the work they bear on,
    or a deep block of their own context, never into a batch; routine reviews
    join their intention's block or the batch, grouped by context."""
    d, f = sit.rest, sit.f
    wid = d.workday.isoformat()
    groups = layout(d, f.deferred, settings, f.efficient)
    work = work_blocks(d, groups, settings, f.efficient, batch=_BATCH_PLACEHOLDER)
    where: dict[str, int] = {}
    for n, b in enumerate(work):
        for x in b.objective_ids:
            if x not in b.concurrent:
                where.setdefault(x, n)
    work = [b.model_copy(update={"engagement": _engagement(d, b)}) for b in work]

    dispatch: list[Demand] = []
    own: dict[str, list[Demand]] = {}
    routine: list[Demand] = []
    for dm in sit.demands:
        if dm.agent_waiting and dm.minutes <= 5 and not dm.deep:
            dispatch.append(dm)
        elif dm.serves in where:
            n = where[dm.serves]
            work[n] = _attach(work[n], dm, sit)
        elif dm.deep:
            own.setdefault(dm.context or thread_label(state, dm.thread_id), []).append(dm)
        else:
            routine.append(dm)
    windows = _windows(state, d, now)
    work = [_with_windows(b, windows) for b in work]

    out: list[Block] = []
    if dispatch:
        # Clear the quick go-aheads that unblock agents first, so they keep working while you think.
        out.append(
            Block(
                block_id=str(derived_id("block", wid, "dispatch")),
                kind="dispatch",
                title="Unblock waiting agents",
                minutes=max(settings.dispatch_min, min(15, sum(dm.minutes for dm in dispatch))),
                threads=tuple(dict.fromkeys(dm.thread_id for dm in dispatch)),
                lines=tuple(dm.title for dm in dispatch[:3]),
                agents_blocked=tuple(dict.fromkeys(dm.thread_id for dm in dispatch)),
                demands=tuple(dm.id for dm in dispatch),
                engagement="Quick go-aheads so agents keep working",
            )
        )
    thinking: list[Block] = []
    for ctx, items in own.items():
        b = Block(
            block_id=str(derived_id("block", wid, "think", ctx)),
            kind="deep",
            title=f"Think through: {ctx}"[:60],
            minutes=0,
            context=ctx,
            engagement=DEMAND_ENGAGE.get(items[0].kind, "Reason it through"),
            why="Calls worth owning, kept out of the batch so they aren't rubber-stamped",
        )
        for dm in items:
            b = _attach(b, dm, sit)
        thinking.append(b.model_copy(update={"minutes": _round5(max(15, b.minutes))}))
    batch_min = sum(dm.minutes for dm in routine)
    batch = Block(
        block_id=str(derived_id("block", wid, "batch")),
        kind="batch",
        title="Batch",
        minutes=max(settings.batch_min, min(60, _round5(batch_min) if batch_min else settings.batch_min)),
        lines=tuple(f"{dm.context or thread_label(state, dm.thread_id)}: {dm.title}" for dm in _by_context(routine)[:4])
        or ("Reviews and approvals across threads",),
        demands=tuple(dm.id for dm in _by_context(routine)),
        engagement="Routine reviews and approvals, by context",
    )
    for b in work:
        if b.block_id == _BATCH_PLACEHOLDER.block_id:
            out.extend(thinking)
            out.append(batch)
            thinking = []
        else:
            out.append(b)
    out.extend(thinking)
    return out


_BATCH_PLACEHOLDER = Block(block_id="batch-placeholder", kind="batch", title="Batch", minutes=0)


def _by_context(items: list[Demand]) -> list[Demand]:
    order: dict[str, int] = {}
    for dm in items:
        order.setdefault(dm.context or dm.thread_id, len(order))
    return sorted(items, key=lambda dm: order[dm.context or dm.thread_id])


def _engagement(d: Day, b: Block) -> str:
    for x in b.objective_ids:
        c = d.candidates.get(x)
        if c is not None and c.research is not None and c.research.thinking:
            return ENGAGE.get(c.research.thinking, "")
    return "Dedicated study" if b.kind == "development" else ""


def _attach(b: Block, dm: Demand, sit: Situation) -> Block:
    growth = dm.id in sit.growth_ok
    mins = dm.minutes + (dm.growth_minutes if growth else 0)
    verb = {"position": "decide", "tradeoff": "weigh", "understand_first": "understand", "gap": "check"}.get(
        dm.kind, dm.kind
    )
    return b.model_copy(
        update={
            "minutes": b.minutes + mins,
            "demands": (*b.demands, dm.id),
            "threads": tuple(dict.fromkeys((*b.threads, dm.thread_id))),
            "lines": (*b.lines, f"{verb}: {dm.title}"),
            "growth_items": (*b.growth_items, dm.id) if growth else b.growth_items,
        }
    )


def _windows(state: State, d: Day, now: datetime) -> dict[str, list[str]]:
    """What to study while agents work, by the intention it serves."""
    out: dict[str, list[str]] = {}
    for sid, o in state.work.opportunities.items():
        a = state.work.assessments.get(sid)
        if o.while_agent and a is not None and a.p.serves and a.workday == d.workday:
            out.setdefault(a.p.serves, []).append(o.while_agent)
    return out


def _with_windows(b: Block, windows: dict[str, list[str]]) -> Block:
    found = [w for x in b.objective_ids for w in windows.get(x, ())]
    if not found:
        return b
    return b.model_copy(update={"windows": tuple(dict.fromkeys((*b.windows, *found)))[:3]})


def size(b: Block, sit: Situation, settings: DayRules) -> Block:
    """A block's minutes from what is in it: what is left of its timed
    intentions, its demands, and the growth premiums the day can carry."""
    if b.kind == "dispatch":
        mins = sum(dm.minutes for dm in sit.demands if dm.id in b.demands) or settings.dispatch_min
        return b.model_copy(update={"minutes": max(settings.dispatch_min, min(15, mins))})
    if b.kind == "batch":
        mins = sum(dm.minutes for dm in sit.demands if dm.id in b.demands)
        return b.model_copy(update={"minutes": max(settings.batch_min, min(60, _round5(mins) if mins else 0))})
    total = 0
    for x in b.objective_ids:
        c = sit.rest.candidates.get(x)
        if c is None or x in b.concurrent or not c.live:
            continue
        total += min(c.eff_est, settings.max_block_min)
        if x in b.growth_items and x not in sit.f.efficient:
            total += growth_minutes(sit.rest, x)
    for dm in sit.demands:
        if dm.id in b.demands:
            total += dm.minutes + (dm.growth_minutes if dm.id in b.growth_items and dm.id in sit.growth_ok else 0)
    return b.model_copy(update={"minutes": min(settings.max_block_min, _round5(max(15, total)))})


def future_blocks(d: Day) -> list[Block]:
    assert d.plan is not None
    return [b for b in d.plan.blocks if not ((run := d.runs.get(b.block_id)) and run.outcome)]


def engaged(d: Day) -> bool:
    """The plan you have was shaped by the engagement planner, and you kept it."""
    return bool(d.revisions) and d.revisions[-1].source == "engagement" and not d.revisions[-1].reverted


def _items(blocks: Sequence[Block]) -> frozenset[str]:
    return frozenset(x for b in blocks for x in (*b.objective_ids, *b.demands))


def _deferred_same(d: Day, deferred: Sequence[str]) -> bool:
    return set(deferred) <= set(d.later)


QUIET = frozenset({"turn.assessed", "opportunity.assessed", "work.discovered", "clock.tick"})


def engagement_request(
    state: State, d: Day, trigger: Stored, sit: Situation, blocks: Sequence[Block], settings: DayRules
) -> AnalysisRequested | None:
    """Ask the engagement planner to shape the rest of the day when the work
    in it has changed: new demands from agents, a block ended, a commitment
    arrived. Not while one is running, and not more often than the setting
    for agent work alone."""
    if any(r.analyzer == "engagement_planner" for r in state.evidence.pending()):
        return None
    now = trigger.recorded_at
    known = _items(blocks)
    placed = {x for b in future_blocks(d) for x in b.demands}
    new = [dm.id for dm in sit.demands if dm.id not in placed]
    sig = hashlib.sha256("|".join(sorted(known)).encode()).hexdigest()[:16]
    # The one asked most recently: requests are kept in the order they were asked.
    # (Request IDs are derived hashes, so they say nothing about order.)
    asked = [
        r for r in state.evidence.requests.values() if r.analyzer == "engagement_planner" and r.workday == d.workday
    ]
    last = asked[-1] if asked else None
    quiet = trigger.type in QUIET
    if last is not None:
        before = json.loads(last.input_json)
        if before.get("sig") == sig and trigger.type not in ("checkpoint.completed", "commitment.confirmed"):
            return None
        # Bursts of agent work are planned together: after one request for agent
        # work, the next waits out the interval (the clock picks it up).
        if (
            quiet
            and before.get("because") in QUIET
            and last.at is not None
            and now - last.at < timedelta(minutes=settings.engagement_every_min)
        ):
            return None
    elif trigger.type == "clock.tick":
        return None
    if not blocks:
        return None
    data = engagement_input(state, d, sit, blocks, new, now, settings)
    data["sig"] = sig
    data["because"] = trigger.type
    return AnalysisRequested(
        analyzer="engagement_planner",
        subject=d.workday.isoformat(),
        workday=d.workday,
        input_json=json.dumps(data, sort_keys=True, default=str),
    )


def engagement_input(
    state: State, d: Day, sit: Situation, blocks: Sequence[Block], new: list[str], now: datetime, settings: DayRules
) -> dict:
    rest = sit.rest
    live = live_candidates(rest)

    def research(c, key, default=None):
        return getattr(c.research, key, default) if c.research is not None else default

    return {
        "now": now.astimezone(settings.zone()).strftime("%H:%M"),
        "left_min": sit.f.usable_min,
        "switch_min": sit.switch,
        "energy": sit.energy,
        "continuity": continuity(state, d.workday),
        "predictions": (
            "overestimates"
            if (bias := prediction_bias(state)) is not None and bias >= 0.75
            else "underestimates"
            if bias is not None and bias <= -0.75
            else None
        ),
        "active": {
            "title": sit.active.title,
            "minutes_left": sit.active_left,
            "items": list(sit.active.objective_ids),
        }
        if sit.active
        else None,
        "intentions": [
            {
                "id": c.candidate_id,
                "title": c.eff_title,
                "kind": c.eff_kind,
                "minutes": c.eff_est,
                "thinking": research(c, "thinking"),
                "develops": research(c, "develops"),
                "growth_minutes": growth_minutes(rest, c.candidate_id),
                "growth_why": research(c, "growth_why"),
                "context": c.eff_context,
                "deadline": c.deadline.isoformat() if c.deadline else None,
                "owed_to": c.owed_to,
                "deferred": c.candidate_id in sit.f.deferred,
                "efficient": c.candidate_id in sit.f.efficient,
            }
            for c in live
            if not (sit.active and c.candidate_id in sit.active.objective_ids)
        ],
        "demands": [
            {
                "id": dm.id,
                "thread": thread_label(state, dm.thread_id),
                "demand": dm.kind,
                "ask": dm.title,
                "minutes": dm.minutes,
                "consequential": dm.consequential,
                "agent_waiting": dm.agent_waiting,
                "urgency": dm.urgency,
                "serves": dm.serves,
                "context": dm.context,
                "artifacts": list(dm.artifacts),
                "value": dm.value,
                "faculty": dm.faculty,
                "concept": dm.concept,
                "growth_minutes": dm.growth_minutes,
                "growth_fits": dm.id in sit.growth_ok,
                "while_agent": dm.while_agent,
            }
            for dm in sit.demands
        ],
        "agents": [
            {
                "thread": thread_label(state, w.thread_id),
                "minutes_left": w.left_min,
                "serves": w.serves,
                "context": w.context,
            }
            for w in agent_windows(state, now)
        ],
        "relations": [
            {"kind": r.kind, "source": r.source_id, "target": r.target_id, "why": r.why}
            for r in effective_relations(rest)
        ],
        "growth_areas": growth_areas(state),
        "switch_reasons": switch_reasons(state, d.workday),
        "baseline": [
            {
                "title": b.title,
                "kind": b.kind,
                "engagement": b.engagement or b.kind,
                "items": [
                    {"id": x, "mode": "growth" if x in b.growth_items or x in b.growth else "efficient"}
                    for x in (*[o for o in b.objective_ids if o not in b.concurrent], *b.concurrent, *b.demands)
                ],
                "while_agents": list(b.windows),
                "why": b.why or "",
            }
            for b in blocks
            if b is not sit.active and not (sit.active and b.block_id == sit.active.block_id)
        ],
        "baseline_placements": [],
        "new_demands": new,
    }


def remaining(state: State, d: Day, now: datetime, rules: DayRules) -> tuple[Day, int, Block | None]:
    """The day as it stands: what is left of each intention, as a Day the
    layout and forecaster can plan, plus what is left of the active block."""
    assert d.plan is not None
    finished = {oid for oid, o in state.objectives.items() if o.status in ("completed", "abandoned", "archived")}
    gone = finished | set(d.later)
    active = d.block(d.active_block)
    active_left = 0
    if active is not None and (run := d.runs.get(active.block_id)) is not None:
        active_left = max(0, active.minutes - int((now - run.started_at).total_seconds() // 60))
        gone |= set(active.objective_ids)
    # Time already spent on unfinished blocks comes off what is left of their intentions.
    spent: dict[str, int] = {}
    for b in d.plan.blocks:
        run = d.runs.get(b.block_id)
        if run is None or run.outcome != "unfinished" or run.ended_at is None:
            continue
        timed = [x for x in b.objective_ids if x not in b.concurrent]
        took = int((run.ended_at - run.started_at).total_seconds() // 60)
        for x in timed:
            spent[x] = spent.get(x, 0) + took // max(1, len(timed))
    found: dict[str, int] = {}
    for i in state.work.items.values():
        if i.workday == d.workday and i.status == "open" and i.under:
            found[i.under] = found.get(i.under, 0) + i.minutes
    # Estimates sized from the code, corrected the way you usually correct them.
    ratio = estimate_ratio(estimate_pairs(state))
    cands: dict[str, Candidate] = {}
    for cid, c in d.candidates.items():
        if not c.live:
            cands[cid] = c
        elif cid in gone:
            cands[cid] = replace(c, removed=True)
        else:
            est = round(c.eff_est * ratio) if c.basis == "researched" else c.eff_est
            left = max(15, est - spent.get(cid, 0)) + found.get(cid, 0)
            cands[cid] = c if left == c.eff_est else replace(c, user_est=_round5(left))
    return replace(d, candidates=FrozenMap(cands)), active_left, active


def _again(b: Block, d: Day) -> str:
    n = 1
    while (bid := str(derived_id("block", b.block_id, "again", n))) in d.runs:
        n += 1
    return bid


def _history(state: State) -> list[tuple[int, int]]:
    """(planned, actual) minutes of every block you finished."""
    out = []
    for d in state.days.values():
        for b in d.plan.blocks if d.plan else ():
            run = d.runs.get(b.block_id)
            if run and run.outcome == "finished" and run.ended_at and b.kind in ("deep", "development"):
                out.append((b.minutes, int((run.ended_at - run.started_at).total_seconds() // 60)))
    return out


def _spread(d: Day, deferred: Sequence[str]) -> float:
    cands = [c for c in live_candidates(d) if c.candidate_id not in deferred]
    total = sum(c.eff_est for c in cands)
    if not total:
        return 0.2
    return sum(SPREAD.get(c.basis, 0.3) * c.eff_est for c in cands) / total


def _commitments_first(d: Day, blocks: list[Block], now: datetime) -> list[Block]:
    """A block holding a commitment due today goes first, earliest deadline
    first, after any dispatch block. The rest keep their order."""
    due = {
        c.candidate_id: c.deadline
        for c in live_candidates(d)
        if c.deadline is not None and c.eff_kind == "commitment" and c.deadline > now - timedelta(hours=12)
    }
    if not due:
        return blocks

    def deadline(b: Block) -> datetime | None:
        found = [due[x] for x in b.objective_ids if x in due]
        return min(found) if found else None

    head = [b for b in blocks if b.kind == "dispatch"]
    urgent = sorted((b for b in blocks if b.kind != "dispatch" and deadline(b)), key=lambda b: deadline(b))  # type: ignore[arg-type, return-value]
    rest = [b for b in blocks if b not in head and b not in urgent]
    return [*head, *urgent, *rest]


def _risks(
    d: Day, blocks: list[Block], now: datetime, active_left: int, cal: float, rules: DayRules
) -> tuple[list[CommitmentRisk], bool]:
    """Each commitment due today against when it lands in this order. A
    commitment whose own chain of work can't fit before its deadline is
    bounded by the chain, not by the rest of the day."""
    live = {c.candidate_id: c for c in live_candidates(d)}
    depends = {(r.source_id, r.target_id) for r in effective_relations(d) if r.kind == "depends_on"}
    out: list[CommitmentRisk] = []
    chain_bound = False
    clock = now + timedelta(minutes=active_left * cal)
    ends: dict[str, datetime] = {}
    for b in blocks:
        clock += timedelta(minutes=(b.minutes + rules.transition_min) * cal)
        for x in b.objective_ids:
            ends[x] = clock
    for cid, c in live.items():
        if c.deadline is None or c.eff_kind != "commitment" or cid not in ends:
            continue
        chain = c.eff_est + sum(live[t].eff_est for s, t in depends if s == cid and t in live)
        spread = SPREAD.get(c.basis, 0.3)
        lands = ends[cid]
        low = lands - timedelta(minutes=c.eff_est * spread / 2)
        high = lands + timedelta(minutes=c.eff_est * spread)
        margin = timedelta(minutes=max(15, chain // 10))
        if high + margin <= c.deadline:
            continue
        bound = now + timedelta(minutes=active_left + chain * cal) > c.deadline
        chain_bound = chain_bound or bound
        who = c.owed_to or "them"
        when = _hm(c.deadline, rules)
        heads_up = (
            f"Heads-up: {c.eff_title} won't make {when}. I can have it by {_hm(high, rules)}. Does that work?"
            if bound
            else f"Heads-up: {c.eff_title} is tight for {when}. I'm on it now and will tell you by "
            f"{_hm(min(c.deadline, now + timedelta(minutes=60)), rules)} if it slips."
        )
        out.append(
            CommitmentRisk(
                candidate_id=cid,
                title=c.eff_title,
                owed_to=c.owed_to,
                deadline=c.deadline,
                finish_low=low,
                finish_high=high,
                chain_min=chain,
                heads_up=heads_up if c.owed_to else heads_up.replace("Heads-up:", f"Heads-up for {who}:"),
            )
        )
    return out, chain_bound


def _signature(blocks: Sequence[Block]) -> str:
    parts = [
        f"{b.kind}:{','.join(b.objective_ids)}:{','.join(b.demands)}:{_round5(b.minutes) // 15}"
        for b in blocks
        if b.kind != "batch"
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _changed(old: DayForecast | None, new: DayForecast) -> bool:
    if old is None:
        return True
    if (old.status, old.bottleneck, [r.candidate_id for r in old.risks]) != (
        new.status,
        new.bottleneck,
        [r.candidate_id for r in new.risks],
    ):
        return True
    return (
        abs(old.need_low - new.need_low) >= 10
        or abs(old.need_high - new.need_high) >= 10
        or abs(old.left_min - new.left_min) >= 15
        or old.switch_min != new.switch_min
    )


def _reason(trigger: Stored, d: Day, fc: DayForecast) -> str | None:
    t = trigger.type
    p = trigger.payload
    if t == "checkpoint.completed":
        b = d.block(getattr(p, "block_id", None))
        name = b.title if b else "A block"
        return f"{name} ended {'unfinished' if getattr(p, 'outcome', '') == 'unfinished' else 'finished'}"
    if t == "work.discovered":
        return "Agents found more work"
    if t in ("turn.assessed", "opportunity.assessed"):
        return "An agent needs your thinking"
    if t == "change.accepted":
        return "You accepted a change to an intention"
    if t == "commitment.confirmed":
        return "You took on a commitment"
    if t == "graph.proposed":
        return "You added to today"
    if t in ("candidate.edited", "candidate.removed"):
        return "You changed an intention"
    if t in ("work.settled", "objective.completed", "objective.abandoned"):
        return "Work finished early"
    if t == "clock.tick" and fc.status != "on_track":
        if fc.risks:
            return f"{fc.risks[0].title} is at risk"
        return "The rest of the day no longer fits"
    return None


def _diff(d: Day, current: Sequence[Block], new: Sequence[Block], deferred: Sequence[str]) -> list[str]:
    def title(cid: str) -> str:
        c = d.candidates.get(cid)
        return c.eff_label if c else cid

    before = {b.block_id: b for b in current}
    after = {b.block_id: b for b in new}
    ran = {
        x
        for bid, run in d.runs.items()
        if run.outcome == "unfinished" and (rb := d.block(bid))
        for x in rb.objective_ids
    }
    out: list[str] = []
    for b in new:
        if b.block_id not in before and b.kind not in ("batch",):
            again = set(b.objective_ids) & ran
            out.append(f"{'Continue' if again else 'New'}: {b.title} ({b.minutes} min{' left' if again else ''})")
        elif b.block_id in before and abs(before[b.block_id].minutes - b.minutes) >= 10:
            out.append(f"{b.title}: {before[b.block_id].minutes} → {b.minutes} min")
    for cid in deferred:
        out.append(f"To tomorrow: {title(cid)}")
    for b in current:
        if b.block_id not in after and b.kind != "batch" and not set(b.objective_ids) & set(deferred):
            out.append(f"Dropped: {b.title}")
    old_order = [b.block_id for b in current if b.block_id in after and b.kind != "batch"]
    new_order = [b.block_id for b in new if b.block_id in before and b.kind != "batch"]
    if old_order != new_order and new_order:
        first = after[new_order[0]]
        if old_order and old_order[0] != new_order[0]:
            out.append(f"First now: {first.title}")
    return out
