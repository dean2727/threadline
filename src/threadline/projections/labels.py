"""Slice 5: what you've told Threadline about its judgments, and about you.

Your labels on its rankings (was a turn worth reasoning through?) and on its
judges (was a grade fair?) are what the rankings and judges are scored
against, and what calibration learns from. Your profile holds only what you
accepted from a proposal.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING

from threadline.contracts.decisions import OpportunityAssessed, ProfileProposed, PromptPolicyEvaluated, TurnAssessed
from threadline.contracts.envelope import Stored
from threadline.contracts.facts import user as u
from threadline.domain.immutable import FrozenMap

if TYPE_CHECKING:
    from threadline.projections.state import State

CAP = 600


@dataclass(frozen=True, slots=True)
class Labels:
    # request ID -> (the value the reading ranked, your label)
    opportunity: FrozenMap[str, tuple[str, bool]] = FrozenMap()
    # "request ID#n" -> fair or not
    judgments: FrozenMap[str, bool] = FrozenMap()
    # proposal ID -> (proposal, "proposed" | "accepted" | "dismissed")
    profile: FrozenMap[str, tuple[ProfileProposed, str]] = FrozenMap()
    # (day, faculty) each time a reading worth reasoning through named one
    exercised: tuple[tuple[date, str], ...] = ()
    # request ID -> value, for every reading, so a later label finds its ranking
    ranked: FrozenMap[str, str] = FrozenMap()
    # per day: prompts held, switches you made anyway, prompts in growth mode
    holds: FrozenMap[date, tuple[int, int, int]] = FrozenMap()


def reduce(state: State, s: Stored) -> State:
    p = s.payload
    lb = state.labels
    if isinstance(p, TurnAssessed):
        ranked = lb.ranked.set(p.request_id, p.value)
        ex = lb.exercised
        # Readings before v2 named faculties freely; later ones leave it to the opportunity reader.
        if p.value in ("medium", "high") and p.demand is None:
            ex = (*ex, *((p.workday, f.strip().lower()) for f in p.faculties if f.strip()))[-CAP:]
        lb = replace(lb, ranked=ranked, exercised=ex)
    elif isinstance(p, OpportunityAssessed):
        if p.value not in ("medium", "high") or not p.faculty:
            return state
        lb = replace(lb, exercised=(*lb.exercised, (p.workday, p.faculty))[-CAP:])
    elif isinstance(p, u.OpportunityRated):
        value = lb.ranked.get(p.request_id)
        if value is None:
            return state
        lb = replace(lb, opportunity=lb.opportunity.set(p.request_id, (value, p.worth)))
    elif isinstance(p, u.JudgmentRated):
        lb = replace(lb, judgments=lb.judgments.set(f"{p.request_id}#{p.n}", p.agree))
    elif isinstance(p, ProfileProposed):
        if p.proposal_id in lb.profile:
            return state
        lb = replace(lb, profile=lb.profile.set(p.proposal_id, (p, "proposed")))
    elif isinstance(p, u.ProfileAccepted | u.ProfileDismissed):
        found = lb.profile.get(p.proposal_id)
        if found is None:
            return state
        status = "accepted" if isinstance(p, u.ProfileAccepted) else "dismissed"
        lb = replace(lb, profile=lb.profile.set(p.proposal_id, (found[0], status)))
    elif isinstance(p, PromptPolicyEvaluated):
        h, sw, g = lb.holds.get(p.workday, (0, 0, 0))
        h += p.action == "block"
        sw += p.confirmed_switch
        g += p.growth in ("on", "continue", "fast")
        lb = replace(lb, holds=lb.holds.set(p.workday, (h, sw, g)))
    else:
        return state
    return replace(state, labels=lb)


def growth_areas(state: State) -> list[str]:
    """What you are deliberately getting better at: areas you accepted, and
    the focus you named in your latest weekly reflection."""
    areas = [p.area for p, status in state.labels.profile.values() if status == "accepted" and p.kind == "growth_area"]
    focus = [
        a
        for d in sorted(state.days.values(), key=lambda d: d.workday, reverse=True)
        for a in d.answers.values()
        if a.question_id == "weekly.focus.v1" and a.text and not a.skipped
    ]
    if focus:
        text = " ".join(focus[0].text.split())[:80]  # type: ignore[union-attr]
        if text and text.lower() not in {x.lower() for x in areas}:
            areas.append(text)
    return areas
