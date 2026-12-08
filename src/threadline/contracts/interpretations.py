"""One output model per analyzer. These are what the LLM returns (the ``*Output``
models) and the interpretation payloads that carry them into the log."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.facts.user import CandidateKind
from threadline.contracts.registry import event_type, upcaster


# --- intent parser ------------------------------------------------------------------
# v2 represents which details belong to which intention: each intention carries
# its success checks (what "done" means, not separate work), the transcript
# words it came from, and links that quote their evidence. v1 is kept so old
# logs load; an upcaster turns v1 into v2.
class LinkOut(Frozen):
    target_id: str = Field(description="ID of an unfinished item from earlier days")
    why: str = Field(description="One short clause: why this intention continues that work")
    evidence: str = Field(
        default="",
        description="Words copied verbatim from the transcript that refer to that earlier work. No evidence, no link",
    )


class IntentionOut(Frozen):
    op: Literal["add", "update", "remove"]
    ref: str = Field(description="For add: a new local label like n1. For update or remove: an existing candidate ID")
    title: str | None = Field(
        default=None, description="A concise imperative title, at most eight words, naming the outcome"
    )
    kind: CandidateKind | None = None
    hedge: str | None = Field(
        default=None,
        description="Only when kind is optional: the hedging words copied from the transcript that apply to this intention",
    )
    checks: tuple[str, ...] = Field(
        default=(),
        description="Success checks: concrete conditions, from the transcript, that define done for this intention. "
        "They are not separate work and carry no time of their own",
    )
    quote: str | None = Field(default=None, description="The transcript words this intention comes from, verbatim")
    context: str | None = Field(
        default=None,
        description="A short name for the intellectual context this intention shares with other intentions, "
        "spelled identically on each member. Leave empty when it stands alone",
    )
    est_min: int | None = Field(
        default=None, description="Minutes of the person's attention, only if the transcript states a duration"
    )
    links: tuple[LinkOut, ...] = ()


class RelationOut(Frozen):
    """How one of today's intentions bears on another."""

    kind: Literal["informs", "depends_on"] = Field(
        description="informs: understanding or finishing `source` makes `target` better. "
        "depends_on: `source` cannot properly start until `target` is done"
    )
    source: str = Field(description="A ref from this output (n1, n2, …) or an existing candidate ID")
    target: str = Field(description="A ref from this output or an existing candidate ID")
    why: str = Field(description="The reason, in under 15 words")
    evidence: str = Field(
        default="", description="If the person said so themselves: their words, verbatim. Empty when you inferred it"
    )


class IntentOutput(Frozen):
    intentions: tuple[IntentionOut, ...]
    relations: tuple[RelationOut, ...] = ()
    needs_review: bool = Field(
        default=False, description="True if you are unsure where one intention ends and the next begins"
    )
    review_note: str | None = Field(default=None, description="If needs_review: the doubt, in under 20 words")


@event_type("intent.parsed", Kind.INTERPRETATION, version=2)
class IntentParsed(Payload):
    request_id: str
    intentions: tuple[IntentionOut, ...]
    relations: tuple[RelationOut, ...] = ()
    needs_review: bool = False
    review_note: str | None = None
    basic: bool = False  # produced by the rule-based fallback, not by Claude


class LinkOutV1(Frozen):
    target_id: str
    why: str


class CandidateOpV1(Frozen):
    op: Literal["add", "update", "remove"]
    ref: str
    title: str | None = None
    kind: CandidateKind | None = None
    est_min: int | None = None
    links: tuple[LinkOutV1, ...] = ()


@event_type("intent.parsed", Kind.INTERPRETATION, version=1)
class IntentParsedV1(Payload):
    request_id: str
    ops: tuple[CandidateOpV1, ...]


@upcaster("intent.parsed", 1)
def _intent_v1_to_v2(data: dict) -> dict:
    # v1 had no checks, quotes or link evidence; its links keep an empty
    # evidence field, which records that none was given.
    return {"request_id": data["request_id"], "intentions": data.get("ops", [])}


# --- day planner ---------------------------------------------------------------------
# Reads the code an intention is about, then sizes it. What you said is usually
# shorter than the work: the planner names what else is involved, what done
# means, and how much of your attention it takes, and proposes the day's blocks.
class ResearchOut(Frozen):
    id: str = Field(description="The intention's ID, copied from the input")
    label: str = Field(
        default="",
        description="The task as a node in the day's tree: an imperative of two to five words, "
        "specific enough to tell apart from the day's other tasks",
    )
    title: str | None = Field(
        default=None,
        description="Only when the current title is not a usable name for the work (a sentence fragment, a "
        "transcription artefact, a whole spoken sentence): an imperative of at most eight words. Otherwise null",
    )
    leave_out: bool = Field(
        default=False,
        description="True only when this entry is not work at all: a fragment of a sentence that belongs to another "
        "intention, or an exact duplicate of one. Say which in minutes_why",
    )
    project: str | None = Field(
        default=None, description="The project from the input this work happens in, by its name. Null if none fits"
    )
    involves: tuple[str, ...] = Field(
        default=(),
        description="Work this needs that the person did not say, found by reading the code: at most four items, "
        "each under 14 words, each naming the concrete thing (a file, a migration, a test, a caller)",
    )
    done_when: tuple[str, ...] = Field(
        default=(),
        description="What done means: at most three conditions someone could check, each under 16 words. "
        "Do not repeat a check the intention already has",
    )
    minutes: int = Field(description="Minutes of the person's own attention to finish it, with agents doing the typing")
    minutes_why: str = Field(description="Why that many, in under 25 words, naming what drives it")
    looked_at: tuple[str, ...] = Field(
        default=(), description="Up to five paths you actually opened, relative to the project folder"
    )
    confidence: Literal["read", "guess"] = Field(
        description="read: you opened the relevant code. guess: you could not find or read it"
    )


class PlannedBlockOut(Frozen):
    title: str = Field(description="At most five words naming what this block is about")
    intentions: tuple[str, ...] = Field(description="Intention IDs worked in this block, in the order to do them")
    why: str = Field(description="Why these belong together, or why this one stands alone, in under 20 words")


class PlannerOutput(Frozen):
    intentions: tuple[ResearchOut, ...]
    relations: tuple[RelationOut, ...] = ()
    blocks: tuple[PlannedBlockOut, ...] = ()
    note: str | None = Field(
        default=None, description="One sentence the person should know about the day as a whole, or null"
    )


@event_type("day.planned", Kind.INTERPRETATION)
class DayPlanned(Payload):
    request_id: str
    intentions: tuple[ResearchOut, ...] = ()
    relations: tuple[RelationOut, ...] = ()
    blocks: tuple[PlannedBlockOut, ...] = ()
    note: str | None = None
    basic: bool = False  # no Claude available: nothing was read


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
