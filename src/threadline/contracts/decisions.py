"""One payload model per decision. Every decision is made by a deterministic
decider and stamped by the runtime with its policy version and inputs."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.facts.user import CandidateKind
from threadline.contracts.registry import event_type, upcaster

DayCondition = Literal["threadline", "comparison", "development"]
BlockKind = Literal["dispatch", "deep", "batch", "development"]


@event_type("day.condition_assigned", Kind.DECISION)
class DayConditionAssigned(Payload):
    workday: date
    condition: DayCondition  # development: before the stop criteria are registered
    criteria_sha256: str | None
    draw: str  # how it was drawn, so it can be audited


@event_type("analysis.requested", Kind.DECISION)
class AnalysisRequested(Payload):
    analyzer: str
    subject: str  # what it is about: a submission, block or answer ID
    workday: date
    input_json: str  # self-contained, so the request survives a restart
    read_revisions: tuple[tuple[str, int], ...] = ()


@event_type("result.set_aside", Kind.DECISION)
class ResultSetAside(Payload):
    """Kept as evidence, but not applied: it read a revision that has since changed."""

    request_id: str
    reason: str


class ProposedLink(Frozen):
    target_id: str
    why: str
    evidence: str = ""  # verbatim transcript words; empty only in v1 records


EstimateBasis = Literal["stated", "yours", "default"]


class ProposedCandidate(Frozen):
    candidate_id: str
    op: Literal["add", "update", "remove"]
    title: str | None = None
    kind: CandidateKind | None = None
    hedge: str | None = None  # why it's optional, in the transcript's words
    checks: tuple[str, ...] = ()  # what "done" means; never separate work
    quote: str | None = None  # the transcript words it came from
    est_min: int | None = None
    est_basis: EstimateBasis | None = None  # "stated" when est_min came from the transcript
    links: tuple[ProposedLink, ...] = ()
    context: str | None = None  # the intellectual context it shares with other intentions


class ProposedRelation(Frozen):
    """Between two of today's intentions. Intellectual affinity: what they share
    or how one bears on the other, as opposed to shared files or repositories."""

    kind: Literal["informs", "depends_on"]
    source_id: str  # informs: source informs target. depends_on: source needs target first
    target_id: str
    why: str
    evidence: str = ""
    basis: Literal["stated", "inferred"] = "inferred"  # stated: your words say so


class ProposedSuggestion(Frozen):
    suggestion_id: str
    kind: Literal["growth", "carryover", "dependency", "concurrent"]
    candidate_id: str | None
    target_id: str | None
    text: str
    why: str
    minutes: int


class ProposedResearch(Frozen):
    """What reading the code found about one intention. A proposal: your own
    checks and estimate always take precedence."""

    candidate_id: str
    label: str = ""  # a short task title for the day's tree
    project: str | None = None
    involves: tuple[str, ...] = ()  # work it needs that you didn't say
    checks: tuple[str, ...] = ()  # what done means, beyond what you said
    est_min: int | None = None  # minutes of your attention
    est_why: str = ""
    looked_at: tuple[str, ...] = ()
    confidence: Literal["read", "guess"] = "guess"
    thinking: str | None = None
    develops: str | None = None
    growth_minutes: int = 0
    growth_why: str | None = None


class PlannedBlock(Frozen):
    """One block of the planner's proposed day: its intentions, in order."""

    title: str
    candidate_ids: tuple[str, ...]
    why: str = ""


@event_type("graph.proposed", Kind.DECISION, version=2)
class GraphProposed(Payload):
    workday: date
    request_id: str
    candidates: tuple[ProposedCandidate, ...] = ()
    suggestions: tuple[ProposedSuggestion, ...] = ()
    relations: tuple[ProposedRelation, ...] = ()
    needs_review: bool = False  # the grouping is uncertain: ask before trusting it
    review_note: str | None = None
    basic: bool = False  # grouped by rules, not by Claude
    # From the day planner. `planned` lists every live intention exactly once;
    # when it is set, earlier inferred relations are replaced by `relations`.
    research: tuple[ProposedResearch, ...] = ()
    planned: tuple[PlannedBlock, ...] = ()
    plan_note: str | None = None


@upcaster("graph.proposed", 1)
def _graph_v1_to_v2(data: dict) -> dict:
    # v1 candidates had no checks or quotes; an estimate in v1 was always parsed
    # from what you said, so its basis is "stated".
    cands = [{**c, "est_basis": "stated" if c.get("est_min") else None} for c in data.get("candidates", [])]
    return {**data, "candidates": cands}


class Concession(Frozen):
    rung: int  # 1 defer intentions · 2 efficient (lower value) · 3 defer dedicated · 4 efficient (to protect)
    item: str  # candidate or suggestion ID
    text: str


