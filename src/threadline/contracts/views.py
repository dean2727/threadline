"""Read models the UI API serves. The UI's TypeScript types are generated from
these (``make gen``), never written by hand. Every proposed item says where it
came from: ``origin`` "you" draws a solid border, "proposed" a dashed one."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class QuestionView(BaseModel):
    id: str
    text: str
    scale: list[str] = []
    kind: str = "choice"
    only_if: str | None = None


class AnswerView(BaseModel):
    choice: int | None = None
    text: str | None = None
    skipped: bool = False


class LinkView(BaseModel):
    target_id: str
    title: str
    why: str
    evidence: str  # your words that refer to the earlier work


class ResearchView(BaseModel):
    """What reading your code found about one intention. A proposal."""

    project: str | None
    label: str = ""
    involves: list[str]  # work it needs that you didn't say
    checks: list[str]  # the done conditions it proposed
    est_min: int | None
    est_why: str
    looked_at: list[str]
    confidence: Literal["read", "guess"]


class IntentionView(BaseModel):
    id: str
    title: str
    label: str = ""  # the short task title its node in the day's tree shows
    kind: str
    est_min: int
    origin: Literal["you", "proposed"]  # "you" once you've edited it or confirmed the grouping
    links: list[LinkView]
    checks: list[str] = []  # what "done" means; not separate work, no time of their own
    quote: str | None = None  # the words it came from
    hedge: str | None = None  # why it's tentative, in your words
    est_basis: Literal["yours", "stated", "researched", "default"] = "default"
    research: ResearchView | None = None  # None: nothing has read the code for it yet
    relates: list[str] = []  # "informs X", "after Y": how it bears on other intentions
    context: str | None = None  # the shared context's name, if it has one
    in_agent_windows: bool = False  # learning placed while agents work; takes no scheduled time
    growth_min: int = 0
    deferred: bool = False
    efficient: bool = False


class ContextView(BaseModel):
    """Intentions that share an intellectual context: one block."""

    name: str | None
    ids: list[str]


class RelationView(BaseModel):
    kind: Literal["informs", "depends_on"]
    source_id: str
    target_id: str
    source_title: str
    target_title: str
    why: str
    evidence: str
    basis: Literal["stated", "inferred"]
    origin: Literal["you", "proposed"]


class SuggestionView(BaseModel):
    id: str
    kind: str
    candidate_id: str | None
    text: str
    why: str
    minutes: int
    status: str


class UnfinishedView(BaseModel):
    id: str
    title: str
    kind: str
    resume_note: str | None
    created_on: date
    deferrals: int
    linked: bool
    decision: str | None  # carry or drop, if you chose


class AnalysisView(BaseModel):
    pending: list[str]  # analyzers still running
    fallback: list[str]  # analyzers that ran without Claude
    set_aside: int
    failed: list[str] = []  # analyzers whose latest run failed


class ConcessionView(BaseModel):
    rung: int
    text: str


class ForecastView(BaseModel):
    available_min: int
    usable_min: int
    need_min: int
    over_min: int
    needs_choice: bool
    concessions: list[ConcessionView]
    confidence: Literal["provisional", "firm"] = "provisional"
    reasons: list[str] = []
    default_estimates: int = 0


class BlockView(BaseModel):
    block_id: str
    kind: str
    title: str
    minutes: int
    lines: list[str]
    state: Literal["done", "active", "next", "later"]
    started_at: datetime | None = None
    minutes_left: int | None = None
    due: bool = False
    threads: list[str] = []
    outcome: str | None = None
    context: str | None = None
    items: list[str] = []  # the intentions worked in this block, in order
    in_agent_windows: list[str] = []  # learning for while agents work
    item_ids: list[str] = []  # the same intentions, by ID
    window_ids: list[str] = []
    why: str = ""  # why these belong in one block, when the planner proposed it
    agents_finished: list[str] = []  # finished a turn; may or may not need you
    agents_blocked: list[str] = []  # known to be waiting on a decision


class ExplainBackView(BaseModel):
    scope: str  # the workday being explained
    asked: str
    answered: bool
    answer: AnswerView | None = None
    grading: Literal["none", "pending", "waiting_for_credentials", "done", "failed"] = "none"
    reference: str | None = None
    missing: list[str] = []


class CheckpointItem(BaseModel):
    id: str
    title: str


class CheckpointView(BaseModel):
    block_id: str
    title: str
    kind: str
    question_ids: list[str]
    exercise: str | None
    exercise_pending: bool
    answers: dict[str, AnswerView]
    items: list[CheckpointItem] = []  # the block's intentions, when it holds more than one


class TranscriptView(BaseModel):
    submission_id: str
    text: str


class TodayView(BaseModel):
    workday: date
    now: datetime | None
    condition: str | None
    phase: Literal["morning", "comparison", "intake", "day", "checkpoint", "evening", "closed"]
    llm_configured: bool
    explain_back: ExplainBackView | None
    morning_answers: dict[str, AnswerView]
    windows: list[dict[str, str]]
    submissions: int
    transcripts: list[TranscriptView]
    grouping_reviewed: bool
    needs_review: bool
    review_note: str | None
    basic: bool  # grouped by rules, not by Claude
    planned: bool = False  # the blocks come from the planner having read your code
    plan_note: str | None = None
    intentions: list[IntentionView]
    contexts: list[ContextView]  # every intention appears in exactly one, in display order
    relations: list[RelationView]
    suggestions: list[SuggestionView]
    unfinished: list[UnfinishedView]
    protection: str | None
    analysis: AnalysisView
    forecast: ForecastView | None
    plan_id: str | None
    accepted: bool
    blocks: list[BlockView]
    active: BlockView | None
    checkpoint: CheckpointView | None
    evening_question_ids: list[str]
    evening_answers: dict[str, AnswerView]
    captures: list[str]
    growth_threads: list[str]
    questions: dict[str, QuestionView]
    status_line: str
