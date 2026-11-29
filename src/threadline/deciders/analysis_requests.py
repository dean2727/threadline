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
from threadline.contracts.facts.user import CheckpointOpened, IntakeSubmitted, ReflectionAnswered
from threadline.projections.selectors import effective_links, live_candidates, unfinished_before
from threadline.projections.state import State

MORNING_EXPLAIN = "morning.explain_back.v1"
DAILY_EXPLAIN = "daily.explain_tomorrow.v1"


class Settings(BaseModel):
    exercise_for: tuple[str, ...] = ("deep", "development")


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, default=str)


class AnalysisRequests:
    name = "analysis_requests"
    version = "1"
    triggers = frozenset({"intake.submitted", "graph.proposed", "checkpoint.opened", "reflection.answered"})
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
                    {"id": c.candidate_id, "title": c.eff_title, "kind": c.eff_kind} for c in live_candidates(d)
                ],
                "unfinished": [
                    {"id": o.objective_id, "title": o.title, "kind": o.kind, "resume_note": o.resume_note}
                    for o in unfinished_before(state, p.workday)
                ],
            }
            return (
                AnalysisRequested(
                    analyzer="intent_parser",
                    subject=p.submission_id,
                    workday=p.workday,
                    input_json=_json(data),
                    read_revisions=(("submissions", len(d.submissions)),),
                ),
            )

        if isinstance(p, GraphProposed):
            req = state.evidence.requests.get(p.request_id)
            if req is None or req.analyzer != "intent_parser":
                return ()  # suggestions don't trigger more suggestions
            d = state.days[p.workday]
            cands = live_candidates(d)
            linked = {ln.target_id for c in cands for ln in effective_links(d, c)}
            data = {
                "candidates": [
                    {
                        "id": c.candidate_id,
                        "title": c.eff_title,
                        "kind": c.eff_kind,
                        "est_min": c.eff_est,
                        "continues": [ln.target_id for ln in effective_links(d, c)],
                    }
                    for c in cands
                ],
                "unmentioned_unfinished": [
                    {"id": o.objective_id, "title": o.title, "resume_note": o.resume_note, "est_min": o.est_min}
                    for o in unfinished_before(state, p.workday)
                    if o.objective_id not in linked
                ],
            }
            return (
                AnalysisRequested(
                    analyzer="plan_proposer",
                    subject=p.request_id,
                    workday=p.workday,
                    input_json=_json(data),
                    read_revisions=(("graph", d.graph_revision),),
                ),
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
