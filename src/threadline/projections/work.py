"""The work model beyond your intentions: what each agent session needs from
you, work agents surfaced, and changes they propose to your intentions.

The attention queue is a view of this, not a store: a session is in it while
its latest assessed turn needs something and you haven't prompted it or
cleared it since.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import TYPE_CHECKING

from threadline.contracts.decisions import ChangeProposed, OpportunityAssessed, TurnAssessed, WorkDiscovered
from threadline.contracts.envelope import Stored
from threadline.contracts.facts import user as u
from threadline.domain.immutable import FrozenMap

if TYPE_CHECKING:
    from threadline.projections.state import State


@dataclass(frozen=True, slots=True)
class Assessment:
    session_id: str
    thread_id: str
    workday: date
    at: datetime  # when the assessment was logged
    turn_at: datetime  # when the turn it read ended
    p: TurnAssessed


@dataclass(frozen=True, slots=True)
class Item:
    item_id: str
    workday: date
    title: str
    kind: str
    minutes: int
    why: str
    under: str | None
    thread_id: str
    session_id: str
    at: datetime
    status: str = "open"  # open, done, not_real
    demand: str | None = None


@dataclass(frozen=True, slots=True)
class Proposal:
    proposal_id: str
    workday: date
    candidate_id: str
    field: str
    proposed: str
    minutes: int | None
    why: str
    thread_id: str | None
    at: datetime
    status: str = "proposed"  # proposed, accepted, dismissed


@dataclass(frozen=True, slots=True)
class Work:
    assessments: FrozenMap[str, Assessment] = FrozenMap()  # session ID -> latest
    items: FrozenMap[str, Item] = FrozenMap()
    proposals: FrozenMap[str, Proposal] = FrozenMap()
    cleared: FrozenMap[str, datetime] = FrozenMap()  # session ID -> when you cleared it
    opportunities: FrozenMap[str, OpportunityAssessed] = FrozenMap()  # session ID -> latest
    history: FrozenMap[str, tuple[tuple[str, str], ...]] = FrozenMap()  # session ID -> recent (demand, ask)


def reduce(state: State, s: Stored) -> State:
    p = s.payload
    w = state.work
    if isinstance(p, TurnAssessed):
        prior = w.assessments.get(p.session_id)
        if prior is not None and prior.turn_at > p.turn_at:
            return state  # an older turn's reading never replaces a newer one
        a = Assessment(p.session_id, p.thread_id, p.workday, s.occurred_at, p.turn_at, p)
        past = (*w.history.get(p.session_id, ()), (p.demand or p.needs, p.ask))[-4:]
        return replace(
            state,
            work=replace(w, assessments=w.assessments.set(p.session_id, a), history=w.history.set(p.session_id, past)),
        )
    if isinstance(p, OpportunityAssessed):
        prior_o = w.opportunities.get(p.session_id)
        if prior_o is not None and prior_o.turn_at > p.turn_at:
            return state
        return replace(state, work=replace(w, opportunities=w.opportunities.set(p.session_id, p)))
    if isinstance(p, WorkDiscovered):
        if p.item_id in w.items:
            return state
        item = Item(
            p.item_id,
            p.workday,
            p.title,
            p.kind,
            p.minutes,
            p.why,
            p.under,
            p.thread_id,
            p.session_id,
            s.occurred_at,
            demand=p.demand,
        )
        return replace(state, work=replace(w, items=w.items.set(p.item_id, item)))
    if isinstance(p, ChangeProposed):
        if p.proposal_id in w.proposals:
            return state
        prop = Proposal(
            p.proposal_id,
            p.workday,
            p.candidate_id,
            p.field,
            p.proposed,
            p.minutes,
            p.why,
            p.thread_id,
            s.occurred_at,
        )
        return replace(state, work=replace(w, proposals=w.proposals.set(p.proposal_id, prop)))
    if isinstance(p, u.ChangeAccepted | u.ChangeDismissed):
        prop = w.proposals.get(p.proposal_id)
        if prop is None or prop.status != "proposed":
            return state
        status = "accepted" if isinstance(p, u.ChangeAccepted) else "dismissed"
        return replace(state, work=replace(w, proposals=w.proposals.set(p.proposal_id, replace(prop, status=status))))
    if isinstance(p, u.WorkSettled):
        item = w.items.get(p.item_id)
        if item is None:
            return state
        return replace(state, work=replace(w, items=w.items.set(p.item_id, replace(item, status=p.status))))
    if isinstance(p, u.QueueCleared):
        return replace(state, work=replace(w, cleared=w.cleared.set(p.session_id, s.occurred_at)))
    return state
