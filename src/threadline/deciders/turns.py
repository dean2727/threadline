"""Slice 2: every agent turn is read, and the reading becomes the queue.

``TurnRequests`` asks for a reading when a live turn ends; an older reading
of the same session still waiting is set aside, since the new one supersedes
it. ``TurnReconciler`` turns a reading into decisions: the session's
assessment, work discovered under your intentions, and proposed changes to
them.

Objectives belong to you. Discovered work is added under an intention and
never changes it. A change to an intention's scope, what done means, or its
estimate is a proposal that waits for you, and so is discovered work that
grows an intention past half its estimate again (the 50% rule).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence

from pydantic import BaseModel

from threadline.contracts.decisions import (
    AnalysisRequested,
    ChangeProposed,
    ResultSetAside,
    TurnAssessed,
    WorkDiscovered,
)
from threadline.contracts.envelope import Arrival, Payload, Stored
from threadline.contracts.facts.agent import TurnEnded
from threadline.contracts.identity import derived_id
from threadline.contracts.interpretations import TurnRead
from threadline.projections.labels import growth_areas
from threadline.projections.selectors import live_candidates, thread_label, worth_values
from threadline.projections.state import State


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (text or "").lower())).strip()


def _clip(text: str | None, width: int) -> str:
    return " ".join((text or "").split())[:width]


# Readings before v2 had only "needs"; this is the demand each implied.
DEMAND_OF = {
    "nothing": "none",
    "confirm": "approve",
    "review": "review",
    "judgment": "tradeoff",
    "learn": "understand_first",
    "external": "external",
}
# Demands where the person's own view matters: never rubber-stamped, and
# where growth mode is worth proposing.
OWN = frozenset({"position", "tradeoff", "gap", "understand_first"})


class Settings(BaseModel):
    max_found: int = 5  # per turn
    max_changes: int = 3
    max_minutes: int = 240
    growth_threshold: float = 0.5  # discovered work past this share of an estimate needs your consent


class TurnRequests:
    name = "turn_requests"
    version = "1"
    triggers = frozenset({"agent.turn_ended"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        sid = trigger.event.session_id
        if not isinstance(p, TurnEnded) or sid is None or trigger.arrival is Arrival.HISTORICAL:
            return ()
        if not p.message_hash:
            return ()
        workday = trigger.event.day
        d = state.days.get(workday)
        if d is not None and d.condition == "comparison":
            return ()
        s = state.sessions.get(sid)
        if s is None:
            return ()
        prior = state.work.assessments.get(sid)
        cands = live_candidates(d) if d is not None else []
        intentions = [
            {
                "id": c.candidate_id,
                "title": c.eff_title,
                "done_when": list(c.eff_checks),
                "minutes": c.eff_est,
                "context": c.eff_context,
            }
            for c in cands
        ]
        contexts = {c.eff_context for c in cands if c.eff_context}
        contexts |= {a.p.context for a in state.work.assessments.values() if a.workday == workday and a.p.context}
        data = {
            "thread": thread_label(state, s.thread_id),
            "thread_id": s.thread_id,
            "root": p.workspace.root,
            "turn_at": trigger.occurred_at.isoformat(),
            "background_tasks": p.background_tasks,
            "summary": prior.p.summary if prior is not None else None,
            "history": [{"demand": dm, "ask": ask} for dm, ask in state.work.history.get(sid, ())],
            "intentions": intentions,
            "contexts": sorted(contexts),
            "growth_areas": growth_areas(state),
            "prompt_hash": s.last_prompt_hash if s.last_prompt_id == p.prompt_id else None,
            "reply_hash": p.message_hash,
        }
        older = [
            ResultSetAside(request_id=r.request_id, reason="a newer turn of this session supersedes it")
            for r in state.evidence.pending()
            if r.analyzer == "turn_reader" and r.subject == sid
        ]
        return (
            *older,
            AnalysisRequested(
                analyzer="turn_reader",
                subject=sid,
                workday=workday,
                input_json=json.dumps(data, sort_keys=True),
                read_revisions=(("turns", s.turns),),
            ),
        )


class TurnReconciler:
    name = "turn_reconciler"
    version = "1"
    triggers = frozenset({"turn.read"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        if not isinstance(p, TurnRead):
            return ()
        req = state.evidence.requests.get(p.request_id)
        if req is None or req.status != "done":
            return ()
        s = state.sessions.get(p.session_id)
        read = dict(req.read_revisions)
        if s is None or s.turns != read.get("turns"):
            return (ResultSetAside(request_id=req.request_id, reason="the session has a newer turn"),)
        data = json.loads(req.input_json)
        d = state.days.get(req.workday)
        live = {c.candidate_id: c for c in live_candidates(d)} if d is not None else {}
        r = p.reading
        cap = settings.max_minutes

        def minutes(m: int | None, low: int = 1) -> int:
            return max(low, min(cap, int(m or 0)))

        worth = worth_values(state)  # your labels can raise the bar
        demand = r.demand or DEMAND_OF.get(r.needs, "review")
        growth = r.value in worth and demand in OWN
        art = tuple(_clip(x, 120) for x in r.artifacts[:5] if x.strip())
        out: list[Payload] = [
            TurnAssessed(
                workday=req.workday,
                session_id=p.session_id,
                thread_id=data.get("thread_id") or s.thread_id,
                request_id=req.request_id,
                turn_at=data.get("turn_at") or trigger.occurred_at,
                needs=r.needs,
                ask=_clip(r.ask, 140),
                minutes=minutes(r.minutes),
                effort=r.effort,
                faculties=tuple(_clip(f, 40) for f in r.faculties[:3] if f.strip()),
                urgency=r.urgency,
                agent_waiting=r.agent_waiting,
                summary=_clip(r.summary, 400),
                serves=r.serves if r.serves in live else None,
                value=r.value,
                question=_clip(r.question, 240) or None if r.value in worth else None,
                knowledge=_clip(r.knowledge, 240) or None,
                mode="growth" if growth else "efficient",
                demand=demand,
                consequential=r.consequential,
                context=_clip(r.context, 60) or None,
                artifacts=art,
                agent_minutes=max(0, min(240, r.agent_minutes)) if r.agent_minutes is not None else None,
            )
        ]

        # Discovered work: new, under an intention that exists, and not a repeat.
        known = {_norm(c.eff_title) for c in live.values()}
        known |= {_norm(i.title) for i in state.work.items.values() if i.workday == req.workday}
        known.add(_norm(r.ask))
        added: dict[str, int] = {}
        for n, f in enumerate(r.found[: settings.max_found]):
            title = _clip(f.title, 90)
            if not title or _norm(title) in known:
                continue
            known.add(_norm(title))
            under = f.under if f.under in live else None
            m = minutes(f.minutes)
            out.append(
                WorkDiscovered(
                    workday=req.workday,
                    item_id=str(derived_id("work", req.request_id, n)),
                    title=title,
                    kind=f.kind,
                    minutes=m,
                    why=_clip(f.why, 160),
                    under=under,
                    thread_id=data.get("thread_id") or s.thread_id,
                    session_id=p.session_id,
                    demand=f.demand,
                )
            )
            if under:
                added[under] = added.get(under, 0) + m

        proposals = [x for x in state.work.proposals.values() if x.workday == req.workday]
        pending = {(x.candidate_id, x.field, _norm(x.proposed)) for x in proposals if x.status == "proposed"}

        def propose(n: int, cid: str, field: str, text: str, mins: int | None, why: str) -> None:
            if (cid, field, _norm(text)) in pending:
                return
            pending.add((cid, field, _norm(text)))
            out.append(
                ChangeProposed(
                    workday=req.workday,
                    proposal_id=str(derived_id("change", req.request_id, n)),
                    candidate_id=cid,
                    field=field,  # type: ignore[arg-type]
                    proposed=text,
                    minutes=mins,
                    why=why,
                    thread_id=data.get("thread_id") or s.thread_id,
                )
            )

        for n, c in enumerate(r.changes[: settings.max_changes]):
            if c.intention_id not in live:
                continue
            if c.field == "estimate" and not c.minutes:
                continue
            text = _clip(c.proposed, 200)
            if text:
                propose(
                    n,
                    c.intention_id,
                    c.field,
                    text,
                    minutes(c.minutes, 5) if c.field == "estimate" else None,
                    _clip(c.why, 160),
                )

        # The 50% rule: discovered work that grows an intention past half its
        # estimate is a change to it, so it becomes a proposal too.
        for cid, extra in added.items():
            c = live[cid]
            found = sum(i.minutes for i in state.work.items.values() if i.under == cid and i.status == "open") + extra
            if found <= c.eff_est * settings.growth_threshold:
                continue
            total = c.eff_est + found
            if any(x.candidate_id == cid and x.field == "estimate" and x.status == "proposed" for x in proposals):
                continue
            if any(
                x.candidate_id == cid
                and x.field == "estimate"
                and x.status == "dismissed"
                and (x.minutes or 0) >= total
                for x in proposals
            ):
                continue
            propose(
                100,
                cid,
                "estimate",
                f"Allow {total} min: agents found {found} min of work beyond the {c.eff_est} planned",
                total,
                "discovered work passed half the estimate",
            )
        return tuple(out)
