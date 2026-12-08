"""Views computed from state, never stored. Pure."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from threadline.projections.day import Candidate, Day, Objective, Relation, pair
from threadline.projections.state import State
from threadline.projections.threads import Session
from threadline.projections.work import Assessment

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
    """The growth premium: extra minutes for reasoning the work's key calls
    through yourself. From suggestions you accepted, or else what the day
    planner sized from the code."""
    accepted = sum(
        g.minutes
        for g in d.suggestions.values()
        if g.status == "accepted" and g.kind == "growth" and g.candidate_id == candidate_id
    )
    c = d.candidates.get(candidate_id)
    sized = c.research.growth_minutes if c is not None and c.research is not None else 0
    return accepted or sized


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


# --- slice 2: the attention queue -----------------------------------------------------
QUEUE_HORIZON_H = 18  # a turn older than this has gone cold; it no longer waits in the queue
_URGENCY = {"high": 0, "normal": 1, "low": 2}


def queue(state: State, now: datetime | None) -> list[tuple[Session, Assessment | None]]:
    """Sessions whose latest turn needs you: the agent replied after your last
    prompt, you haven't cleared it, and its reading doesn't say "nothing".
    A turn not read yet is listed unassessed while its reading is on its way."""
    reading = {r.subject for r in state.evidence.pending() if r.analyzer == "turn_reader"}
    out: list[tuple[Session, Assessment | None]] = []
    for s in state.sessions.values():
        turn = s.last_turn_at
        if turn is None or s.ended_at is not None:
            continue
        if now is not None and (now - turn).total_seconds() > QUEUE_HORIZON_H * 3600:
            continue
        if s.last_prompt_at is not None and s.last_prompt_at >= turn:
            continue  # you've already answered it
        cleared = state.work.cleared.get(s.session_id)
        if cleared is not None and cleared >= turn:
            continue
        a = state.work.assessments.get(s.session_id)
        if a is not None and a.turn_at >= turn:
            if a.p.needs != "nothing":
                out.append((s, a))
        elif s.session_id in reading:
            out.append((s, None))

    def key(item: tuple[Session, Assessment | None]):
        s, a = item
        if a is None:
            return (1, 1, 0, s.last_turn_at)
        return (_URGENCY.get(a.p.urgency, 1), 0 if a.p.agent_waiting else 1, a.p.minutes, a.turn_at)

    return sorted(out, key=key)


# --- slice 5: calibration from your overrides ----------------------------------------
def worth_values(state: State) -> tuple[str, ...]:
    """Ranked values that count as worth reasoning through, given your labels."""
    from threadline.domain.measures import opportunity_bar

    bar = opportunity_bar(state.labels.opportunity.values())
    return ("medium", "high") if bar == "medium" else ("high",)


def estimate_pairs(state: State) -> list[tuple[int, int]]:
    """(sized from the code, yours) for every estimate you corrected."""
    out = []
    for d in state.days.values():
        for c in d.candidates.values():
            if c.user_est and not c.est_min and c.research and c.research.est_min:
                out.append((c.research.est_min, c.user_est))
    return out


# --- the work model's demands: what agent sessions ask of your thinking -------------
DEMAND_OF_KIND = {
    "decision": "position",
    "understand": "understand_first",
    "dependency": "external",
    "risk": "review",
    "follow_up": "review",
    "task": "review",
}
OWN_DEMANDS = frozenset({"position", "tradeoff", "gap", "understand_first"})


@dataclass(frozen=True, slots=True)
class Demand:
    """One thing an agent session needs from you, as thinking: the latest
    assessed turn of a session in the queue ("d:<session>"), or work a turn
    surfaced that sits under none of your intentions ("w:<item>")."""

    id: str
    thread_id: str
    session_id: str
    title: str
    kind: str  # approve, review, position, understand_first, tradeoff, gap, external
    minutes: int
    consequential: bool = False
    agent_waiting: bool = False
    urgency: str = "normal"
    serves: str | None = None
    context: str | None = None
    artifacts: tuple[str, ...] = ()
    summary: str = ""
    value: str = "none"
    faculty: str | None = None
    concept: str | None = None
    growth_minutes: int = 0
    mode: str = "efficient"
    while_agent: str | None = None
    agent_minutes: int | None = None
    at: datetime | None = None

    @property
    def deep(self) -> bool:
        return self.kind in OWN_DEMANDS or self.consequential


def demands(state: State, d: Day | None, now: datetime | None) -> list[Demand]:
    out: list[Demand] = []
    for s, a in queue(state, now):
        if a is None:
            continue
        p = a.p
        o = state.work.opportunities.get(s.session_id)
        if o is not None and o.turn_at != a.turn_at:
            o = None
        out.append(
            Demand(
                id=f"d:{s.session_id}",
                thread_id=s.thread_id,
                session_id=s.session_id,
                title=p.ask,
                kind=p.demand or _NEEDS_DEMAND.get(p.needs, "review"),
                minutes=p.minutes,
                consequential=p.consequential,
                agent_waiting=p.agent_waiting,
                urgency=p.urgency,
                serves=p.serves,
                context=p.context,
                artifacts=p.artifacts,
                summary=p.summary,
                value=o.value if o else p.value,
                faculty=o.faculty if o else None,
                concept=o.concept if o else None,
                growth_minutes=o.growth_minutes if o else 0,
                mode=o.mode if o else p.mode,
                while_agent=o.while_agent if o else None,
                agent_minutes=p.agent_minutes,
                at=a.turn_at,
            )
        )
    if d is not None:
        live = {c.candidate_id for c in live_candidates(d)}
        for i in state.work.items.values():
            if i.workday != d.workday or i.status != "open" or i.under in live:
                continue
            kind = i.demand or DEMAND_OF_KIND.get(i.kind, "review")
            out.append(
                Demand(
                    id=f"w:{i.item_id}",
                    thread_id=i.thread_id,
                    session_id=i.session_id,
                    title=i.title,
                    kind=kind,
                    minutes=i.minutes,
                    summary=i.why,
                    at=i.at,
                )
            )
    return out


_NEEDS_DEMAND = {
    "confirm": "approve",
    "review": "review",
    "judgment": "tradeoff",
    "learn": "understand_first",
    "external": "external",
}


# --- agent windows ---------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class AgentWindow:
    """An agent working now: roughly how long it has left, and the context it serves."""

    session_id: str
    thread_id: str
    started_at: datetime
    expected_min: int
    left_min: int
    serves: str | None
    context: str | None


def agent_windows(state: State, now: datetime | None, horizon_h: int = 3) -> list[AgentWindow]:
    if now is None:
        return []
    out: list[AgentWindow] = []
    for s in state.sessions.values():
        start = s.last_prompt_at
        if s.ended_at is not None or start is None or now - start > timedelta(hours=horizon_h):
            continue
        if s.last_turn_at is not None and s.last_turn_at > start:
            continue  # it has answered: not working
        a = state.work.assessments.get(s.session_id)
        expected = _typical_min(s.turn_secs) or (a.p.agent_minutes if a and a.p.agent_minutes else None) or 5
        elapsed = int((now - start).total_seconds() // 60)
        out.append(
            AgentWindow(
                session_id=s.session_id,
                thread_id=s.thread_id,
                started_at=start,
                expected_min=expected,
                left_min=max(1, expected - elapsed),
                serves=a.p.serves if a else None,
                context=a.p.context if a else None,
            )
        )
    return sorted(out, key=lambda w: w.left_min, reverse=True)


def _typical_min(secs: tuple[int, ...]) -> int | None:
    if len(secs) < 2:
        return None
    xs = sorted(secs)
    return max(1, round(xs[len(xs) // 2] / 60))


def while_agent(state: State, d: Day | None, w: AgentWindow, now: datetime | None) -> str | None:
    """What to do while this agent works, from the same context: something
    its own last turn suggested studying, an understanding to build for a
    waiting decision in the same context, or learning placed in the block."""
    o = state.work.opportunities.get(w.session_id)
    if o is not None and o.while_agent and o.while_agent_minutes <= max(w.left_min, 5) + 5:
        return o.while_agent
    for dm in demands(state, d, now):
        same = (dm.serves and dm.serves == w.serves) or (dm.context and dm.context == w.context)
        if not same:
            continue
        if dm.kind in ("position", "tradeoff") and dm.session_id != w.session_id:
            return f"Form your view first: {dm.title}"
        if dm.kind in ("understand_first", "gap") and dm.concept:
            return f"Get clear on {dm.concept}"
    if d is not None and d.active_block:
        b = d.block(d.active_block)
        if b is not None:
            if b.windows:
                return b.windows[0]
            for cid in b.concurrent:
                c = d.candidates.get(cid)
                if c is not None and c.live:
                    return c.eff_label
    return None


# --- reflection, fed back into planning ----------------------------------------------
ENERGY = ("depleted", "fatigued", "neutral", "engaged", "invigorated")
SWITCH_REASONS = ("urgent", "stuck", "curious", "plan was wrong", "habit")


def last_energy(d: Day | None) -> str | None:
    """How your mind felt after your latest block today."""
    if d is None:
        return None
    found = [a for a in d.answers.values() if a.question_id == "block.energy.v1" and a.choice is not None]
    if not found:
        return None
    a = max(found, key=lambda a: a.event_id)
    return ENERGY[a.choice] if a.choice is not None and 0 <= a.choice < len(ENERGY) else None


def continuity(state: State, end: date, days: int = 7) -> float | None:
    xs = [
        a.choice
        for d in state.days.values()
        if end - timedelta(days=days) < d.workday <= end
        for a in d.answers.values()
        if a.question_id == "block.continuity.v1" and a.choice is not None
    ]
    return round(sum(xs) / len(xs), 1) if xs else None


def prediction_pairs(state: State) -> list[tuple[date, float, int]]:
    """Predict, then test (A31): for each day, your mean block prediction of
    how well you'd explain the work, against the blind grade of the
    explanation you gave the next morning. Both on the same 0-4 scale."""
    from threadline.contracts.interpretations import ExplainBackGraded

    scope_of: dict[str, str] = {}
    for d in state.days.values():
        for a in d.answers.values():
            if a.question_id == "morning.explain_back.v1":
                scope_of[a.event_id] = a.scope
    out: list[tuple[date, float, int]] = []
    for rid, result in state.evidence.results.items():
        req = state.evidence.requests.get(rid)
        if not isinstance(result, ExplainBackGraded) or req is None:
            continue
        scope = scope_of.get(req.subject)
        try:
            day = date.fromisoformat(scope) if scope else None
        except ValueError:
            day = None
        src = state.days.get(day) if day else None
        if src is None:
            continue
        preds = [a.choice for a in src.answers.values() if a.question_id == "block.predict.v1" and a.choice is not None]
        if preds:
            out.append((src.workday, sum(preds) / len(preds), result.score))
    return sorted(out)


def prediction_bias(state: State) -> float | None:
    """Positive: you expect to explain your work better than you then do."""
    pairs = prediction_pairs(state)[-14:]
    if len(pairs) < 2:
        return None
    return round(sum(p - g for _, p, g in pairs) / len(pairs), 1)


def switch_reasons(state: State, end: date, days: int = 14) -> dict[str, int]:
    out: dict[str, int] = {}
    for d in state.days.values():
        if not end - timedelta(days=days) < d.workday <= end:
            continue
        for a in d.answers.values():
            if a.question_id == "moment.switch.v1" and a.choice is not None and 0 <= a.choice < len(SWITCH_REASONS):
                r = SWITCH_REASONS[a.choice]
                out[r] = out.get(r, 0) + 1
    return out