@event_type("forecast.computed", Kind.DECISION, version=2)
class ForecastComputed(Payload):
    workday: date
    available_min: int
    usable_min: int  # after the buffer: estimates run optimistic
    need_min: int  # after concessions
    over_min: int
    needs_choice: bool  # over, and you haven't said which intention to protect
    concessions: tuple[Concession, ...] = ()
    deferred: tuple[str, ...] = ()
    efficient: tuple[str, ...] = ()  # growth premiums dropped
    # "firm" only once you have reviewed the grouping and every estimate has a
    # basis (stated or yours). Until then the numbers are a provisional sketch.
    confidence: Literal["provisional", "firm"] = "provisional"
    reasons: tuple[str, ...] = ()
    default_estimates: tuple[str, ...] = ()  # candidates still on a default estimate


@upcaster("forecast.computed", 1)
def _forecast_v1_to_v2(data: dict) -> dict:
    return {**data, "confidence": "provisional", "reasons": ("computed before forecasts had a confidence",)}


class Block(Frozen):
    block_id: str
    kind: BlockKind
    title: str
    minutes: int
    objective_ids: tuple[str, ...] = ()  # candidate IDs; objectives keep the same IDs
    threads: tuple[str, ...] = ()
    lines: tuple[str, ...] = ()
    growth: tuple[str, ...] = ()  # growth-mode suggestions accepted for this block
    # Dispatch keeps two different things apart: an agent that finished a turn
    # (it may or may not need you) and one known to be blocked on a decision.
    agents_finished: tuple[str, ...] = ()
    agents_blocked: tuple[str, ...] = ()
    # One block is one intellectual context: it can hold several intentions.
    context: str | None = None  # the shared context's name, when there is one
    concurrent: tuple[str, ...] = ()  # of objective_ids: learning done while agents work, not timed
    why: str = ""  # the planner's reason for this block, when it proposed it
    # The engagement plan: demands from agent sessions worked here ("d:<session>"
    # or "w:<found item>"), the kind of thinking the block asks for, the items
    # in growth mode, and what to do while agents work.
    demands: tuple[str, ...] = ()
    engagement: str = ""
    growth_items: tuple[str, ...] = ()
    windows: tuple[str, ...] = ()


@event_type("plan.proposed", Kind.DECISION, version=2)
class PlanProposed(Payload):
    workday: date
    blocks: tuple[Block, ...]
    concessions: tuple[Concession, ...] = ()


@upcaster("plan.proposed", 1)
def _plan_v1_to_v2(data: dict) -> dict:
    # v1 dispatch blocks listed threads whose agent had finished a turn.
    blocks = [
        {**b, "agents_finished": b.get("threads", ())} if b.get("kind") == "dispatch" else b
        for b in data.get("blocks", [])
    ]
    return {**data, "blocks": blocks}


@event_type("prompt_policy.evaluated", Kind.DECISION)
class PromptPolicyEvaluated(Payload):
    workday: date
    prompt_event_id: str
    thread_id: str
    text_hash: str | None
    action: Literal["allow", "inject", "block"]
    growth: Literal["none", "on", "continue", "reveal", "off", "fast"]  # fast: the fast check, for this prompt
    adopt_thread: bool = False  # the block takes this thread into its context
    confirmed_switch: bool = False  # you sent the same prompt again after friction
    context: str | None = None  # injected into the agent's context
    reason: str | None = None  # shown to you when the prompt is held
    instruction: str | None = None  # the session prompt file and version used
    reveal_at: datetime | None = None  # growth mode's time box, agreed when it starts
    early_reveal: bool = False  # you asked for the answer before stating a position


@event_type("checkpoint.due", Kind.DECISION)
class CheckpointDue(Payload):
    workday: date
    block_id: str
    reason: Literal["timebox"]


@event_type("reflection.selected", Kind.DECISION)
class ReflectionSelected(Payload):
    cadence: Literal["block", "daily", "morning"]
    scope: str
    question_ids: tuple[str, ...]


@event_type("carryover.applied", Kind.DECISION)
class CarryoverApplied(Payload):
    workday: date
    carried: tuple[str, ...]
    archived: tuple[str, ...]


# --- slice 2: the work model and the attention queue ----------------------------------
@event_type("turn.assessed", Kind.DECISION)
class TurnAssessed(Payload):
    """What an agent's latest turn needs from you. Feeds the attention queue."""

    workday: date
    session_id: str
    thread_id: str
    request_id: str
    turn_at: datetime  # when the turn it read ended
    needs: str
    ask: str
    minutes: int
    effort: Literal["low", "high"]
    demand: str | None = None  # the cognitive demand; None in readings before v2
    consequential: bool = False
    context: str | None = None
    artifacts: tuple[str, ...] = ()
    agent_minutes: int | None = None
    faculties: tuple[str, ...] = ()
    urgency: Literal["low", "normal", "high"] = "normal"
    agent_waiting: bool = False
    summary: str = ""
    serves: str | None = None  # today's intention this thread works on, checked to exist
    value: Literal["none", "low", "medium", "high"] = "none"
    question: str | None = None
    knowledge: str | None = None
    mode: Literal["efficient", "growth"] = "efficient"  # suggested


