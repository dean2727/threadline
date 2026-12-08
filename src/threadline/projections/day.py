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
from typing import TYPE_CHECKING, Any, Literal

from threadline.contracts.decisions import (
    AnalysisRequested,
    Block,
    CarryoverApplied,
    CheckpointDue,
    CommitmentProposed,
    Concession,
    DayConditionAssigned,
    DayForecast,
    ForecastComputed,
    GateDecided,
    GraphProposed,
    Placement,
    PlannedBlock,
    PlanProposed,
    PromptPolicyEvaluated,
    ProposedLink,
    ProposedResearch,
    ReflectionSelected,
    ReplanProposed,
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
MAX_CHECKS = 6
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
    checks: tuple[str, ...] = ()  # proposed: what "done" means
    quote: str | None = None  # the transcript words it came from
    hedge: str | None = None
    est_basis: str | None = None  # "stated" when the estimate came from what you said
    # Yours: set by your corrections, and never overwritten by a proposal.
    user_title: str | None = None
    user_kind: str | None = None
    user_est: int | None = None
    user_removed: bool = False
    user_checks: tuple[str, ...] | None = None
    user_grouped: bool = False  # part of a grouping you set or confirmed
    context: str | None = None  # proposed: the intellectual context shared with other intentions
    user_context: str | None = None
    user_context_set: bool = False  # you placed it (possibly on its own: user_context None)
    research: ProposedResearch | None = None  # what reading the code found; a proposal
    deadline: datetime | None = None  # a commitment's: when someone needs it
    owed_to: str | None = None  # who depends on it

    @property
    def eff_context(self) -> str | None:
        return self.user_context if self.user_context_set else self.context

    @property
    def eff_checks(self) -> tuple[str, ...]:
        """Yours once you set them. Until then: what you said, then what the code adds."""
        if self.user_checks is not None:
            return self.user_checks
        found = self.research.checks if self.research else ()
        have = {c.casefold() for c in self.checks}
        return (*self.checks, *(c for c in found if c.casefold() not in have))[:MAX_CHECKS]

    @property
    def basis(self) -> Literal["yours", "stated", "researched", "default"]:
        """Where the estimate comes from: yours, stated in the transcript, sized
        from reading the code, or a default."""
        if self.user_est:
            return "yours"
        if self.est_min and self.est_basis == "stated":
            return "stated"
        if not self.est_min and self.research and self.research.est_min:
            return "researched"
        return "default"

    @property
    def yours(self) -> bool:
        return bool(
            self.user_grouped
            or self.user_title
            or self.user_kind
            or self.user_est
            or self.user_checks is not None
            or self.user_context_set
        )

    @property
    def eff_title(self) -> str:
        return self.user_title or self.title

    @property
    def eff_label(self) -> str:
        """The short task title a node shows: a title you wrote, else the
        planner's short title, else the title."""
        found = self.research.label if self.research else ""
        return self.user_title or found or self.title

    @property
    def eff_kind(self) -> str:
        return self.user_kind or self.kind

    @property
    def eff_est(self) -> int:
        found = self.research.est_min if self.research else None
        return self.user_est or self.est_min or found or DEFAULT_EST.get(self.eff_kind, 45)

    @property
    def live(self) -> bool:
        return not (self.removed or self.user_removed)


@dataclass(frozen=True, slots=True)
class Relation:
    """Between two of today's intentions: source informs target, or source
    depends on target."""

    kind: Literal["informs", "depends_on"]
    source_id: str
    target_id: str
    why: str = ""
    evidence: str = ""
    basis: Literal["stated", "inferred"] = "inferred"  # stated: your words say so
    origin: Literal["you", "proposed"] = "proposed"


def pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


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
class Revision:
    replan_id: str
    at: datetime
    reason: str
    source: str  # "rules" or "engagement"
    changes: tuple[str, ...]
    note: str | None
    placements: tuple[Placement, ...]
    concessions: tuple[Concession, ...]
    before: tuple[Block, ...]  # the blocks it replaced
    later_before: frozenset[str]
    reverted: bool = False


@dataclass(frozen=True, slots=True)
class Moment:
    moment_id: str  # the event that made it; the reason's scope
    kind: str  # "switch", "reveal" or "revert"
    thread_id: str | None
    at: datetime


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
    grouping_revision: int = 0  # your grouping corrections; a parse that read an older one is set aside
    grouping_reviewed: bool = False
    needs_review: bool = False  # the latest proposed grouping is a guess
    review_note: str | None = None
    basic: bool = False  # the latest grouping came from rules, not Claude
    transcripts: tuple[tuple[str, str], ...] = ()  # (submission ID, what you said)
    rejected_links: frozenset[tuple[str, str]] = frozenset()
    relations: tuple[Relation, ...] = ()  # proposed and yours, between today's intentions
    unrelated: frozenset[tuple[str, str]] = frozenset()  # pairs you said don't bear on each other
    planned: tuple[PlannedBlock, ...] = ()  # the day planner's blocks, from reading your code
    plan_note: str | None = None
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
    # Slice 3: the running forecast, a replan waiting for you, commitments read from captures.
    day_forecast: DayForecast | None = None
    replan: ReplanProposed | None = None  # pending until you accept or dismiss it
    replans_dismissed: frozenset[str] = frozenset()
    later: frozenset[str] = frozenset()  # moved to tomorrow by a replan you accepted
    commitments: FrozenMap[str, tuple[CommitmentProposed, str]] = FrozenMap()  # id -> (proposal, status)
    # Slice 4: what the gate raised in a block, and whether you've seen it.
    gates: FrozenMap[str, tuple[GateDecided, bool]] = FrozenMap()
    # The living plan: every revision Threadline applied, with what it replaced.
    revisions: tuple[Revision, ...] = ()
    # Moments worth a one-tap reason: switches you confirmed, early reveals, reverts.
    moments: tuple[Moment, ...] = ()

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
    at: datetime | None = None  # when it was asked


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
    req = Request(rid, p.analyzer, p.subject, p.workday, p.read_revisions, p.input_json, at=s.recorded_at)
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
    return _put(
        state,
        replace(
            d,
            intake_started=True,
            submissions=(*d.submissions, p.submission_id),
            transcripts=(*d.transcripts, (p.submission_id, p.transcript)),
        ),
    )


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
                Candidate(
                    c.candidate_id,
                    submission,
                    c.title or "Untitled",
                    c.kind or "intention",
                    c.est_min,
                    c.links,
                    checks=c.checks,
                    quote=c.quote,
                    hedge=c.hedge,
                    est_basis=c.est_basis,
                    context=c.context,
                ),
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
                    est_basis=c.est_basis if c.est_min is not None else old.est_basis,
                    links=c.links or old.links,
                    checks=c.checks or old.checks,
                    quote=c.quote or old.quote,
                    hedge=c.hedge if c.kind else old.hedge,
                    context=c.context or old.context,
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
    for r in p.research:
        old = cands.get(r.candidate_id)
        if old is not None:
            cands = cands.set(r.candidate_id, replace(old, research=r))
    kept = d.relations
    if p.planned:
        # The planner decided the blocks: each one becomes a context (its title
        # when it holds several intentions), in the planner's order. A context
        # you set yourself still wins (see ``Candidate.eff_context``), and so do
        # relations you stated; earlier inferred relations give way to its own.
        sequence: list[str] = []
        for b in p.planned:
            members = [cid for cid in b.candidate_ids if cid in cands]
            for cid in members:
                cands = cands.set(cid, replace(cands[cid], context=b.title if len(members) > 1 else None))
            sequence += members
        order = (*sequence, *(cid for cid in order if cid not in sequence))
        kept = tuple(r for r in d.relations if r.origin == "you" or r.basis == "stated")
        d = replace(d, planned=p.planned, plan_note=p.plan_note)
    known = {(r.kind, r.source_id, r.target_id) for r in kept}
    added = tuple(
        Relation(r.kind, r.source_id, r.target_id, r.why, r.evidence, r.basis)
        for r in p.relations
        if (r.kind, r.source_id, r.target_id) not in known
    )
    d = replace(d, relations=(*kept, *added))
    from_parse = req is not None and req.analyzer == "intent_parser"
    d = replace(
        d, candidates=cands, order=order, suggestions=sugg, graph_revision=d.graph_revision + (1 if from_parse else 0)
    )
    if from_parse:
        d = replace(d, needs_review=p.needs_review, review_note=p.review_note, basic=p.basic, grouping_reviewed=False)
    return _put(state, d)


def _context_set(state: State, s: Stored, p: u.ContextSet) -> State:
    name = (p.context or "").strip() or None
    return _with_candidate(state, p.workday, p.candidate_id, user_context=name, user_context_set=True)


def _relation_rejected(state: State, s: Stored, p: u.RelationRejected) -> State:
    d = _day(state, p.workday)
    key = pair(p.source_id, p.target_id)
    kept = tuple(r for r in d.relations if not (r.origin == "you" and pair(r.source_id, r.target_id) == key))
    return _put(state, replace(d, relations=kept, unrelated=d.unrelated | {key}))


def _relation_added(state: State, s: Stored, p: u.RelationAdded) -> State:
    d = _day(state, p.workday)
    if p.source_id == p.target_id or p.source_id not in d.candidates or p.target_id not in d.candidates:
        return state
    key = pair(p.source_id, p.target_id)
    kept = tuple(r for r in d.relations if not (r.origin == "you" and pair(r.source_id, r.target_id) == key))
    mine = Relation(p.kind, p.source_id, p.target_id, basis="stated", origin="you")
    return _put(state, replace(d, relations=(*kept, mine), unrelated=d.unrelated - {key}))


def _grouping(state: State, s: Stored, p: u.GroupingSet) -> State:
    """Your grouping replaces the proposal: listed candidates take your titles,
    kinds and checks; candidates you left out are removed."""
    d = _day(state, p.workday)
    cands = d.candidates
    listed = [g.candidate_id for g in p.groups]
    for cid, c in d.candidates.items():
        if cid not in listed and c.live:
            cands = cands.set(cid, replace(c, user_removed=True))
    for g in p.groups:
        c = cands.get(g.candidate_id) or Candidate(g.candidate_id, "yours", g.title, g.kind, None)
        cands = cands.set(
            g.candidate_id,
            replace(
                c,
                user_title=g.title,
                user_kind=g.kind,
                user_checks=g.checks,
                user_removed=False,
                removed=False,
                user_est=g.est_min or c.user_est,
                user_grouped=True,
            ),
        )
    order = tuple(listed) + tuple(cid for cid in d.order if cid not in listed)
    return _put(
        state,
        replace(
            d,
            candidates=cands,
            order=order,
            grouping_revision=d.grouping_revision + 1,
            grouping_reviewed=True,
            needs_review=False,
        ),
    )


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
    growth, declined = state.growth_threads, state.growth_declined
    if p.growth == "on":
        growth, declined = growth | {p.thread_id}, declined - {p.thread_id}
    elif p.growth in ("reveal", "off"):
        growth = growth - {p.thread_id}
        if p.growth == "off":
            declined = declined | {p.thread_id}
    holds = state.trusted_holds
    if p.action == "block":
        holds = (*holds, s.occurred_at)[-200:]  # trusted unless you switch anyway
    elif p.confirmed_switch and holds:
        holds = holds[:-1]
    until = state.growth_until
    if p.reveal_at is not None:
        until = until.set(p.thread_id, p.reveal_at)
    elif p.growth in ("reveal", "off") and p.thread_id in until:
        until = until.remove(p.thread_id)
    state = replace(state, growth_threads=growth, growth_declined=declined, trusted_holds=holds, growth_until=until)
    d = _day(state, p.workday)
    kind = "switch" if p.confirmed_switch else "reveal" if p.growth == "reveal" and p.early_reveal else None
    if kind is not None:
        d = replace(d, moments=(*d.moments, Moment(str(s.id), kind, p.thread_id, s.occurred_at))[-60:])
        state = _put(state, d)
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
        done = (
            oid in p.completed_ids
            if p.completed_ids is not None
            else (p.outcome == "finished" and b is not None and len(b.objective_ids) == 1)
        )
        if done:
            o = replace(o, status="completed")
        elif p.resume_note:
            o = replace(o, resume_note=p.resume_note)
        objectives = objectives.set(oid, o)
    state = replace(state, objectives=objectives)
    active = None if d.active_block == p.block_id else d.active_block
    return _put(state, replace(d, runs=d.runs.set(p.block_id, run), active_block=active))


def _change_accepted(state: State, s: Stored, p: u.ChangeAccepted) -> State:
    """An agent's proposed change, accepted: it becomes yours, like an edit."""
    prop = state.work.proposals.get(p.proposal_id)
    d = state.days.get(p.workday)
    if prop is None or prop.status != "proposed" or d is None:
        return state
    c = d.candidates.get(prop.candidate_id)
    if c is None:
        return state
    if prop.field == "estimate" and prop.minutes:
        c = replace(c, user_est=prop.minutes)
    elif prop.field in ("scope", "done_when"):
        checks = c.eff_checks
        if prop.proposed not in checks:
            c = replace(c, user_checks=(*checks, prop.proposed))
    return _put(state, replace(d, candidates=d.candidates.set(c.candidate_id, c)))


def _day_forecast(state: State, s: Stored, p: DayForecast) -> State:
    return _put(state, replace(_day(state, p.workday), day_forecast=p))


def _replan(state: State, s: Stored, p: ReplanProposed) -> State:
    d = _day(state, p.workday)
    if p.replan_id in d.replans_dismissed:
        return state
    if not p.applied or d.plan is None:
        return _put(state, replace(d, replan=p))
    # The plan is living: an applied revision takes effect now, and the record
    # keeps what it replaced so you can see it and put it back.
    rev = Revision(
        replan_id=p.replan_id,
        at=s.occurred_at,
        reason=p.reason,
        source=p.source,
        changes=p.changes,
        note=p.note,
        placements=p.placements,
        concessions=p.concessions,
        before=d.plan.blocks,
        later_before=d.later,
    )
    state = _put(state, replace(d, replan=p, revisions=(*d.revisions, rev)[-40:]))
    return _replan_accepted(state, s, u.ReplanAccepted(workday=p.workday, replan_id=p.replan_id))


def _replan_reverted(state: State, s: Stored, p: u.ReplanReverted) -> State:
    d = _day(state, p.workday)
    rev = next((r for r in reversed(d.revisions) if r.replan_id == p.replan_id and not r.reverted), None)
    if rev is None or d.plan is None:
        return state
    # Blocks that ran since keep their record; the rest go back to what they were.
    ran = tuple(b for b in d.plan.blocks if b.block_id in d.runs)
    keep = {b.block_id for b in ran}
    blocks = (*ran, *(b for b in rev.before if b.block_id not in keep and b.block_id not in d.runs))
    revisions = tuple(replace(r, reverted=True) if r is rev else r for r in d.revisions)
    moment = Moment(str(s.id), "revert", None, s.occurred_at)
    return _put(
        state,
        replace(
            d,
            plan=d.plan.model_copy(update={"blocks": blocks}),
            later=rev.later_before,
            revisions=revisions,
            replans_dismissed=d.replans_dismissed | {p.replan_id},
            moments=(*d.moments, moment)[-60:],
        ),
    )


def _replan_dismissed(state: State, s: Stored, p: u.ReplanDismissed) -> State:
    d = _day(state, p.workday)
    replan = None if d.replan and d.replan.replan_id == p.replan_id else d.replan
    return _put(state, replace(d, replan=replan, replans_dismissed=d.replans_dismissed | {p.replan_id}))


def _replan_accepted(state: State, s: Stored, p: u.ReplanAccepted) -> State:
    """The rest of the day becomes the replan: blocks already done stay as they ran."""
    d = _day(state, p.workday)
    r = d.replan
    if r is None or r.replan_id != p.replan_id or d.plan is None:
        return state
    done = tuple(b for b in d.plan.blocks if (run := d.runs.get(b.block_id)) and run.outcome)
    keep = {b.block_id for b in done}
    blocks = (*done, *(b for b in r.blocks if b.block_id not in keep))
    plan = d.plan.model_copy(update={"blocks": blocks, "concessions": r.concessions})
    # Work new to the plan (a commitment you confirmed, an intention you added) becomes an objective.
    ids = [oid for b in r.blocks for oid in b.objective_ids if oid not in state.objectives]
    state = _objectives_for(state, d, ids, p.workday)
    d = _day(state, p.workday)
    return _put(state, replace(d, plan=plan, replan=None, later=d.later | set(r.deferred)))


def _objectives_for(state: State, d: Day, ids: list[str], workday: date) -> State:
    objectives = state.objectives
    for cid in ids:
        c = d.candidates.get(cid)
        if c is None or not c.live or cid in objectives:
            continue
        objectives = objectives.set(
            cid, Objective(objective_id=cid, title=c.eff_title, kind=c.eff_kind, est_min=c.eff_est, created_on=workday)
        )
    return replace(state, objectives=objectives)


def _commitment_proposed(state: State, s: Stored, p: CommitmentProposed) -> State:
    d = _day(state, p.workday)
    if p.proposal_id in d.commitments:
        return state
    return _put(state, replace(d, commitments=d.commitments.set(p.proposal_id, (p, "proposed"))))


def _commitment_confirmed(state: State, s: Stored, p: u.CommitmentConfirmed) -> State:
    """Yours from here: it joins today's intentions as a commitment."""
    d = _day(state, p.workday)
    found = d.commitments.get(p.proposal_id)
    if found is None or found[1] != "proposed":
        return state
    prop = found[0]
    title = p.title or prop.title
    minutes = p.minutes or prop.minutes
    c = Candidate(
        candidate_id=prop.proposal_id,
        submission_id="capture",
        title=title,
        kind="commitment",
        est_min=minutes,
        quote=prop.capture,
        user_title=title,
        user_kind="commitment",
        user_est=minutes,
        deadline=p.deadline or prop.deadline,
        owed_to=prop.owed_to,
    )
    d = replace(
        d,
        candidates=d.candidates.set(c.candidate_id, c),
        order=(*d.order, c.candidate_id) if c.candidate_id not in d.order else d.order,
        commitments=d.commitments.set(p.proposal_id, (prop, "confirmed")),
    )
    state = _put(state, d)
    if d.accepted_plan_id:
        state = _objectives_for(state, d, [c.candidate_id], p.workday)
    return state


def _commitment_dismissed(state: State, s: Stored, p: u.CommitmentDismissed) -> State:
    d = _day(state, p.workday)
    found = d.commitments.get(p.proposal_id)
    if found is None:
        return state
    return _put(state, replace(d, commitments=d.commitments.set(p.proposal_id, (found[0], "dismissed"))))


def _gate(state: State, s: Stored, p: GateDecided) -> State:
    d = _day(state, p.workday)
    if p.gate_id in d.gates:
        return state
    return _put(state, replace(d, gates=d.gates.set(p.gate_id, (p, False))))


def _gate_seen(state: State, s: Stored, p: u.GateAcknowledged) -> State:
    d = _day(state, p.workday)
    found = d.gates.get(p.gate_id)
    if found is None:
        return state
    return _put(state, replace(d, gates=d.gates.set(p.gate_id, (found[0], True))))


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
    u.GroupingSet: _grouping,
    u.ContextSet: _context_set,
    u.RelationRejected: _relation_rejected,
    u.RelationAdded: _relation_added,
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
    u.ChangeAccepted: _change_accepted,
    DayForecast: _day_forecast,
    ReplanProposed: _replan,
    u.ReplanAccepted: _replan_accepted,
    u.ReplanDismissed: _replan_dismissed,
    u.ReplanReverted: _replan_reverted,
    CommitmentProposed: _commitment_proposed,
    u.CommitmentConfirmed: _commitment_confirmed,
    u.CommitmentDismissed: _commitment_dismissed,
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
    GateDecided: _gate,
    u.GateAcknowledged: _gate_seen,
}
