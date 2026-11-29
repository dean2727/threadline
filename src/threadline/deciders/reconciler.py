"""Turns evidence into proposed changes, and guards what is yours.

A result is applied only while the revisions it read are current; otherwise it
is set aside (it stays in the log as evidence). Proposals never touch fields
you set: the day projection gives your corrections precedence, and links you
rejected stay rejected in every later proposal.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from pydantic import BaseModel

from threadline.contracts.decisions import (
    GraphProposed,
    ProposedCandidate,
    ProposedLink,
    ProposedSuggestion,
    ResultSetAside,
)
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.facts.user import CandidateKind, SuggestionAccepted
from threadline.contracts.identity import derived_id
from threadline.contracts.interpretations import IntentParsed, PlanDrafted
from threadline.projections.selectors import unfinished_before
from threadline.projections.state import State


class Settings(BaseModel):
    max_suggestions: int = 6


class Reconciler:
    name = "reconciler"
    version = "1"
    triggers = frozenset({"intent.parsed", "plan.drafted", "suggestion.accepted"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if isinstance(p, SuggestionAccepted):
            return self._carryover(state, p)
        req = state.evidence.requests.get(getattr(p, "request_id", ""))
        if req is None:
            return ()
        d = state.days.get(req.workday)
        if d is None:
            return ()
        read = dict(req.read_revisions)
        current = {"submissions": len(d.submissions), "graph": d.graph_revision}
        stale = [k for k, v in read.items() if current.get(k) != v]
        if stale:
            return (ResultSetAside(request_id=req.request_id, reason=f"{', '.join(stale)} changed since the request"),)
        targets = {o.objective_id for o in unfinished_before(state, req.workday)}

        if isinstance(p, IntentParsed):
            out = []
            for op in p.ops:
                if op.op == "add":
                    cid = str(derived_id("candidate", req.request_id, op.ref))
                elif op.ref in d.candidates:
                    cid = op.ref
                else:
                    continue  # an update to something that doesn't exist
                links = tuple(
                    ProposedLink(target_id=ln.target_id, why=ln.why) for ln in op.links if ln.target_id in targets
                )
                out.append(
                    ProposedCandidate(
                        candidate_id=cid, op=op.op, title=op.title, kind=op.kind, est_min=op.est_min, links=links
                    )
                )
            return (GraphProposed(workday=req.workday, request_id=req.request_id, candidates=tuple(out)),)

        if isinstance(p, PlanDrafted):
            out = []
            for i, g in enumerate(p.suggestions[: settings.max_suggestions]):
                if g.candidate_id is not None and g.candidate_id not in d.candidates:
                    continue
                if g.kind == "carryover" and g.target_id not in targets:
                    continue
                out.append(
                    ProposedSuggestion(
                        suggestion_id=str(derived_id("suggestion", req.request_id, i)),
                        kind=g.kind,
                        candidate_id=g.candidate_id,
                        target_id=g.target_id,
                        text=g.text,
                        why=g.why,
                        minutes=max(0, g.minutes),
                    )
                )
            return (GraphProposed(workday=req.workday, request_id=req.request_id, suggestions=tuple(out)),)
        return ()

    def _carryover(self, state: State, p: SuggestionAccepted) -> Sequence[Payload]:
        """Accepting "also continue X" adds X as an intention linked to it."""
        d = state.days.get(p.workday)
        g = d.suggestions.get(p.suggestion_id) if d else None
        o = state.objectives.get(g.target_id) if g and g.kind == "carryover" and g.target_id else None
        if d is None or g is None or o is None:
            return ()
        cid = str(derived_id("candidate", p.suggestion_id))
        c = ProposedCandidate(
            candidate_id=cid,
            op="add",
            title=o.title,
            kind=cast(CandidateKind, o.kind),
            est_min=o.est_min,
            links=(ProposedLink(target_id=o.objective_id, why="carried from earlier"),),
        )
        return (GraphProposed(workday=p.workday, request_id=p.suggestion_id, candidates=(c,)),)
