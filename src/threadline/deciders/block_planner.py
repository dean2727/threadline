"""The block planner: one block per intellectual context, in priority and
dependency order.

Dispatch first when agents are waiting on you, then the first deep block, a
batch block, and the rest. Which intentions share a block, and which learning
fills agent windows, is decided in ``contexts.layout``. Block IDs are stable
across re-proposals, so a block you started keeps its identity.
"""

from __future__ import annotations

from collections.abc import Sequence

from threadline.contracts.decisions import Block, ForecastComputed, PlanProposed
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.deciders.contexts import Group, layout
from threadline.deciders.rules import DayRules
from threadline.projections.day import Candidate, Day
from threadline.projections.selectors import planned_why, thread_label, waiting_threads
from threadline.projections.state import State


class BlockPlanner:
    name = "block_planner"
    version = "5"
    triggers = frozenset({"forecast.computed"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        f = trigger.payload
        if not isinstance(f, ForecastComputed) or f.needs_choice:
            return ()
        d = state.days[f.workday]
        wid = f.workday.isoformat()
        groups = layout(d, f.deferred, settings, f.efficient)

        blocks: list[Block] = []
        waiting = waiting_threads(state, trigger.recorded_at)
        if waiting:
            # An agent that finished a turn may or may not need you; nothing here
            # knows of a decision blocking one (that needs demand analysis).
            labels = ", ".join(thread_label(state, t) for t in waiting[:4])
            blocks.append(
                Block(
                    block_id=str(derived_id("block", wid, "dispatch")),
                    kind="dispatch",
                    title="Check finished agents",
                    minutes=settings.dispatch_min,
                    threads=waiting,
                    lines=(f"Finished a turn: {labels}. Not known to be waiting on a decision.",),
                    agents_finished=waiting,
                    agents_blocked=(),
                )
            )

        blocks += work_blocks(d, groups, settings, f.efficient)
        return (PlanProposed(workday=f.workday, blocks=tuple(blocks), concessions=f.concessions),)


def work_blocks(
    d: Day,
    groups: list[Group],
    settings: DayRules,
    efficient: tuple[str, ...] | frozenset[str] = (),
    batch: Block | None = None,
) -> list[Block]:
    """Blocks for the given groups, in order, with the batch block after the
    first deep block (first of all when there is none)."""
    wid = d.workday.isoformat()
    accepted = [g for g in d.suggestions.values() if g.status == "accepted"]
    blocks: list[Block] = []

    def growth_for(c: Candidate) -> tuple[str, ...]:
        return tuple(g.text for g in accepted if g.kind == "growth" and g.candidate_id == c.candidate_id)

    def make(g: Group) -> Block:
        members = (*g.work, *g.concurrent)
        growth = tuple(t for c in g.work if c.candidate_id not in efficient for t in growth_for(c))
        lines: list[str] = []
        if len(members) == 1 and g.parts == 1:
            c = g.work[0]
            title = c.eff_label
            if c.eff_kind == "commitment":
                lines.append("commitment")
            if c.eff_checks:
                lines.append(f"done when: {'; '.join(c.eff_checks)}")
        else:
            title = g.name or f"{g.work[0].eff_title} and {len(members) - 1} related"
            if g.parts > 1:
                title += f" ({g.part + 1} of {g.parts})"
            lines.append(("in order: " if len(g.work) > 1 else "") + "; ".join(c.eff_label for c in g.work))
            if len(g.work) == 1 and g.work[0].eff_checks:
                lines.append(f"done when: {'; '.join(g.work[0].eff_checks)}")
            if g.concurrent:
                lines.append(f"while agents work: {', '.join(c.eff_label for c in g.concurrent)}")
            if any(c.eff_kind == "commitment" for c in g.work):
                lines.append("includes a commitment")
        lines += [f"growth mode: {t}" for t in growth]
        if any(c.candidate_id in efficient for c in g.work):
            lines.append("efficient mode")
        return Block(
            block_id=str(derived_id("block", wid, g.key)),
            kind=g.kind,
            title=title,
            minutes=g.minutes,
            objective_ids=tuple(c.candidate_id for c in members),
            lines=tuple(lines),
            growth=growth,
            context=g.name,
            concurrent=tuple(c.candidate_id for c in g.concurrent),
            why=planned_why(d, g.key),
        )

    batch = batch or Block(
        block_id=str(derived_id("block", wid, "batch")),
        kind="batch",
        title="Batch",
        minutes=settings.batch_min,
        lines=("Reviews and approvals across threads",),
    )
    placed_batch = False
    if not any(g.kind == "deep" for g in groups):
        blocks.append(batch)
        placed_batch = True
    for g in groups:
        blocks.append(make(g))
        if g.kind == "deep" and not placed_batch:
            blocks.append(batch)  # after the first deep block
            placed_batch = True
    return blocks