@event_type("work.discovered", Kind.DECISION)
class WorkDiscovered(Payload):
    """Work an agent surfaced. Added under an intention, never changing it."""

    workday: date
    item_id: str
    title: str
    kind: Literal["task", "decision", "understand", "dependency", "risk", "follow_up"]
    minutes: int
    why: str
    demand: str | None = None
    under: str | None  # today's intention, or None: unplaced
    thread_id: str
    session_id: str


@event_type("change.proposed", Kind.DECISION)
class ChangeProposed(Payload):
    """A change to one of your intentions. It waits for you."""

    workday: date
    proposal_id: str
    candidate_id: str
    field: Literal["scope", "done_when", "estimate"]
    proposed: str
    minutes: int | None = None
    why: str
    thread_id: str | None = None


# --- slice 3: capacity and replanning -----------------------------------------------
class CommitmentRisk(Frozen):
    candidate_id: str
    title: str
    owed_to: str | None
    deadline: datetime
    finish_low: datetime  # when it lands at the earliest, in the current order
    finish_high: datetime
    chain_min: int  # its own remaining work plus what it depends on
    heads_up: str  # a message you could send, early: never sent for you


class Placement(Frozen):
    """How one new demand was fitted into the day: the six questions."""

    demand_id: str
    title: str
    engagement: str  # what kind of engagement it needs
    minutes: int  # attention it needs
    joins: str | None  # the block it joined
    overlaps_agent: str | None  # the agent window it fits, if any
    changes_feasibility: bool
    shorten_current: bool
    why: str


@event_type("opportunity.assessed", Kind.DECISION)
class OpportunityAssessed(Payload):
    """What responding to a turn could do for the person's thinking (A7)."""

    workday: date
    session_id: str
    thread_id: str
    request_id: str
    turn_at: datetime
    value: Literal["none", "low", "medium", "high"]
    faculty: str | None = None
    concept: str | None = None
    primer: str | None = None
    position_question: str | None = None
    gap_question: str | None = None
    better_question: str | None = None
    growth_minutes: int = 0
    while_agent: str | None = None
    while_agent_minutes: int = 0
    growth_area: str | None = None
    mode: Literal["efficient", "growth"] = "efficient"


@event_type("day.forecast", Kind.DECISION)
class DayForecast(Payload):
    """Whether the rest of the day still fits. Recomputed as the day moves;
    logged when its verdict or range changes."""

    workday: date
    left_min: int  # usable minutes left in today's windows
    need_low: int
    need_high: int
    status: Literal["on_track", "at_risk", "over"]
    bottleneck: Literal["none", "time", "chain"] = "none"
    risks: tuple[CommitmentRisk, ...] = ()
    calibration: float = 1.0  # how your blocks have run against their estimates
    switch_min: int = 5  # measured minutes to get back into a thread after a switch


@event_type("replan.proposed", Kind.DECISION)
class ReplanProposed(Payload):
    """The rest of the day, planned again. Waits for you: your accepted plan
    stands until you take this one."""

    workday: date
    replan_id: str
    reason: str
    blocks: tuple[Block, ...]  # every block not yet done, in order; the active one first if there is one
    concessions: tuple[Concession, ...] = ()
    deferred: tuple[str, ...] = ()
    changes: tuple[str, ...] = ()  # what differs from the plan you have, in words
    based_on: str | None = None  # the plan it would replace
    # The plan is living: an applied replan takes effect at once, stays on the
    # record with what changed and why, and can be reverted.
    applied: bool = False
    source: Literal["rules", "engagement"] = "rules"
    placements: tuple[Placement, ...] = ()
    note: str | None = None


@event_type("commitment.proposed", Kind.DECISION)
class CommitmentProposed(Payload):
    """A commitment read from something you captured. Becomes one when you confirm it."""

    workday: date
    proposal_id: str
    capture: str
    title: str
    owed_to: str | None = None
    deadline: datetime | None = None
    minutes: int = 30


# --- slice 4: the interrupt gate ------------------------------------------------
@event_type("gate.decided", Kind.DECISION)
class GateDecided(Payload):
    """The only way into the active block. Step 1 interrupts now: a commitment
    or closing window can't wait for the checkpoint. Step 2 asks you to wrap
    up at your next breakpoint. Step 3, waiting, is the default and leaves no
    event. Every push traces to one of these."""

    workday: date
    gate_id: str
    block_id: str
    step: Literal["interrupt", "wrap_up"]
    subject_id: str  # the commitment, or the agent session waiting on you
    title: str
    reason: str
    start_by: datetime  # when the work has to start to land in time


# --- slice 5: profile proposals ----------------------------------------------------
@event_type("profile.proposed", Kind.DECISION)
class ProfileProposed(Payload):
    """Something your record suggests about you, raised as a question. It
    joins your profile only if you accept it."""

    proposal_id: str
    kind: Literal["growth_area", "question"]
    area: str  # the faculty or topic, short
    text: str
    evidence: tuple[str, ...] = ()
