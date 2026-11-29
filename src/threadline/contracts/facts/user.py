"""Your inputs, as facts. Every one carries a client-made action ID, which is its
source identity: a double press or a retry after a refresh appends nothing."""

from __future__ import annotations

from datetime import date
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
Cadence = Literal["block", "daily", "morning", "moment", "weekly"]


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
