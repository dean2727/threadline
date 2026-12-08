"""Views computed from state, never stored. Pure."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from threadline.projections.day import Candidate, Day, Objective, Relation, pair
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


def effective_relations(d: Day) -> list[Relation]:
    """Relations between live intentions, minus pairs you said are unrelated.
    Yours come last and replace a proposal for the same pair."""
    live = {c.candidate_id for c in live_candidates(d)}
    mine = {pair(r.source_id, r.target_id) for r in d.relations if r.origin == "you"}
    out = []
    for r in d.relations:
        key = pair(r.source_id, r.target_id)
        if r.source_id not in live or r.target_id not in live:
            continue
        if r.origin != "you" and (key in d.unrelated or key in mine):
            continue
        out.append(r)
    return out


def contexts(d: Day) -> list[tuple[str | None, tuple[str, ...]]]:
    """Today's intentions grouped by shared intellectual context, in order.

    Two intentions share a context when they carry the same context name, or
    one informs the other. Once the day planner has proposed blocks, its blocks
    say what shares a context, so only a relation you added yourself still
    merges two of them. Returns (name, member IDs); an intention on its own is a
    group of one with no name.
    """
    cands = live_candidates(d)
    parent = {c.candidate_id: c.candidate_id for c in cands}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_label: dict[str, str] = {}
    for c in cands:
        label = (c.eff_context or "").strip().casefold()
        if label:
            if label in by_label:
                parent[find(c.candidate_id)] = find(by_label[label])
            else:
                by_label[label] = c.candidate_id
    for r in effective_relations(d):
        if r.kind == "informs" and (r.origin == "you" or not d.planned):
            parent[find(r.source_id)] = find(r.target_id)
    groups: dict[str, list[Candidate]] = {}
    for c in cands:
        groups.setdefault(find(c.candidate_id), []).append(c)
    out = []
    for members in groups.values():
        names = [c.eff_context for c in members if c.eff_context]
        name = max(names, key=names.count) if names and len(members) > 1 else None
        out.append((name, tuple(c.candidate_id for c in members)))
    return out


def planned_why(d: Day, candidate_id: str) -> str:
    """The planner's reason for the block this intention was proposed in."""
    return next((b.why for b in d.planned if candidate_id in b.candidate_ids), "")


def thread_roots(state: State, limit: int = 30) -> list[str]:
    """Folders of the threads Threadline has seen, most recent first."""
    seen: dict[str, None] = {}
    for th in sorted(state.threads.values(), key=lambda t: t.last_at, reverse=True):
        if th.root and th.root not in seen:
            seen[th.root] = None
    return list(seen)[:limit]


def growth_minutes(d: Day, candidate_id: str) -> int:
    return sum(
        g.minutes
        for g in d.suggestions.values()
        if g.status == "accepted" and g.kind == "growth" and g.candidate_id == candidate_id
    )


def thread_label(state: State, thread_id: str) -> str:
    t = state.threads.get(thread_id)
    return t.label if t else thread_id


def known_projects(state: State, limit: int = 40) -> list[str]:
    """Repository names from the threads Threadline has seen, most recent first.
    A title may use one of these; it may not invent a name."""
    seen: dict[str, object] = {}
    for th in sorted(state.threads.values(), key=lambda t: t.last_at, reverse=True):
        name = th.root.rstrip("/").rsplit("/", 1)[-1]
        if name and not name.startswith((".", "scratch-")) and name not in seen:
            seen[name] = None
    return list(seen)[:limit]
