"""The workday: intake, the proposed graph, the plan, blocks and reflections.
Also objectives across days, growth mode per thread, and evidence.

Authoritative state folds only facts and decisions. Interpretations fold into
``Evidence`` and nowhere else; the reconciler turns them into decisions.
Where you and Threadline both set a field (a candidate's kind or title), yours
wins, so a later proposal can never undo a correction.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from threadline.contracts.decisions import (
    AnalysisRequested,
    Block,
    CarryoverApplied,
    CheckpointDue,
    DayConditionAssigned,
    ForecastComputed,
    GraphProposed,
    PlanProposed,
    PromptPolicyEvaluated,
    ProposedLink,
    ReflectionSelected,
    ResultSetAside,
)
from threadline.contracts.envelope import Kind, Stored
from threadline.contracts.facts import user as u
from threadline.contracts.facts.agent import PromptSubmitted, TurnEnded
from threadline.contracts.facts.system import AnalysisFailed
from threadline.domain.immutable import FrozenMap

if TYPE_CHECKING:
    from threadline.projections.state import State

DEFAULT_EST = {"intention": 45, "commitment": 60, "optional": 45, "development": 30}
RECORD_CAP = 80


@dataclass(frozen=True, slots=True)
class Candidate:
    candidate_id: str
    submission_id: str
    title: str
    kind: str
    est_min: int | None
    links: tuple[ProposedLink, ...] = ()
    removed: bool = False
    user_title: str | None = None
    user_kind: str | None = None
    user_est: int | None = None
    user_removed: bool = False

    @property
    def eff_title(self) -> str:
        return self.user_title or self.title

    @property
    def eff_kind(self) -> str:
        return self.user_kind or self.kind

    @property
    def eff_est(self) -> int:
        return self.user_est or self.est_min or DEFAULT_EST.get(self.eff_kind, 45)

    @property
    def live(self) -> bool:
        return not (self.removed or self.user_removed)


@dataclass(frozen=True, slots=True)
class Suggestion:
    suggestion_id: str
    kind: str
    candidate_id: str | None
    target_id: str | None
    text: str
    why: str
    minutes: int
    status: str = "proposed"  # proposed, accepted, dismissed


@dataclass(frozen=True, slots=True)
class BlockRun:
    block_id: str
    started_at: datetime
    threads: frozenset[str] = frozenset()
    prompt_hashes: tuple[str, ...] = ()
    due: bool = False
    opened: bool = False
    outcome: str | None = None
    resume_note: str | None = None
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Answer:
    question_id: str
    scope: str
    choice: int | None
    text: str | None
    skipped: bool
    event_id: str


@dataclass(frozen=True, slots=True)
class Day:
    workday: date
    condition: str | None = None
    windows: tuple[u.Window, ...] = ()
    intake_started: bool = False
    submissions: tuple[str, ...] = ()
    candidates: FrozenMap[str, Candidate] = FrozenMap()
    order: tuple[str, ...] = ()
    suggestions: FrozenMap[str, Suggestion] = FrozenMap()
    graph_revision: int = 0
    rejected_links: frozenset[tuple[str, str]] = frozenset()
    protection: str | None = None
    carry: FrozenMap[str, str] = FrozenMap()
    forecast: ForecastComputed | None = None
    plan: PlanProposed | None = None
    plan_id: str | None = None
    accepted_plan_id: str | None = None
    runs: FrozenMap[str, BlockRun] = FrozenMap()
    active_block: str | None = None
    last_friction: tuple[str, str | None, datetime] | None = None
    answers: FrozenMap[str, Answer] = FrozenMap()
    selected: FrozenMap[str, tuple[str, ...]] = FrozenMap()
    evening: bool = False
    closed: bool = False
    record: tuple[tuple[str, str], ...] = ()  # ("prompt" or "reply", content hash)
    captures: tuple[str, ...] = ()

    def block(self, block_id: str | None) -> Block | None:
        if self.plan is None or block_id is None:
            return None
        return next((b for b in self.plan.blocks if b.block_id == block_id), None)

    def answer(self, question_id: str, scope: str) -> Answer | None:
        return self.answers.get(f"{question_id}@{scope}")


@dataclass(frozen=True, slots=True)
class Objective:
    objective_id: str
    title: str
    kind: str
    est_min: int
    created_on: date
    status: str = "open"  # open, completed, abandoned, archived, continued
    threads: frozenset[str] = frozenset()
    resume_note: str | None = None
    deferrals: int = 0
    continues: str | None = None  # the earlier objective this one carries forward


@dataclass(frozen=True, slots=True)
class Request:
    request_id: str
    analyzer: str
    subject: str
    workday: date
    read_revisions: tuple[tuple[str, int], ...]
    input_json: str
    status: str = "pending"  # pending, done, failed, set_aside
    result_id: str | None = None


@dataclass(frozen=True, slots=True)
class Evidence:
    requests: FrozenMap[str, Request] = FrozenMap()
    results: FrozenMap[str, Any] = FrozenMap()  # request ID -> interpretation payload
    models: FrozenMap[str, str] = FrozenMap()  # request ID -> model that answered

    def pending(self) -> list[Request]:
        return [r for r in self.requests.values() if r.status == "pending"]

    def latest(self, analyzer: str, subject: str) -> Any:
        found = [r for r in self.requests.values() if r.analyzer == analyzer and r.subject == subject and r.result_id]
        return self.results.get(found[-1].request_id) if found else None


# ----------------------------------------------------------------------------------
def _day(state: State, workday: date) -> Day:
    return state.days.get(workday) or Day(workday=workday)


def _put(state: State, d: Day) -> State:
    return replace(state, days=state.days.set(d.workday, d))


def reduce(state: State, s: Stored) -> State:
    p = s.payload
    kind = s.event.kind
    if kind is Kind.INTERPRETATION:
        return _evidence_result(state, s)
    handler = _HANDLERS.get(type(p))
    if handler is not None:
        return handler(state, s, p)
    if isinstance(p, (PromptSubmitted, TurnEnded)):
        return _record(state, s, p)
    return state


def _evidence_result(state: State, s: Stored) -> State:
    req_id = getattr(s.payload, "request_id", None)
    ev = state.evidence
    if not isinstance(req_id, str):
        return state
    req = ev.requests.get(req_id) if req_id else None
    results = ev.results.set(req_id, s.payload) if req_id else ev.results
    requests = ev.requests
    if req is not None:
        requests = requests.set(
            req_id, replace(req, status="done" if req.status == "pending" else req.status, result_id=str(s.id))
        )
    models = ev.models.set(req_id, s.event.llm.model_used) if req_id and s.event.llm else ev.models
    return replace(state, evidence=Evidence(requests=requests, results=results, models=models))


def _requested(state: State, s: Stored, p: AnalysisRequested) -> State:
    rid = str(s.id)
    req = Request(rid, p.analyzer, p.subject, p.workday, p.read_revisions, p.input_json)
    return replace(state, evidence=replace(state.evidence, requests=state.evidence.requests.set(rid, req)))


def _close_request(state: State, request_id: str, status: str) -> State:
    req = state.evidence.requests.get(request_id)
    if req is None:
        return state
    return replace(
        state,
        evidence=replace(state.evidence, requests=state.evidence.requests.set(request_id, replace(req, status=status))),
    )


def _condition(state: State, s: Stored, p: DayConditionAssigned) -> State:
    return _put(state, replace(_day(state, p.workday), condition=p.condition))


def _intake_started(state: State, s: Stored, p: u.IntakeStarted) -> State:
    return _put(state, replace(_day(state, p.workday), intake_started=True))


def _windows(state: State, s: Stored, p: u.WindowsSet) -> State:
    return _put(state, replace(_day(state, p.workday), windows=p.windows))


def _submitted(state: State, s: Stored, p: u.IntakeSubmitted) -> State:
    d = _day(state, p.workday)
    if p.submission_id in d.submissions:
        return state
    return _put(state, replace(d, intake_started=True, submissions=(*d.submissions, p.submission_id)))


def _graph(state: State, s: Stored, p: GraphProposed) -> State:
    d = _day(state, p.workday)
    cands, order = d.candidates, d.order
    req = state.evidence.requests.get(p.request_id)
    submission = req.subject if req is not None else ""
    for c in p.candidates:
        old = cands.get(c.candidate_id)
        if c.op == "add" and old is None:
            cands = cands.set(
                c.candidate_id,
                Candidate(c.candidate_id, submission, c.title or "Untitled", c.kind or "intention", c.est_min, c.links),
            )
            order = (*order, c.candidate_id)
        elif old is not None and c.op == "remove":
            cands = cands.set(c.candidate_id, replace(old, removed=True))
        elif old is not None:
            cands = cands.set(
                c.candidate_id,
                replace(
                    old,
                    title=c.title or old.title,
                    kind=c.kind or old.kind,
                    est_min=c.est_min if c.est_min is not None else old.est_min,
                    links=c.links or old.links,
                    removed=False,
                ),
            )
    sugg = d.suggestions
    for g in p.suggestions:
        if g.suggestion_id not in sugg:
            sugg = sugg.set(
                g.suggestion_id,
                Suggestion(g.suggestion_id, g.kind, g.candidate_id, g.target_id, g.text, g.why, g.minutes),
            )
    rev = d.graph_revision + (1 if req is not None and req.analyzer == "intent_parser" else 0)
    return _put(state, replace(d, candidates=cands, order=order, suggestions=sugg, graph_revision=rev))


def _with_candidate(state: State, workday: date, cid: str, **changes: Any) -> State:
    d = _day(state, workday)
    c = d.candidates.get(cid)
    if c is None:
        return state
    return _put(state, replace(d, candidates=d.candidates.set(cid, replace(c, **changes))))


def _link_rejected(state: State, s: Stored, p: u.LinkRejected) -> State:
    d = _day(state, p.workday)
    return _put(state, replace(d, rejected_links=d.rejected_links | {(p.candidate_id, p.target_id)}))


def _kind(state: State, s: Stored, p: u.CandidateKindChanged) -> State:
    return _with_candidate(state, p.workday, p.candidate_id, user_kind=p.kind)


def _edited(state: State, s: Stored, p: u.CandidateEdited) -> State:
    changes: dict[str, Any] = {}
    if p.title:
        changes["user_title"] = p.title
    if p.est_min:
        changes["user_est"] = p.est_min
    return _with_candidate(state, p.workday, p.candidate_id, **changes)


def _removed(state: State, s: Stored, p: u.CandidateRemoved) -> State:
    return _with_candidate(state, p.workday, p.candidate_id, user_removed=True)


def _suggestion(status: str):
    def handle(state: State, s: Stored, p: Any) -> State:
        d = _day(state, p.workday)
        g = d.suggestions.get(p.suggestion_id)
        if g is None:
            return state
        return _put(state, replace(d, suggestions=d.suggestions.set(p.suggestion_id, replace(g, status=status))))

    return handle


def _carry(state: State, s: Stored, p: u.CarryoverDecided) -> State:
    d = _day(state, p.workday)
    return _put(state, replace(d, carry=d.carry.set(p.objective_id, p.decision)))


def _protect(state: State, s: Stored, p: u.ProtectionChosen) -> State:
    return _put(state, replace(_day(state, p.workday), protection=p.candidate_id))


def _forecast(state: State, s: Stored, p: ForecastComputed) -> State:
    return _put(state, replace(_day(state, p.workday), forecast=p))


def _plan(state: State, s: Stored, p: PlanProposed) -> State:
    return _put(state, replace(_day(state, p.workday), plan=p, plan_id=str(s.id)))


def _accepted(state: State, s: Stored, p: u.PlanAccepted) -> State:
    d = _day(state, p.workday)
    objectives = state.objectives
    for cid in p.candidate_ids:
        c = d.candidates.get(cid)
        if c is None or not c.live:
            continue
        links = [ln for ln in c.links if (cid, ln.target_id) not in d.rejected_links]
        threads: frozenset[str] = frozenset()
        continues = None
        for ln in links:
            prior = objectives.get(ln.target_id)
            if prior is not None:
                threads |= prior.threads
                continues = continues or prior.objective_id
                objectives = objectives.set(prior.objective_id, replace(prior, status="continued"))
        existing = objectives.get(cid)
        objectives = objectives.set(
            cid,
            Objective(
                objective_id=cid,
                title=c.eff_title,
                kind=c.eff_kind,
                est_min=c.eff_est,
                created_on=p.workday,
                status=existing.status if existing else "open",
                threads=threads | (existing.threads if existing else frozenset()),
                continues=continues,
            ),
        )
    for oid, decision in d.carry.items():
        prior = objectives.get(oid)
        if prior is not None and decision == "drop" and prior.status == "open":
            objectives = objectives.set(oid, replace(prior, status="abandoned"))
    state = replace(state, objectives=objectives)
    return _put(state, replace(d, accepted_plan_id=p.plan_id))


def _started(state: State, s: Stored, p: u.BlockStarted) -> State:
    d = _day(state, p.workday)
    b = d.block(p.block_id)
    if b is None:
        return state
    threads = frozenset(b.threads)
    for oid in b.objective_ids:
        o = state.objectives.get(oid)
        if o is not None:
            threads |= o.threads
    run = d.runs.get(p.block_id) or BlockRun(block_id=p.block_id, started_at=s.occurred_at, threads=threads)
    return _put(state, replace(d, runs=d.runs.set(p.block_id, run), active_block=p.block_id, last_friction=None))


def _policy(state: State, s: Stored, p: PromptPolicyEvaluated) -> State:
    growth = state.growth_threads
    if p.growth == "on":
        growth = growth | {p.thread_id}
    elif p.growth in ("reveal", "off"):
        growth = growth - {p.thread_id}
    state = replace(state, growth_threads=growth)
    d = _day(state, p.workday)
    if p.action == "block":
        return _put(state, replace(d, last_friction=(p.thread_id, p.text_hash, s.occurred_at)))
    run = d.runs.get(d.active_block) if d.active_block else None
    if run is None:
        return _put(state, d) if p.confirmed_switch else state
    threads = run.threads | {p.thread_id} if (p.adopt_thread or p.confirmed_switch) else run.threads
    hashes = run.prompt_hashes
    if p.thread_id in threads and p.text_hash:
        hashes = (*hashes, p.text_hash)[-30:]
    run = replace(run, threads=threads, prompt_hashes=hashes)
    return _put(
        state,
        replace(d, runs=d.runs.set(run.block_id, run), last_friction=None if p.confirmed_switch else d.last_friction),
    )


def _due(state: State, s: Stored, p: CheckpointDue) -> State:
    d = _day(state, p.workday)
    run = d.runs.get(p.block_id)
    if run is None:
        return state
    return _put(state, replace(d, runs=d.runs.set(p.block_id, replace(run, due=True))))


def _opened(state: State, s: Stored, p: u.CheckpointOpened) -> State:
    d = _day(state, p.workday)
    run = d.runs.get(p.block_id)
    if run is None:
        return state
    return _put(state, replace(d, runs=d.runs.set(p.block_id, replace(run, opened=True))))


def _completed(state: State, s: Stored, p: u.CheckpointCompleted) -> State:
    d = _day(state, p.workday)
    run = d.runs.get(p.block_id)
    if run is None:
        return state
    run = replace(run, outcome=p.outcome, resume_note=p.resume_note, ended_at=s.occurred_at)
    objectives = state.objectives
    b = d.block(p.block_id)
    for oid in b.objective_ids if b else ():
        o = objectives.get(oid)
        if o is None:
            continue
        o = replace(o, threads=o.threads | run.threads)
        if p.outcome == "finished" and b is not None and len(b.objective_ids) == 1:
            o = replace(o, status="completed")
        elif p.resume_note:
            o = replace(o, resume_note=p.resume_note)
        objectives = objectives.set(oid, o)
    state = replace(state, objectives=objectives)
    active = None if d.active_block == p.block_id else d.active_block
    return _put(state, replace(d, runs=d.runs.set(p.block_id, run), active_block=active))


def _objective_status(status: str):
    def handle(state: State, s: Stored, p: Any) -> State:
        o = state.objectives.get(p.objective_id)
        if o is None:
            return state
        return replace(state, objectives=state.objectives.set(o.objective_id, replace(o, status=status)))

    return handle


def _toggled(state: State, s: Stored, p: u.ModeToggled) -> State:
    g = state.growth_threads | {p.thread_id} if p.on else state.growth_threads - {p.thread_id}
    return replace(state, growth_threads=g)


def _capture(state: State, s: Stored, p: u.CaptureAdded) -> State:
    d = _day(state, p.workday)
    return _put(state, replace(d, captures=(*d.captures, p.text)))


def _answer(skipped: bool):
    def handle(state: State, s: Stored, p: Any) -> State:
        d = _day(state, s.event.day)
        a = Answer(p.question_id, p.scope, getattr(p, "choice", None), getattr(p, "text", None), skipped, str(s.id))
        return _put(state, replace(d, answers=d.answers.set(f"{p.question_id}@{p.scope}", a)))

    return handle


def _selected(state: State, s: Stored, p: ReflectionSelected) -> State:
    d = _day(state, s.event.day)
    return _put(state, replace(d, selected=d.selected.set(f"{p.cadence}@{p.scope}", p.question_ids)))


def _evening(state: State, s: Stored, p: u.EveningStarted) -> State:
    return _put(state, replace(_day(state, p.workday), evening=True))


def _closed(state: State, s: Stored, p: u.DayClosed) -> State:
    return _put(state, replace(_day(state, p.workday), closed=True, active_block=None))


def _carryover(state: State, s: Stored, p: CarryoverApplied) -> State:
    objectives = state.objectives
    for oid in p.carried:
        o = objectives.get(oid)
        if o is not None:
            objectives = objectives.set(oid, replace(o, deferrals=o.deferrals + 1))
    for oid in p.archived:
        o = objectives.get(oid)
        if o is not None:
            objectives = objectives.set(oid, replace(o, status="archived"))
    return replace(state, objectives=objectives)


def _criteria(state: State, s: Stored, p: u.CriteriaRegistered) -> State:
    return replace(state, criteria=(p.sha256, p.path))


def _record(state: State, s: Stored, p: PromptSubmitted | TurnEnded) -> State:
    h = p.text_hash if isinstance(p, PromptSubmitted) else p.message_hash
    if not h:
        return state
    d = _day(state, s.event.day)
    entry = ("prompt" if isinstance(p, PromptSubmitted) else "reply", h)
    return _put(state, replace(d, record=(*d.record, entry)[-RECORD_CAP:]))


_HANDLERS: dict[type, Any] = {
    AnalysisRequested: _requested,
    AnalysisFailed: lambda st, s, p: _close_request(st, p.request_id, "failed"),
    ResultSetAside: lambda st, s, p: _close_request(st, p.request_id, "set_aside"),
    DayConditionAssigned: _condition,
    u.IntakeStarted: _intake_started,
    u.WindowsSet: _windows,
    u.IntakeSubmitted: _submitted,
    GraphProposed: _graph,
    u.LinkRejected: _link_rejected,
    u.CandidateKindChanged: _kind,
    u.CandidateEdited: _edited,
    u.CandidateRemoved: _removed,
    u.SuggestionAccepted: _suggestion("accepted"),
    u.SuggestionDismissed: _suggestion("dismissed"),
    u.CarryoverDecided: _carry,
    u.ProtectionChosen: _protect,
    ForecastComputed: _forecast,
    PlanProposed: _plan,
    u.PlanAccepted: _accepted,
    u.BlockStarted: _started,
    PromptPolicyEvaluated: _policy,
    CheckpointDue: _due,
    u.CheckpointOpened: _opened,
    u.CheckpointCompleted: _completed,
    u.ObjectiveCompleted: _objective_status("completed"),
    u.ObjectiveAbandoned: _objective_status("abandoned"),
    u.ModeToggled: _toggled,
    u.CaptureAdded: _capture,
    u.ReflectionAnswered: _answer(False),
    u.ReflectionSkipped: _answer(True),
    ReflectionSelected: _selected,
    u.EveningStarted: _evening,
    u.DayClosed: _closed,
    CarryoverApplied: _carryover,
    u.CriteriaRegistered: _criteria,
}
