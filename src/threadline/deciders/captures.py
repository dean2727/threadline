"""Slice 3: something you park can be a commitment.

``CaptureRequests`` asks for a reading of each capture. ``CaptureReconciler``
turns a reading that found a commitment into a proposal; it joins the day
only when you confirm it, with any fields you corrected.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, datetime, time

from threadline.contracts.decisions import AnalysisRequested, CommitmentProposed
from threadline.contracts.envelope import Arrival, Payload, Stored
from threadline.contracts.facts.user import CaptureAdded
from threadline.contracts.interpretations import CaptureRead
from threadline.deciders.rules import DayRules
from threadline.projections.selectors import live_candidates
from threadline.projections.state import State


def deadline(text: str | None, workday: date, rules: DayRules) -> datetime | None:
    """'HH:MM' on the workday, or 'YYYY-MM-DD HH:MM', in your time zone."""
    if not text:
        return None
    text = text.strip()
    try:
        if len(text) <= 5:
            h, m = (int(x) for x in text.split(":"))
            return datetime.combine(workday, time(h, m), tzinfo=rules.zone())
        return datetime.strptime(text[:16], "%Y-%m-%d %H:%M").replace(tzinfo=rules.zone())
    except ValueError:
        return None


class CaptureRequests:
    name = "capture_requests"
    version = "1"
    triggers = frozenset({"capture.added"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, CaptureAdded) or trigger.arrival is Arrival.HISTORICAL or not p.text.strip():
            return ()
        d = state.days.get(p.workday)
        if d is not None and d.condition == "comparison":
            return ()
        data = {
            "text": p.text,
            "now": trigger.recorded_at.astimezone(settings.zone()).strftime("%Y-%m-%d %H:%M (%A)"),
            "intentions": [c.eff_title for c in live_candidates(d)] if d is not None else [],
        }
        return (
            AnalysisRequested(
                analyzer="capture_reader",
                subject=str(trigger.id),
                workday=p.workday,
                input_json=json.dumps(data, sort_keys=True),
            ),
        )


class CaptureReconciler:
    name = "capture_reconciler"
    version = "1"
    triggers = frozenset({"capture.read"})
    reacts_to_late = True

    def __init__(self, rules: DayRules) -> None:
        self.rules = rules

    def settings(self) -> DayRules:
        return self.rules

    def decide(self, state: State, trigger: Stored, settings: DayRules) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, CaptureRead) or not p.reading.commitment:
            return ()
        req = state.evidence.requests.get(p.request_id)
        if req is None or req.status != "done":
            return ()
        d = state.days.get(req.workday)
        if d is not None and req.request_id in d.commitments:
            return ()
        r = p.reading
        text = json.loads(req.input_json).get("text", "")
        return (
            CommitmentProposed(
                workday=req.workday,
                proposal_id=req.request_id,
                capture=text,
                title=" ".join((r.title or text).split())[:90],
                owed_to=(r.owed_to or None) and r.owed_to.strip()[:40],
                deadline=deadline(r.deadline, req.workday, settings),
                minutes=max(5, min(240, r.minutes or 30)),
            ),
        )
