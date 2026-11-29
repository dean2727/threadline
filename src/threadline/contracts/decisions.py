"""One payload model per decision. Every decision is made by a deterministic
decider and stamped by the runtime with its policy version and inputs."""

from __future__ import annotations

from datetime import date
from typing import Literal

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.facts.user import CandidateKind
from threadline.contracts.registry import event_type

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


class ProposedCandidate(Frozen):
    candidate_id: str
    op: Literal["add", "update", "remove"]
    title: str | None = None
    kind: CandidateKind | None = None
    est_min: int | None = None
    links: tuple[ProposedLink, ...] = ()


class ProposedSuggestion(Frozen):
    suggestion_id: str
    kind: Literal["growth", "carryover", "dependency", "concurrent"]
    candidate_id: str | None
    target_id: str | None
    text: str
    why: str
    minutes: int


@event_type("graph.proposed", Kind.DECISION)
class GraphProposed(Payload):
    workday: date
    request_id: str
    candidates: tuple[ProposedCandidate, ...] = ()
    suggestions: tuple[ProposedSuggestion, ...] = ()


class Concession(Frozen):
    rung: int  # 1 defer intentions · 2 efficient (lower value) · 3 defer dedicated · 4 efficient (to protect)
    item: str  # candidate or suggestion ID
    text: str


@event_type("forecast.computed", Kind.DECISION)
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


class Block(Frozen):
    block_id: str
    kind: BlockKind
    title: str
    minutes: int
    objective_ids: tuple[str, ...] = ()  # candidate IDs; objectives keep the same IDs
    threads: tuple[str, ...] = ()
    lines: tuple[str, ...] = ()
    growth: tuple[str, ...] = ()  # growth-mode suggestions accepted for this block


@event_type("plan.proposed", Kind.DECISION)
class PlanProposed(Payload):
    workday: date
    blocks: tuple[Block, ...]
    concessions: tuple[Concession, ...] = ()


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
