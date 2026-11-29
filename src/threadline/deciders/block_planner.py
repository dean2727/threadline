"""The crude block planner: priority and dependency order, fixed block lengths.

Dispatch first when agents are waiting on you, then the first deep block, a
batch block, and the rest. Block IDs are stable across re-proposals, so a block
you started keeps its identity.
"""

from __future__ import annotations

from collections.abc import Sequence

from threadline.contracts.decisions import Block, BlockKind, ForecastComputed, PlanProposed
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.deciders.rules import DayRules
from threadline.projections.selectors import live_candidates, thread_label, waiting_threads
from threadline.projections.state import State


class BlockPlanner:
    name = "block_planner"
    version = "1"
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
        cands = [c for c in live_candidates(d) if c.candidate_id not in f.deferred]
        rank = {"commitment": 0}
        cands.sort(
            key=lambda c: (
                rank.get(c.eff_kind, 2) if c.candidate_id != d.protection else 1,
                d.order.index(c.candidate_id),
            )
        )
        accepted = [g for g in d.suggestions.values() if g.status == "accepted"]
        concurrent = {g.candidate_id for g in accepted if g.kind == "concurrent" and g.candidate_id}

        blocks: list[Block] = []
        waiting = waiting_threads(state, trigger.recorded_at)
        if waiting:
            labels = ", ".join(thread_label(state, t) for t in waiting[:4])
            blocks.append(
                Block(
                    block_id=str(derived_id("block", wid, "dispatch")),
                    kind="dispatch",
                    title="Dispatch",
                    minutes=settings.dispatch_min,
                    threads=waiting,
                    lines=(f"Quick decisions that unblock agents: {labels}",),
                )
            )
        deep = [c for c in cands if c.eff_kind != "development"]
        dev = [c for c in cands if c.eff_kind == "development" and (c.candidate_id not in concurrent or not deep)]

        def make(c, kind: BlockKind) -> Block:
            growth = tuple(g.text for g in accepted if g.kind == "growth" and g.candidate_id == c.candidate_id)
            premium = (
                0
                if c.candidate_id in f.efficient
                else sum(g.minutes for g in accepted if g.kind == "growth" and g.candidate_id == c.candidate_id)
            )
            lines = []
            if c.eff_kind == "commitment":
                lines.append("commitment")
            lines += [f"growth mode: {t}" for t in growth] if c.candidate_id not in f.efficient else ["efficient mode"]
            return Block(
                block_id=str(derived_id("block", wid, c.candidate_id)),
                kind=kind,
                title=c.eff_title,
                minutes=min(settings.max_block_min, c.eff_est + premium),
                objective_ids=(c.candidate_id,),
                lines=tuple(lines),
                growth=growth,
            )

        for i, c in enumerate(deep):
            b = make(c, "deep")
            if i == 0 and concurrent:
                names = [d.candidates[x].eff_title for x in concurrent if x in d.candidates and x not in f.deferred]
                if names:
                    b = b.model_copy(
                        update={
                            "lines": (*b.lines, f"while agents work: {', '.join(names)}"),
                            "objective_ids": (*b.objective_ids, *[x for x in concurrent if x in d.candidates]),
                        }
                    )
            blocks.append(b)
            if i == 0:
                blocks.append(
                    Block(
                        block_id=str(derived_id("block", wid, "batch")),
                        kind="batch",
                        title="Batch",
                        minutes=settings.batch_min,
                        lines=("Reviews and approvals across threads",),
                    )
                )
        if not deep:
            blocks.append(
                Block(
                    block_id=str(derived_id("block", wid, "batch")),
                    kind="batch",
                    title="Batch",
                    minutes=settings.batch_min,
                    lines=("Reviews and approvals across threads",),
                )
            )
        for c in dev:
            blocks.append(make(c, "development"))
        return (PlanProposed(workday=f.workday, blocks=tuple(blocks), concessions=f.concessions),)
