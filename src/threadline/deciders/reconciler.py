"""Turns evidence into proposed changes, and guards what is yours.

A result is applied only while the revisions it read are current; otherwise it
is set aside (it stays in the log as evidence). Proposals never touch fields
you set: the day projection gives your corrections precedence, and links you
rejected stay rejected in every later proposal.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import cast

from pydantic import BaseModel

from threadline.contracts.decisions import (
    GraphProposed,
    PlannedBlock,
    ProposedCandidate,
    ProposedLink,
    ProposedRelation,
    ProposedResearch,
    ProposedSuggestion,
    ResultSetAside,
)
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.facts.user import CandidateKind, SuggestionAccepted
from threadline.contracts.identity import derived_id
from threadline.contracts.interpretations import DayPlanned, IntentParsed, PlanDrafted, RelationOut
from threadline.projections.day import Day, Relation, Request, pair
from threadline.projections.selectors import effective_relations, live_candidates, unfinished_before
from threadline.projections.state import State


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (text or "").lower())).strip()


def _reaches(edges: set[tuple[str, str]], start: str, goal: str) -> bool:
    """Whether following depends-on edges from ``start`` gets to ``goal``."""
    stack, seen = [start], set()
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(t for s, t in edges if s == node)
    return False


def _short(items: tuple[str, ...], limit: int, width: int = 160) -> tuple[str, ...]:
    out: list[str] = []
    for item in items:
        text = " ".join(item.split())[:width]
        if text and text.casefold() not in {o.casefold() for o in out}:
            out.append(text)
    return tuple(out[:limit])


def _relations(
    d: Day,
    proposed: tuple[RelationOut, ...],
    ids: dict[str, str],
    transcript: str,
    standing: list[Relation],
    limit: int,
) -> tuple[ProposedRelation, ...]:
    """Relations between today's intentions. An inferred relation is kept as a
    proposal you can reject; one that claims your words must quote them.
    ``standing`` is what the new ones join: no duplicates of it, and no cycles
    with the ones among it that are in effect."""
    in_effect = {(r.kind, r.source_id, r.target_id) for r in effective_relations(d)}
    seen = {(r.kind, r.source_id, r.target_id) for r in standing}
    depends = {(a, b) for kind, a, b in seen & in_effect if kind == "depends_on"}
    out = []
    for rel in proposed[:limit]:
        a, b = ids.get(rel.source), ids.get(rel.target)
        if a is None or b is None or a == b or pair(a, b) in d.unrelated or (rel.kind, a, b) in seen:
            continue
        if rel.kind == "depends_on":
            if _reaches(depends, b, a):
                continue  # would make a cycle
            depends.add((a, b))
        stated = len(_norm(rel.evidence)) >= 3 and _norm(rel.evidence) in transcript
        seen.add((rel.kind, a, b))
        out.append(
            ProposedRelation(
                kind=rel.kind,
                source_id=a,
                target_id=b,
                why=rel.why,
                evidence=rel.evidence if stated else "",
                basis="stated" if stated else "inferred",
            )
        )
    return tuple(out)


class Settings(BaseModel):
    max_suggestions: int = 6
    max_relations: int = 8
    max_planned_relations: int = 12
    max_minutes: int = 600  # one intention, as the planner sized it


class Reconciler:
    name = "reconciler"
    version = "4"
    triggers = frozenset({"intent.parsed", "plan.drafted", "day.planned", "suggestion.accepted"})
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
        current = {"submissions": len(d.submissions), "graph": d.graph_revision, "grouping": d.grouping_revision}
        stale = [k for k, v in read.items() if current.get(k) != v]
        # You regrouped while this parse ran. Your grouping stands: the parse may
        # still add new intentions, but never update or remove what you grouped.
        regrouped = stale == ["grouping"] and isinstance(p, IntentParsed)
        if stale and not regrouped:
            return (ResultSetAside(request_id=req.request_id, reason=f"{', '.join(stale)} changed since the request"),)
        targets = {o.objective_id for o in unfinished_before(state, req.workday)}

        if isinstance(p, IntentParsed):
            transcript = _norm(json.loads(req.input_json).get("transcript", ""))
            out = []
            ids: dict[str, str] = {cid: cid for cid in d.candidates}  # parser refs and known IDs -> candidate IDs
            labels = {c.eff_context.casefold(): c.eff_context for c in d.candidates.values() if c.eff_context}
            for op in p.intentions:
                if regrouped and op.op != "add":
                    continue
                if op.op == "add":
                    cid = str(derived_id("candidate", req.request_id, op.ref))
                elif op.ref in d.candidates:
                    cid = op.ref
                else:
                    continue  # an update to something that doesn't exist
                ids[op.ref] = cid
                context = " ".join((op.context or "").split())[:60] or None
                if context:  # one spelling per context
                    context = labels.setdefault(context.casefold(), context)
                # A link needs evidence: words that appear in what you said.
                links = tuple(
                    ProposedLink(target_id=ln.target_id, why=ln.why, evidence=ln.evidence)
                    for ln in op.links
                    if ln.target_id in targets and len(_norm(ln.evidence)) >= 3 and _norm(ln.evidence) in transcript
                )
                hedge = op.hedge if op.kind == "optional" and op.hedge and _norm(op.hedge) in transcript else None
                out.append(
                    ProposedCandidate(
                        candidate_id=cid,
                        op=op.op,
                        title=op.title,
                        # Optional needs a hedge in your words; otherwise it's a plain intention.
                        kind="intention" if op.kind == "optional" and hedge is None else op.kind,
                        hedge=hedge,
                        checks=tuple(c.strip() for c in op.checks if c.strip()),
                        quote=op.quote,
                        est_min=op.est_min,
                        est_basis="stated" if op.est_min else None,
                        links=links,
                        context=context,
                    )
                )
            # Kept alongside what already stands, the earlier proposals included.
            relations = _relations(d, p.relations, ids, transcript, list(d.relations), settings.max_relations)
            return (
                GraphProposed(
                    workday=req.workday,
                    request_id=req.request_id,
                    candidates=tuple(out),
                    relations=relations,
                    needs_review=p.needs_review,
                    review_note=p.review_note,
                    basic=p.basic,
                ),
            )

        if isinstance(p, DayPlanned):
            return self._planned(d, req, p, settings)

        if isinstance(p, PlanDrafted):
            out = []
            for i, g in enumerate(p.suggestions[: settings.max_suggestions]):
                if g.candidate_id is not None and (
                    g.candidate_id not in d.candidates or not d.candidates[g.candidate_id].live
                ):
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

    def _planned(self, d: Day, req: Request, p: DayPlanned, settings: Settings) -> Sequence[Payload]:
        """What the planner found by reading your code, as proposals.

        Research attaches to intentions that still exist. Its blocks are made
        whole (every live intention exactly once, distinct titles) so the day
        projection can adopt them; your own contexts, checks, estimates and
        relations keep precedence there. After you have accepted the plan, only
        the research is applied: the plan itself is no longer its to change.
        """
        if p.basic or not p.intentions:
            return ()  # nothing was read; the proposal from your words stands
        asked = json.loads(req.input_json)
        asked_ids = {str(c.get("id")) for c in asked.get("intentions", [])}
        live = {c.candidate_id: c for c in live_candidates(d)}
        # An entry it calls a fragment or a duplicate is proposed for removal, with the reason
        # in the note. Never one you touched, never after you accepted, never more than a third.
        fragments = {
            r.id: " ".join(r.minutes_why.split())[:160]
            for r in p.intentions
            if r.leave_out and r.id in live and not live[r.id].yours
        }
        if d.accepted_plan_id or len(fragments) > max(1, len(live) // 3):
            fragments = {}
        left_out = [f"Left out “{live[i].eff_title}”: {why or 'not separate work'}" for i, why in fragments.items()]
        changed = [ProposedCandidate(candidate_id=i, op="remove") for i in fragments]
        live = {i: c for i, c in live.items() if i not in fragments}
        research: dict[str, ProposedResearch] = {}
        renamed: list[ProposedCandidate] = changed
        for r in p.intentions:
            if r.id not in live or r.id in research:
                continue
            c = live[r.id]
            title = " ".join((r.title or "").split())[:90]
            if title and title != c.title and not c.user_title:  # a title you wrote is never proposed over
                renamed.append(ProposedCandidate(candidate_id=r.id, op="update", title=title))
            mine = {x.casefold() for x in (c.user_checks if c.user_checks is not None else c.checks)}
            research[r.id] = ProposedResearch(
                candidate_id=r.id,
                label=" ".join(r.label.split())[:48],
                project=" ".join((r.project or "").split())[:60] or None,
                involves=_short(r.involves, 4),
                checks=tuple(x for x in _short(r.done_when, 3) if x.casefold() not in mine),
                est_min=min(settings.max_minutes, max(5, round(r.minutes / 5) * 5)) if r.minutes > 0 else None,
                est_why=" ".join(r.minutes_why.split())[:240],
                looked_at=_short(r.looked_at, 5, 200),
                confidence=r.confidence,
                thinking=r.thinking,
                develops=r.develops,
                growth_minutes=max(0, min(90, round(r.growth_minutes / 5) * 5)),
                growth_why=" ".join((r.growth_why or "").split())[:120] or None,
            )
        # An intention it was asked about and skipped is marked as looked for, so it isn't asked about forever.
        found = (
            *research.values(),
            *(ProposedResearch(candidate_id=i) for i in live if i in asked_ids - set(research)),
        )
        if d.accepted_plan_id:
            return (GraphProposed(workday=req.workday, request_id=req.request_id, research=found),)

        planned: list[PlannedBlock] = []
        placed: set[str] = set()
        titles: set[str] = set()
        for b in p.blocks:
            ids = tuple(dict.fromkeys(i for i in b.intentions if i in live and i not in placed))
            if not ids:
                continue
            placed.update(ids)
            title = " ".join(b.title.split())[:60] or live[ids[0]].eff_title
            n = 2
            while title.casefold() in titles:  # a title names one block: it becomes the context's name
                title = f"{title.rsplit(' · ', 1)[0]} · {n}"
                n += 1
            titles.add(title.casefold())
            planned.append(PlannedBlock(title=title, candidate_ids=ids, why=" ".join(b.why.split())[:200]))
        if planned:
            planned += [
                PlannedBlock(title=c.eff_title, candidate_ids=(cid,)) for cid, c in live.items() if cid not in placed
            ]
        said = _norm(" ".join(asked.get("said", [])))
        # With blocks, the planner's relations replace earlier inferred ones; yours and the ones you stated stand.
        standing = (
            [r for r in d.relations if r.origin == "you" or r.basis == "stated"] if planned else list(d.relations)
        )
        relations = _relations(d, p.relations, {i: i for i in live}, said, standing, settings.max_planned_relations)
        return (
            GraphProposed(
                workday=req.workday,
                request_id=req.request_id,
                candidates=tuple(renamed),
                research=found,
                relations=relations,
                planned=tuple(planned),
                plan_note=" ".join([*([" ".join(p.note.split())[:300]] if p.note else []), *left_out]) or None,
            ),
        )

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
            est_basis="stated",
            links=(ProposedLink(target_id=o.objective_id, why="you accepted carrying it forward"),),
        )
        return (GraphProposed(workday=p.workday, request_id=p.suggestion_id, candidates=(c,)),)
