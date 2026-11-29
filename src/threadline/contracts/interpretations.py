"""One output model per analyzer. These are what the LLM returns (the ``*Output``
models) and the interpretation payloads that carry them into the log."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.facts.user import CandidateKind
from threadline.contracts.registry import event_type


# --- intent parser ------------------------------------------------------------------
class LinkOut(Frozen):
    target_id: str = Field(description="ID of an unfinished item from earlier days")
    why: str = Field(description="One short clause: why this intention continues that work")


class CandidateOp(Frozen):
    op: Literal["add", "update", "remove"]
    ref: str = Field(description="For add: a new local label like n1. For update or remove: an existing candidate ID")
    title: str | None = Field(default=None, description="Short imperative title, in the person's own words")
    kind: CandidateKind | None = None
    est_min: int | None = Field(default=None, description="Minutes of the person's own attention, if stated or obvious")
    links: tuple[LinkOut, ...] = ()


class IntentOutput(Frozen):
    ops: tuple[CandidateOp, ...]


@event_type("intent.parsed", Kind.INTERPRETATION)
class IntentParsed(Payload):
    request_id: str
    ops: tuple[CandidateOp, ...]


# --- plan proposer -------------------------------------------------------------------
class SuggestionOut(Frozen):
    kind: Literal["growth", "carryover", "dependency", "concurrent"]
    candidate_id: str | None = Field(default=None, description="The candidate this attaches to, if any")
    target_id: str | None = Field(default=None, description="For carryover: the unfinished item's ID")
    text: str = Field(description="What is suggested, in under 12 words")
    why: str = Field(description="Why, in under 15 words")
    minutes: int = Field(default=0, description="Extra minutes of the person's attention this adds")


class PlanOutput(Frozen):
    suggestions: tuple[SuggestionOut, ...]


@event_type("plan.drafted", Kind.INTERPRETATION)
class PlanDrafted(Payload):
    request_id: str
    suggestions: tuple[SuggestionOut, ...]


# --- block exercise ---------------------------------------------------------------------
class ExerciseOutput(Frozen):
    question: str = Field(description="One question that makes the person reason about this block's actual work")


@event_type("exercise.generated", Kind.INTERPRETATION)
class ExerciseGenerated(Payload):
    request_id: str
    block_id: str
    question: str


# --- explain-back grader ------------------------------------------------------------------
class GradeOutput(Frozen):
    reference: str = Field(description="What the record shows, in 2-4 sentences, for the person to compare against")
    missing: tuple[str, ...] = Field(default=(), description="Important points absent from the answer")
    score: int = Field(
        ge=0, le=4, description="0 none, 1 recognises, 2 main ideas, 3 defends trade-offs, 4 generalises"
    )


@event_type("explain_back.graded", Kind.INTERPRETATION)
class ExplainBackGraded(Payload):
    request_id: str
    answer_id: str
    reference: str
    missing: tuple[str, ...]
    score: int
