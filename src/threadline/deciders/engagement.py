"""The engagement plan, checked by rules and applied.

The engagement planner proposes the shape of the rest of the day: which
intentions and demands share a block, what kind of thinking each block is,
which items get growth mode, and what to do while agents work. Before it
becomes the plan, the rules take what is theirs:

- only intentions and demands that still exist, each placed exactly once;
  anything it left out goes where the rule baseline put it;
- a block holding a call to own is never a batch;
- minutes come from what is in a block, not from the model;
- growth premiums only where the day can carry them;
- commitments first, the active block untouched, blocks that ran keep their
  record.

The plan is living: the result applies at once, on the record with what
changed and how each new demand was placed, and you can put it back.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from threadline.contracts.decisions import Block, Placement, ReplanProposed, ResultSetAside
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.contracts.interpretations import EngagementPlanned
from threadline.deciders.replanner import (
    _again,
    _commitments_first,
    _diff,
    _signature,
    baseline_blocks,
    future_blocks,
    situation,
    size,
)
from threadline.deciders.rules import DayRules
from threadline.projections.selectors import live_candidates, thread_label
from threadline.projections.state import State


class EngagementReconciler:
    name = "engagement_reconciler"
    version = "1"
    triggers = frozenset({"engagement.planned"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, EngagementPlanned):
            return ()
        req = state.evidence.requests.get(p.request_id)
        if req is None or req.status != "done":
            return ()
        d = state.days.get(p.workday)
        if d is None or d.plan is None or not d.accepted_plan_id or d.closed:
            return ()
        if state.evidence.models.get(req.request_id, "").startswith("fallback:"):
            return ()  # the rule baseline already stands
        if any(r.reverted and req.at is not None and r.at >= req.at for r in d.revisions):
            return (ResultSetAside(request_id=req.request_id, reason="you put a plan back since it was asked"),)
        now = trigger.recorded_at
        data = json.loads(req.input_json)
        sit = situation(state, d, trigger, settings)
        rest = sit.rest
        live = {
            c.candidate_id: c
            for c in live_candidates(rest)
            if c.candidate_id not in sit.f.deferred and not (sit.active and c.candidate_id in sit.active.objective_ids)
        }
        dms = {dm.id: dm for dm in sit.demands}
        if not live and not dms:
            return ()
        wid = d.workday.isoformat()

        used: set[str] = set()
        blocks: list[Block] = []
        for eb in p.plan.blocks:
            ints = [i.id for i in eb.items if i.id in live and i.id not in used]
            used |= set(ints)
            ds = [i.id for i in eb.items if i.id in dms and i.id not in used]
            used |= set(ds)
            if not ints and not ds:
                continue
            growth = tuple(i.id for i in eb.items if i.mode == "growth" and i.id in set(ints) | set(ds))
            growth = tuple(
                x for x in growth if (x in live and x not in sit.f.efficient) or (x in dms and x in sit.growth_ok)
            )
            work = [x for x in ints if live[x].eff_kind != "development"]
            # Learning that shares a block with work is done while agents work: it takes no time of its own.
            concurrent = tuple(x for x in ints if live[x].eff_kind == "development" and work)
            kind = eb.kind
            if kind == "batch" and (any(dms[x].deep for x in ds) or work):
                kind = "deep"
            if kind == "development" and work:
                kind = "deep"
            if kind == "dispatch" and (ints or any(dms[x].deep for x in ds)):
                kind = "deep"
            lines = []
            if ints:
                lines.append(("in order: " if len(ints) > 1 else "") + "; ".join(live[x].eff_label for x in ints))
            lines += [f"{dms[x].kind.replace('_', ' ')}: {dms[x].title}" for x in ds][:4]
            if any(live[x].eff_kind == "commitment" for x in ints):
                lines.append("includes a commitment")
            b = Block(
                block_id=str(derived_id("block", wid, "eng", *sorted((*ints, *ds)))),
                kind=kind,
                title=" ".join(eb.title.split())[:60] or "Block",
                minutes=0,
                objective_ids=tuple(ints),
                threads=tuple(dict.fromkeys(dms[x].thread_id for x in ds)),
                lines=tuple(lines),
                context=next((live[x].eff_context for x in ints if live[x].eff_context), None),
                concurrent=concurrent,
                why=" ".join(eb.why.split())[:160],
                demands=tuple(ds),
                engagement=" ".join(eb.engagement.split())[:100],
                growth_items=growth,
                windows=tuple(" ".join(w.split())[:120] for w in eb.while_agents if w.strip())[:3],
                agents_blocked=tuple(dict.fromkeys(dms[x].thread_id for x in ds if dms[x].agent_waiting)),
            )
            blocks.append(size(b, sit, settings))

        # Whatever it left out goes where the rules would have put it.
        missing = (set(live) | set(dms)) - used
        if missing:
            for rb in baseline_blocks(state, sit, settings, now):
                left = [x for x in (*rb.objective_ids, *rb.demands) if x in missing]
                if not left:
                    continue
                missing -= set(left)
                kept = rb.model_copy(
                    update={
                        "objective_ids": tuple(x for x in rb.objective_ids if x in left),
                        "demands": tuple(x for x in rb.demands if x in left),
                        "concurrent": tuple(x for x in rb.concurrent if x in left),
                        "block_id": str(derived_id("block", wid, "eng", *sorted(left))),
                    }
                )
                blocks.append(size(kept, sit, settings))
        if not blocks:
            return ()

        # Blocked agents first, then commitments by deadline; the rest in the planner's order.
        head = [b for b in blocks if b.kind == "dispatch"]
        blocks = _commitments_first(rest, [*head, *(b for b in blocks if b.kind != "dispatch")], now)
        blocks = [b if b.block_id not in d.runs else b.model_copy(update={"block_id": _again(b, d)}) for b in blocks]
        if sit.active is not None:
            blocks = [sit.active, *blocks]

        current = future_blocks(d)
        # A block with the same work as one you have keeps its identity, and its time unless that's well off.
        same = {frozenset((*b.objective_ids, *b.demands)): b for b in current}
        kept = []
        for b in blocks:
            old = same.get(frozenset((*b.objective_ids, *b.demands)))
            if old is not None and b is not sit.active:
                b = b.model_copy(
                    update={
                        "block_id": old.block_id,
                        "minutes": old.minutes if abs(old.minutes - b.minutes) < 10 else b.minutes,
                    }
                )
            kept.append(b)
        blocks = kept
        if _signature(blocks) == _signature(current) and not p.plan.placements:
            return ()
        new = set(data.get("new_demands", []))
        placements = tuple(
            Placement(
                demand_id=x.id,
                title=dms[x.id].title,
                engagement=" ".join(x.engagement.split())[:80],
                minutes=dms[x.id].minutes,
                joins=next((b.title for b in blocks if x.id in b.demands), x.joins),
                overlaps_agent=x.overlaps_agent,
                changes_feasibility=x.changes_feasibility,
                shorten_current=x.shorten_current and _serves_commitment(rest, dms[x.id].serves),
                why=" ".join(x.why.split())[:160],
            )
            for x in p.plan.placements
            if x.id in dms and (x.id in new or not new)
        )
        replan_id = str(derived_id("replan", wid, "engagement", req.request_id))
        if replan_id in d.replans_dismissed:
            return (ResultSetAside(request_id=req.request_id, reason="you put the plan it replaced back"),)
        reason = (
            f"Fitted in new work from {thread_label(state, dms[next(iter(new))].thread_id)}"
            if new and next(iter(new)) in dms
            else "Reshaped around how the work fits together"
        )
        return (
            ReplanProposed(
                workday=d.workday,
                replan_id=replan_id,
                reason=reason,
                blocks=tuple(blocks),
                concessions=sit.f.concessions,
                deferred=sit.f.deferred,
                changes=tuple(_diff(d, current, blocks, sit.f.deferred)),
                based_on=d.accepted_plan_id,
                applied=settings.living_plan,
                source="engagement",
                placements=placements,
                note=" ".join((p.plan.note or "").split())[:200] or None,
            ),
        )


def _serves_commitment(d, cid: str | None) -> bool:
    c = d.candidates.get(cid) if cid else None
    return c is not None and c.eff_kind == "commitment"
