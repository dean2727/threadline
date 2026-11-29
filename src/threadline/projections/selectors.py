"""Views computed from state, never stored. Pure."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from threadline.projections.day import Candidate, Day, Objective
from threadline.projections.state import State

WAITING_WINDOW = timedelta(hours=12)


def waiting_threads(state: State, now: datetime | None) -> tuple[str, ...]:
    """Threads whose agent finished a turn after your last prompt there."""
    if now is None:
        return ()
    out: dict[str, datetime] = {}
    for s in state.sessions.values():
        if s.ended_at or s.last_turn_at is None or now - s.last_turn_at > WAITING_WINDOW:
            continue
        if s.last_prompt_at is None or s.last_turn_at > s.last_prompt_at:
            out[s.thread_id] = max(out.get(s.thread_id, s.last_turn_at), s.last_turn_at)
    return tuple(sorted(out, key=lambda t: out[t]))


def unfinished_before(state: State, workday: date) -> list[Objective]:
    return sorted(
        (o for o in state.objectives.values() if o.status == "open" and o.created_on < workday),
        key=lambda o: (o.created_on, o.objective_id),
    )


def live_candidates(d: Day) -> list[Candidate]:
    return [d.candidates[c] for c in d.order if d.candidates[c].live]


def effective_links(d: Day, c: Candidate) -> list:
    return [ln for ln in c.links if (c.candidate_id, ln.target_id) not in d.rejected_links]


def growth_minutes(d: Day, candidate_id: str) -> int:
    return sum(
        g.minutes
        for g in d.suggestions.values()
        if g.status == "accepted" and g.kind == "growth" and g.candidate_id == candidate_id
    )


def thread_label(state: State, thread_id: str) -> str:
    t = state.threads.get(thread_id)
    return t.label if t else thread_id
