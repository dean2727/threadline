"""One payload model per decision. Every decision is made by a deterministic
decider and stamped by the runtime with its policy version and inputs."""

from __future__ import annotations

from datetime import date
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
    growth: Literal["none", "on", "continue", "reveal", "off"]
    adopt_thread: bool = False  # the block takes this thread into its context
    confirmed_switch: bool = False  # you sent the same prompt again after friction
    context: str | None = None  # injected into the agent's context
    reason: str | None = None  # shown to you when the prompt is held
    instruction: str | None = None  # the session prompt file and version used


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
