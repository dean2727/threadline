"""Your inputs, as facts. Every one carries a client-made action ID, which is its
source identity: a double press or a retry after a refresh appends nothing."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.registry import event_type

CandidateKind = Literal["intention", "commitment", "optional", "development"]


class Window(Frozen):
    start: str  # "09:15", local time
    end: str


# --- intake --------------------------------------------------------------------
@event_type("intake.started", Kind.FACT)
class IntakeStarted(Payload):
    workday: date


@event_type("intake.windows_set", Kind.FACT)
class WindowsSet(Payload):
    workday: date
    windows: tuple[Window, ...]


@event_type("intake.submitted", Kind.FACT)
class IntakeSubmitted(Payload):
    workday: date
    submission_id: str  # created by the client when the draft starts
    transcript: str  # the final, edited transcript


# --- corrections on the graph, before acceptance ---------------------------------
@event_type("link.rejected", Kind.FACT)
class LinkRejected(Payload):
    workday: date
    candidate_id: str
    target_id: str


@event_type("candidate.kind_changed", Kind.FACT)
class CandidateKindChanged(Payload):
    workday: date
    candidate_id: str
    kind: CandidateKind


@event_type("candidate.edited", Kind.FACT)
class CandidateEdited(Payload):
    workday: date
    candidate_id: str
    title: str | None = None
    est_min: int | None = None


class Group(Frozen):
    """One intention as you grouped it. Its checks define done; they are not
    separate work and carry no time of their own."""

    candidate_id: str  # an existing candidate, or a new ID the client made
    title: str
    kind: CandidateKind = "intention"
    checks: tuple[str, ...] = ()
    est_min: int | None = None  # minutes you set; None keeps any existing estimate


@event_type("grouping.set", Kind.FACT)
class GroupingSet(Payload):
    """Your grouping of today's intentions: authoritative over any proposal.
    Candidates not listed are removed. Sending the proposal back unchanged is
    how you confirm it."""

    workday: date
    groups: tuple[Group, ...]


@event_type("context.set", Kind.FACT)
class ContextSet(Payload):
    """You placed an intention in a shared context, or on its own (None)."""

    workday: date
    candidate_id: str
    context: str | None


@event_type("planning.requested", Kind.FACT)
class PlanningRequested(Payload):
    """You asked for today's intentions to be sized from your code (again)."""

    workday: date


@event_type("relation.rejected", Kind.FACT)
class RelationRejected(Payload):
    """These two intentions don't bear on each other, whatever was proposed."""

    workday: date
    source_id: str
    target_id: str


@event_type("relation.added", Kind.FACT)
class RelationAdded(Payload):
    workday: date
    kind: Literal["informs", "depends_on"]
    source_id: str
    target_id: str


@event_type("candidate.removed", Kind.FACT)
class CandidateRemoved(Payload):
    workday: date
    candidate_id: str


@event_type("suggestion.accepted", Kind.FACT)
class SuggestionAccepted(Payload):
    workday: date
    suggestion_id: str


@event_type("suggestion.dismissed", Kind.FACT)
class SuggestionDismissed(Payload):
    workday: date
    suggestion_id: str


@event_type("carryover.decided", Kind.FACT)
class CarryoverDecided(Payload):
    workday: date
    objective_id: str
    decision: Literal["carry", "drop"]


@event_type("protection.chosen", Kind.FACT)
class ProtectionChosen(Payload):
    """When the day doesn't fit: the one intention to protect."""

    workday: date
    candidate_id: str


@event_type("plan.accepted", Kind.FACT)
class PlanAccepted(Payload):
    workday: date
    plan_id: str  # the plan.proposed decision accepted, with its concessions
    candidate_ids: tuple[str, ...]


# --- during the day ----------------------------------------------------------------
@event_type("block.started", Kind.FACT)
class BlockStarted(Payload):
    workday: date
    block_id: str


@event_type("checkpoint.opened", Kind.FACT)
class CheckpointOpened(Payload):
    workday: date
    block_id: str


@event_type("checkpoint.completed", Kind.FACT)
class CheckpointCompleted(Payload):
    workday: date
    block_id: str
    outcome: Literal["finished", "unfinished"]
    resume_note: str | None = None
    # For a block holding several intentions: the ones you finished. None means
    # the outcome applies to the block's single intention.
    completed_ids: tuple[str, ...] | None = None


