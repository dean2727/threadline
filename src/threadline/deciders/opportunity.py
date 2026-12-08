"""A7: the opportunity half of reading a turn.

``OpportunityRequests`` asks the opportunity reader about a turn once its
demand is known, and only when the demand is more than routine: a call to own,
something to understand first, a possible gap, or a consequential review, or
anything touching a growth area. ``OpportunityReconciler`` turns the reading
into an assessment with a suggested mode. Fit is not decided here: the
engagement plan places it.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from datetime import timedelta

from pydantic import BaseModel

from threadline.contracts.decisions import AnalysisRequested, OpportunityAssessed, ResultSetAside, TurnAssessed
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.interpretations import ExplainBackGraded, OpportunityRead
from threadline.deciders.turns import OWN, _clip
from threadline.projections.labels import growth_areas
from threadline.projections.selectors import live_candidates, thread_label, worth_values
from threadline.projections.state import State


def worth_reading(state: State, p: TurnAssessed) -> bool:
    if p.demand in (None, "none"):
        return False
    if p.demand in OWN or p.consequential or p.value in ("medium", "high"):
        return True
    ctx = (p.context or "").lower()
    return any(a.lower() in ctx for a in growth_areas(state))


def often_missing(state: State, workday, days: int = 14) -> list[str]:
    seen: Counter[str] = Counter()
    for rid, result in state.evidence.results.items():
        req = state.evidence.requests.get(rid)
        if isinstance(result, ExplainBackGraded) and req and workday - timedelta(days=days) < req.workday <= workday:
            seen.update(m for m in result.missing)
    return [m for m, _ in seen.most_common(5)]


class Settings(BaseModel):
    pass


class OpportunityRequests:
    name = "opportunity_requests"
    version = "1"
    triggers = frozenset({"turn.assessed"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, TurnAssessed) or not worth_reading(state, p):
            return ()
        turn_req = state.evidence.requests.get(p.request_id)
        if turn_req is None:
            return ()
        src = json.loads(turn_req.input_json)
        d = state.days.get(p.workday)
        recent = Counter(f for day, f in state.labels.exercised if p.workday - timedelta(days=14) < day <= p.workday)
        data = {
            "thread": thread_label(state, p.thread_id),
            "turn_at": p.turn_at.isoformat(),
            "demand": p.demand,
            "ask": p.ask,
            "context": p.context,
            "summary": p.summary,
            "value": p.value,
            "question": p.question,
            "knowledge": p.knowledge,
            "faculties": list(p.faculties),
            "intentions": [
                {"id": c.candidate_id, "title": c.eff_title} for c in (live_candidates(d) if d is not None else [])
            ],
            "growth_areas": growth_areas(state),
            "often_missing": often_missing(state, p.workday),
            "recent_faculties": [f for f, _ in recent.most_common(5)],
            "prompt_hash": src.get("prompt_hash"),
            "reply_hash": src.get("reply_hash"),
        }
        older = [
            ResultSetAside(request_id=r.request_id, reason="a newer turn of this session supersedes it")
            for r in state.evidence.pending()
            if r.analyzer == "opportunity_reader" and r.subject == p.session_id
        ]
        return (
            *older,
            AnalysisRequested(
                analyzer="opportunity_reader",
                subject=p.session_id,
                workday=p.workday,
                input_json=json.dumps(data, sort_keys=True),
            ),
        )


class OpportunityReconciler:
    name = "opportunity_reconciler"
    version = "1"
    triggers = frozenset({"opportunity.read"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, OpportunityRead):
            return ()
        req = state.evidence.requests.get(p.request_id)
        if req is None or req.status != "done":
            return ()
        data = json.loads(req.input_json)
        a = state.work.assessments.get(p.session_id)
        if a is None or a.turn_at.isoformat() != data.get("turn_at"):
            return (ResultSetAside(request_id=req.request_id, reason="the session has a newer turn"),)
        r = p.reading
        areas = {x.lower(): x for x in growth_areas(state)}
        area = areas.get((r.growth_area or "").lower())
        own = a.p.demand in OWN or a.p.consequential
        # Growth mode is proposed for consequential calls and anything touching
        # a growth area, never for routine work, and not where you turned it off.
        growth = (
            a.thread_id not in state.growth_declined
            and r.value != "none"
            and ((own and r.value in worth_values(state)) or (area is not None and a.p.demand not in ("approve",)))
        )
        return (
            OpportunityAssessed(
                workday=req.workday,
                session_id=p.session_id,
                thread_id=a.thread_id,
                request_id=req.request_id,
                turn_at=a.turn_at,
                value=r.value,
                faculty=r.faculty,
                concept=_clip(r.concept, 80) or None,
                primer=_clip(r.primer, 700) or None,
                position_question=_clip(r.position_question, 240) or None,
                gap_question=_clip(r.gap_question, 240) or None,
                better_question=_clip(r.better_question, 240) or None,
                growth_minutes=max(0, min(45, r.growth_minutes)),
                while_agent=_clip(r.while_agent, 120) or None,
                while_agent_minutes=max(0, min(60, r.while_agent_minutes)),
                growth_area=area,
                mode="growth" if growth else "efficient",
            ),
        )
