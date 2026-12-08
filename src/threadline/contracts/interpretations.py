"""One output model per analyzer. These are what the LLM returns (the ``*Output``
models) and the interpretation payloads that carry them into the log."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.facts.user import CandidateKind
from threadline.contracts.registry import event_type, upcaster

# --- the vocabulary of intellectual work ------------------------------------------------
# What a response demands of you, as thinking rather than as a task. The queue,
# the engagement plan and growth mode all key on this, not on "needs".
Demand = Literal["none", "approve", "review", "position", "understand_first", "tradeoff", "gap", "external"]
DEMAND_TEXT = (
    "none: nothing for the person to do. approve: a routine go-ahead. review: check a result. "
    "position: a call where the person should form their own view before seeing the agent's. "
    "understand_first: an unfamiliar concept must be understood before they can respond well. "
    "tradeoff: weigh architectural or design trade-offs with lasting consequences. "
    "gap: the reply exposes something the person may not know they don't understand. "
    "external: someone outside the session must be contacted or waited on"
)
# The kind of thinking an intention involves, for the day planner.
Thinking = Literal["directing", "design", "investigation", "learning", "review", "communication"]
# Faculties are a fixed vocabulary so that counts over weeks mean something.
Faculty = Literal[
    "weighing trade-offs",
    "system design",
    "reading code critically",
    "debugging and diagnosis",
    "data modelling",
    "testing and verification",
    "performance reasoning",
    "security reasoning",
    "statistical reasoning",
    "product judgment",
    "learning a new concept",
    "explaining and writing",
    "framing questions",
]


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
    # v3: what kind of thinking it is, and what it could develop.
    thinking: Thinking | None = Field(
        default=None,
        description="directing: steering agents through known work; design: shaping a solution with trade-offs; "
        "investigation: finding out why; learning: understanding something new; review: judging work done; "
        "communication: writing or talking to people",
    )
    develops: Faculty | None = Field(default=None, description="The faculty doing this well exercises most, or null")
    growth_minutes: int = Field(
        default=0,
        description="Extra minutes if the person reasons the key decisions through themselves first (growth mode). "
        "0 for routine work",
    )
    growth_why: str | None = Field(
        default=None, description="When growth_minutes is above 0: the decision worth owning, in under 15 words"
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
    missing_faculty: Faculty | None = Field(
        default=None, description="The one faculty the missing points most point to, or null when nothing is missing"
    )


@event_type("explain_back.graded", Kind.INTERPRETATION)
class ExplainBackGraded(Payload):
    request_id: str
    answer_id: str
    reference: str
    missing: tuple[str, ...]
    score: int
    missing_faculty: str | None = None


# --- turn reader (slice 2) ------------------------------------------------------------
# One reading of one agent turn: what it needs from you (the demand analyzer),
# work it surfaced (the change detector), where the thread stands (the context
# summary) and what it offers your understanding (the opportunity analyzer).
# One call does all four, so each turn costs one request.
Needs = Literal["nothing", "confirm", "review", "judgment", "learn", "external"]


class FoundOut(Frozen):
    title: str = Field(description="The new piece of human work, as an imperative of at most eight words")
    kind: Literal["task", "decision", "understand", "dependency", "risk", "follow_up"] = Field(
        description="decision: a call only they can make; understand: something they must understand before the "
        "work can go well; dependency: something that must happen first; risk: a problem they should look at; "
        "follow_up: a later step the agent recommends; task: anything else (legacy)"
    )
    demand: Demand | None = Field(default=None, description="What it will demand of the person. " + DEMAND_TEXT)
    under: str | None = Field(
        default=None, description="ID of the person's intention for today this belongs under, or null if none fits"
    )
    minutes: int = Field(default=15, description="Minutes of the person's attention it needs, not the agent's time")
    why: str = Field(description="One short clause: what in the turn surfaced it")


class ChangeOut(Frozen):
    intention_id: str = Field(description="ID of the person's intention this would change")
    field: Literal["scope", "done_when", "estimate"] = Field(
        description="scope: it covers more or different work; done_when: what counts as finished changes; "
        "estimate: it will take clearly longer or shorter than planned"
    )
    proposed: str = Field(description="The change, stated as it would read, in one sentence")
    minutes: int | None = Field(default=None, description="For estimate: the new total minutes of attention")
    why: str = Field(description="One short clause: the evidence in the turn")


class TurnOutput(Frozen):
    needs: Needs = Field(
        description="What the latest reply needs from the person. nothing: the agent is still working or the reply "
        "needs no action; confirm: approve or say go; review: look over results; judgment: weigh options and decide; "
        "learn: understand something first before they can respond well; external: wait on or contact someone else"
    )
    ask: str = Field(description="What the person should do next, as an imperative of at most twelve words")
    minutes: int = Field(description="Minutes of the person's attention that next step needs")
    effort: Literal["low", "high"] = Field(description="high when it needs sustained reasoning")
    faculties: tuple[str, ...] = Field(
        default=(), description="At most three faculties it exercises, such as 'weigh trade-offs' or 'read code'"
    )
    urgency: Literal["low", "normal", "high"] = Field(
        description="high only if the agent is blocked on the person or a deadline depends on it"
    )
    agent_waiting: bool = Field(description="True when the agent stopped to wait for the person's answer")
    summary: str = Field(
        description="Where this thread stands, in at most two sentences, for someone returning to it cold"
    )
    serves: str | None = Field(
        default=None, description="ID of the person's intention for today this thread is working on, or null"
    )
    found: tuple[FoundOut, ...] = Field(
        default=(), description="Human work this turn newly surfaced that is not already one of today's intentions"
    )
    changes: tuple[ChangeOut, ...] = Field(
        default=(), description="Ways this turn suggests one of today's intentions should change. Usually empty"
    )
    value: Literal["none", "low", "medium", "high"] = Field(
        description="How much responding well would develop the person's own understanding. Few are high"
    )
    question: str | None = Field(
        default=None,
        description="When value is medium or high: one question to reason through before reading the agent's answer",
    )
    knowledge: str | None = Field(
        default=None, description="Background that would help the person engage with this reply, in one sentence"
    )
    # v2: the cognitive demand, the intellectual context and the artifacts
    # (for affinity), and how long the agent works once answered (agent windows).
    demand: Demand | None = Field(default=None, description="What the reply demands of the person. " + DEMAND_TEXT)
    consequential: bool = Field(
        default=False, description="True when the call is hard to undo or shapes later work: never rubber-stamp it"
    )
    context: str | None = Field(
        default=None,
        description="The intellectual context, two to five words, reusing a name from the input when one fits",
    )
    artifacts: tuple[str, ...] = Field(
        default=(), description="Up to five files, modules or documents the turn is about, as paths or names"
    )
    agent_minutes: int | None = Field(
        default=None, description="Minutes the agent will likely work once the person answers, or null if unknown"
    )


@event_type("turn.read", Kind.INTERPRETATION)
class TurnRead(Payload):
    request_id: str
    session_id: str
    reading: TurnOutput


# --- opportunity reader (A7) ----------------------------------------------------------------
# The second half of reading a turn: what responding to it could do for the
# person's understanding. It never decides fit; the engagement plan does.
class OpportunityOutput(Frozen):
    value: Literal["none", "low", "medium", "high"] = Field(
        description="How much responding well would develop the person's own thinking. Few are high"
    )
    faculty: Faculty | None = Field(default=None, description="The one faculty responding well exercises most")
    concept: str | None = Field(
        default=None, description="The specific concept or technique worth understanding here, in under eight words"
    )
    primer: str | None = Field(
        default=None,
        description="What to understand first, taught in two to four plain sentences, concrete to this turn. "
        "Required when the demand is understand_first or gap",
    )
    position_question: str | None = Field(
        default=None, description="A question to reason through before reading the agent's conclusion, or null"
    )
    gap_question: str | None = Field(
        default=None,
        description="A question the person could ask themselves to check their understanding: never a diagnosis",
    )
    better_question: str | None = Field(
        default=None, description="What would make their next prompt to the agent sharper, in one sentence"
    )
    growth_minutes: int = Field(
        default=0, description="Extra minutes of the person's attention that reasoning it through first takes"
    )
    while_agent: str | None = Field(
        default=None,
        description="Something to study or think through while the agent works, in the same context, "
        "as an imperative of at most twelve words",
    )
    while_agent_minutes: int = Field(default=0, description="Minutes that takes")
    growth_area: str | None = Field(
        default=None, description="Which of the person's growth areas this touches, copied exactly, or null"
    )


@event_type("opportunity.read", Kind.INTERPRETATION)
class OpportunityRead(Payload):
    request_id: str
    session_id: str
    reading: OpportunityOutput


# --- engagement planner --------------------------------------------------------------------
# Shapes the rest of the day as engagement with ideas: which demands belong
# together, what kind of thinking each block is, which items get growth mode,
# and what to do while agents work. Rules then check it fits and that
# commitments land; the LLM never decides capacity.
class EngagementItemOut(Frozen):
    id: str = Field(description="An intention ID or a demand ID, copied from the input")
    mode: Literal["efficient", "growth"] = Field(
        description="growth: the person reasons it through before seeing the agent's answer"
    )


class EngagementBlockOut(Frozen):
    title: str = Field(description="At most six words naming the intellectual context")
    kind: Literal["dispatch", "deep", "batch", "development"]
    engagement: str = Field(description="The kind of thinking this block asks for, in under twelve words")
    items: tuple[EngagementItemOut, ...] = Field(description="What is worked here, in order")
    while_agents: tuple[str, ...] = Field(
        default=(), description="Up to three things to study or think through while agents work in this block"
    )
    why: str = Field(description="Why these belong together, in under twenty words")


class PlacementOut(Frozen):
    id: str = Field(description="A demand ID from new_demands")
    engagement: str = Field(description="What kind of engagement it needs, in under ten words")
    joins: str | None = Field(default=None, description="The title of the block it joins, or null")
    overlaps_agent: str | None = Field(
        default=None, description="The agent window it fits in, by thread, when it can be done while an agent works"
    )
    changes_feasibility: bool = Field(description="True when it makes the rest of the day not fit")
    shorten_current: bool = Field(
        description="True only when it serves a commitment or closing window that can't wait for the current block"
    )
    why: str = Field(description="In under twenty words")


class EngagementOutput(Frozen):
    blocks: tuple[EngagementBlockOut, ...]
    placements: tuple[PlacementOut, ...] = ()
    note: str | None = Field(default=None, description="One sentence about the shape of the rest of the day, or null")


@event_type("engagement.planned", Kind.INTERPRETATION)
class EngagementPlanned(Payload):
    request_id: str
    workday: date
    plan: EngagementOutput
    basic: bool = False  # the rule baseline, not Claude


# --- capture reader (slice 3) ------------------------------------------------------------
class CaptureOutput(Frozen):
    commitment: bool = Field(
        description="True only if someone else depends on the person delivering something by a time"
    )
    title: str = Field(default="", description="What is owed, as an imperative of at most eight words")
    owed_to: str | None = Field(default=None, description="Who depends on it, by name as written")
    deadline: str | None = Field(
        default=None, description="When it is due, as local time HH:MM today, or YYYY-MM-DD HH:MM; null if unstated"
    )
    minutes: int = Field(default=30, description="Minutes of the person's own attention it needs")


@event_type("capture.read", Kind.INTERPRETATION)
class CaptureRead(Payload):
    request_id: str
    reading: CaptureOutput


# --- question-quality judge (slice 5) ----------------------------------------------
class QuestionGrade(Frozen):
    n: int = Field(description="The number of the prompt, as given")
    quote: str = Field(description="The prompt's first words, at most ten, verbatim")
    score: int = Field(
        ge=1,
        le=4,
        description="1 hands the problem over, 2 asks for an answer, 3 brings their own view or constraints, "
        "4 frames a testable hypothesis or a trade-off",
    )
    strength: str = Field(default="", description="What the question does well, in at most twelve words, or empty")
    sharper: str = Field(default="", description="The same question asked better, in their voice, or empty if it's a 4")


class QuestionsOutput(Frozen):
    grades: tuple[QuestionGrade, ...] = ()
    pattern: str = Field(default="", description="One observation about the day's questions, as an observation")


@event_type("questions.judged", Kind.INTERPRETATION)
class QuestionsJudged(Payload):
    request_id: str
    workday: date
    grades: tuple[QuestionGrade, ...]
    pattern: str