@event_type("mode.toggled", Kind.FACT)
class ModeToggled(Payload):
    thread_id: str
    on: bool
    via: Literal["cli", "ui"]


@event_type("capture.added", Kind.FACT)
class CaptureAdded(Payload):
    workday: date
    text: str


@event_type("objective.completed", Kind.FACT)
class ObjectiveCompleted(Payload):
    objective_id: str


@event_type("objective.abandoned", Kind.FACT)
class ObjectiveAbandoned(Payload):
    objective_id: str


# --- reflection and the end of the day ------------------------------------------
Cadence = Literal["block", "daily", "morning", "moment", "weekly", "monthly"]


@event_type("reflection.answered", Kind.FACT)
class ReflectionAnswered(Payload):
    """Stored as given. Any LLM reading of it is a separate interpretation."""

    question_id: str  # versioned: changing the wording makes a new ID
    cadence: Cadence
    scope: str  # the block ID, or the workday
    choice: int | None = None  # index into the question's scale
    text: str | None = None


@event_type("reflection.skipped", Kind.FACT)
class ReflectionSkipped(Payload):
    question_id: str
    cadence: Cadence
    scope: str


@event_type("evening.started", Kind.FACT)
class EveningStarted(Payload):
    workday: date


@event_type("day.closed", Kind.FACT)
class DayClosed(Payload):
    workday: date


@event_type("criteria.registered", Kind.FACT)
class CriteriaRegistered(Payload):
    """Starts the experiment: days before this are development days."""

    path: str
    sha256: str


# --- slice 2: the queue, discovered work and proposed changes ---------------------
@event_type("change.accepted", Kind.FACT)
class ChangeAccepted(Payload):
    workday: date
    proposal_id: str


@event_type("change.dismissed", Kind.FACT)
class ChangeDismissed(Payload):
    workday: date
    proposal_id: str


@event_type("work.settled", Kind.FACT)
class WorkSettled(Payload):
    """A discovered item: done, or not real work."""

    workday: date
    item_id: str
    status: Literal["done", "not_real"]


@event_type("queue.cleared", Kind.FACT)
class QueueCleared(Payload):
    """You handled what a session needed without prompting it."""

    session_id: str


# --- slice 3: replanning and commitments -----------------------------------------
@event_type("replan.accepted", Kind.FACT)
class ReplanAccepted(Payload):
    workday: date
    replan_id: str


@event_type("replan.dismissed", Kind.FACT)
class ReplanDismissed(Payload):
    workday: date
    replan_id: str


@event_type("replan.reverted", Kind.FACT)
class ReplanReverted(Payload):
    """You put back the plan an applied revision replaced. Rejecting a
    recommendation: the same revision is not applied again."""

    workday: date
    replan_id: str


@event_type("commitment.confirmed", Kind.FACT)
class CommitmentConfirmed(Payload):
    """Yours: a commitment, joining today's plan. Fields you corrected override the reading."""

    workday: date
    proposal_id: str
    title: str | None = None
    deadline: datetime | None = None
    minutes: int | None = None


@event_type("commitment.dismissed", Kind.FACT)
class CommitmentDismissed(Payload):
    workday: date
    proposal_id: str


# --- slice 4: the gate --------------------------------------------------------------
@event_type("gate.acknowledged", Kind.FACT)
class GateAcknowledged(Payload):
    """You saw what the gate raised, and acted or chose not to."""

    workday: date
    gate_id: str


# --- slice 5: your labels, and your profile ----------------------------------------
@event_type("opportunity.rated", Kind.FACT)
class OpportunityRated(Payload):
    """Your label on a turn reading: was it worth reasoning through first?"""

    session_id: str
    request_id: str
    worth: bool


@event_type("judgment.rated", Kind.FACT)
class JudgmentRated(Payload):
    """Your label on one grade of the question judge: fair or not."""

    request_id: str
    n: int
    agree: bool


@event_type("profile.accepted", Kind.FACT)
class ProfileAccepted(Payload):
    proposal_id: str


@event_type("profile.dismissed", Kind.FACT)
class ProfileDismissed(Payload):
    proposal_id: str
