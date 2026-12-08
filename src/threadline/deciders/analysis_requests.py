"""Which analyses run. Each request is logged with its trigger, the revisions it
read, and a self-contained input, so it survives a restart and its result can
be checked against what has changed since."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from threadline.contracts.decisions import AnalysisRequested, GraphProposed
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.facts.user import (
    CheckpointOpened,
    GroupingSet,
    IntakeSubmitted,
    PlanningRequested,
    ReflectionAnswered,
)
from threadline.projections.day import Day
from threadline.projections.labels import growth_areas
from threadline.projections.selectors import (
    effective_links,
    effective_relations,
    known_projects,
    live_candidates,
    thread_roots,
    unfinished_before,
)
from threadline.projections.state import State

MORNING_EXPLAIN = "morning.explain_back.v1"
DAILY_EXPLAIN = "daily.explain_tomorrow.v1"


class Settings(BaseModel):
    exercise_for: tuple[str, ...] = ("deep", "development")
    max_block_min: int = 120  # told to the planner; the block planner enforces its own


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, default=str)


def _planning(state: State, d: Day, trigger: Stored, settings: Settings) -> AnalysisRequested:
    """Ask the day planner to read the code behind today's intentions.

    It reads only the graph revision: your regrouping doesn't discard a run in
    flight, because what it finds applies to whichever intentions still exist.
    """
    cands = live_candidates(d)
    data = {
        "said": [text for _, text in d.transcripts],
        "intentions": [
            {
                "id": c.candidate_id,
                "title": c.eff_title,
                "kind": c.eff_kind,
                "checks": list(c.user_checks if c.user_checks is not None else c.checks),
                **({"minutes": c.eff_est, "minutes_from": c.basis} if c.basis in ("yours", "stated") else {}),
                **({"context": c.eff_context, "context_is_yours": c.user_context_set} if c.eff_context else {}),
            }
            for c in cands
        ],
        "relations": [
            {"kind": r.kind, "source": r.source_id, "target": r.target_id, "why": r.why, "yours": r.origin == "you"}
            for r in effective_relations(d)
        ],
        "unrelated": sorted(list(p) for p in d.unrelated),
        # Where your code lives: the folders of the threads Threadline has seen.
        "roots": thread_roots(state),
        "rules": {"max_block_min": settings.max_block_min},
        # What you are trying to get better at: growth premiums go where they serve it.
        "growth_areas": growth_areas(state),
    }
    return AnalysisRequested(
        analyzer="day_planner",
        subject=str(trigger.id),
        workday=d.workday,
        input_json=_json(data),
        read_revisions=(("graph", d.graph_revision),),
    )


def _wants_planning(state: State, d: Day, *, reparsed: bool = False, asked: bool = False) -> bool:
    """A new parse always gets a run (one in flight read the old graph and will
    be set aside). Otherwise: when you ask, or when some intention hasn't been
    read for yet; and never while a run is already on its way."""
    if d.condition == "comparison" or d.accepted_plan_id or not live_candidates(d):
        return False
    if reparsed:
        return True
    if any(r.analyzer == "day_planner" and r.workday == d.workday for r in state.evidence.pending()):
        return False
    return asked or any(c.research is None for c in live_candidates(d))


class AnalysisRequests:
    name = "analysis_requests"
    version = "3"
    triggers = frozenset(
        {
            "intake.submitted",
            "graph.proposed",
            "grouping.set",
            "planning.requested",
            "checkpoint.opened",
            "reflection.answered",
        }
    )
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if isinstance(p, IntakeSubmitted):
            d = state.days[p.workday]
            if d.condition == "comparison":
                return ()
            data = {
                "transcript": p.transcript,
                "candidates": [
                    {"id": c.candidate_id, "title": c.eff_title, "kind": c.eff_kind, "context": c.eff_context}
                    for c in live_candidates(d)
                ],
                "unfinished": [
                    {"id": o.objective_id, "title": o.title, "kind": o.kind, "resume_note": o.resume_note}
                    for o in unfinished_before(state, p.workday)
                ],
                # Names a title may use: your repositories, from the threads Threadline has seen.
                "context": {"projects": known_projects(state)},
            }
            return (
                AnalysisRequested(
                    analyzer="intent_parser",
                    subject=p.submission_id,
                    workday=p.workday,
                    input_json=_json(data),
                    read_revisions=(("submissions", len(d.submissions)), ("grouping", d.grouping_revision)),
                ),
            )

        if isinstance(p, PlanningRequested):
            d = state.days.get(p.workday)
            if d is None or not _wants_planning(state, d, asked=True):
                return ()
            return (_planning(state, d, trigger, settings),)

        if isinstance(p, GraphProposed | GroupingSet):
            d = state.days[p.workday]
            req = state.evidence.requests.get(p.request_id) if isinstance(p, GraphProposed) else None
            reparsed = req is not None and req.analyzer == "intent_parser"
            planning = (_planning(state, d, trigger, settings),) if _wants_planning(state, d, reparsed=reparsed) else ()
            if isinstance(p, GraphProposed):
                if req is not None and req.analyzer == "day_planner":
                    # Its result landed. Intentions you added while it ran get a run of their own.
                    return planning
                if not reparsed:
                    return ()  # suggestions don't trigger more suggestions
            cands = live_candidates(d)
            linked = {ln.target_id for c in cands for ln in effective_links(d, c)}
            data = {
                "candidates": [
                    {
                        "id": c.candidate_id,
                        "title": c.eff_title,
                        "kind": c.eff_kind,
                        "checks": list(c.eff_checks),
                        "est_min": c.eff_est if c.basis != "default" else None,
                        "continues": [ln.target_id for ln in effective_links(d, c)],
                    }
                    for c in cands
                ],
                # Commitments first, then what has been put off longest: it is due a decision.
                "unmentioned_unfinished": [
                    {
                        "id": o.objective_id,
                        "title": o.title,
                        "resume_note": o.resume_note,
                        "est_min": o.est_min,
                        "deferred": o.deferrals,
                        "commitment": o.kind == "commitment",
                    }
                    for o in sorted(
                        unfinished_before(state, p.workday),
                        key=lambda o: (o.kind != "commitment", -o.deferrals),
                    )
                    if o.objective_id not in linked
                ],
            }
            return (
                AnalysisRequested(
                    analyzer="plan_proposer",
                    subject=str(trigger.id),
                    workday=p.workday,
                    input_json=_json(data),
                    read_revisions=(("graph", d.graph_revision), ("grouping", d.grouping_revision)),
                ),
                *planning,
            )

        if isinstance(p, CheckpointOpened):
            d = state.days[p.workday]
            b = d.block(p.block_id)
            run = d.runs.get(p.block_id)
            if b is None or b.kind not in settings.exercise_for:
                return ()
            data = {
                "block": b.title,
                "kind": b.kind,
                "lines": list(b.lines),
                "prompt_hashes": list(run.prompt_hashes) if run else [],
            }
            return (
                AnalysisRequested(
                    analyzer="block_exercise", subject=p.block_id, workday=p.workday, input_json=_json(data)
                ),
            )

        if isinstance(p, ReflectionAnswered) and p.question_id == MORNING_EXPLAIN and p.text:
            day0 = _date(p.scope)
            source = state.days.get(day0) if day0 else None
            prompt = source.answer(DAILY_EXPLAIN, p.scope) if source else None
            if source is None or prompt is None:
                return ()
            # Blind to condition: the input has no field for it.
            data = {"asked": prompt.text, "answer": p.text, "record": [list(r) for r in source.record]}
            return (
                AnalysisRequested(
                    analyzer="explain_back_grader",
                    subject=str(trigger.id),
                    workday=trigger.event.day,
                    input_json=_json(data),
                ),
            )
        return ()


def _date(value: str):
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
