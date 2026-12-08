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


class FoundView(BaseModel):
    """Work an agent surfaced, under one of your intentions or unplaced."""

    id: str
    title: str
    kind: str
    minutes: int
    why: str
    under: str | None
    thread: str
    status: str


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
    found: list[FoundView] = []  # work agents surfaced under it
    deadline: datetime | None = None  # a commitment's, when it has one
    owed_to: str | None = None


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


class RiskView(BaseModel):
    """A commitment due today that may not land in time."""

    id: str
    title: str
    owed_to: str | None
    deadline: datetime
    finish_low: datetime
    finish_high: datetime
    heads_up: str  # a message you can send; nothing is sent for you
    chain_bound: bool  # its own chain of work can't fit: only renegotiating helps


class DayForecastView(BaseModel):
    """The running forecast once the day is under way, as a range."""

    left_min: int
    need_low: int
    need_high: int
    status: Literal["on_track", "at_risk", "over"]
    bottleneck: Literal["none", "time", "chain"]
    risks: list[RiskView]
    calibration: float
    switch_min: int


class ReplanBlockView(BaseModel):
    kind: str
    title: str
    minutes: int
    items: list[str]


class ReplanView(BaseModel):
    """An updated rest-of-day, waiting for you. Your plan stands until you take it."""

    id: str
    reason: str
    changes: list[str]
    concessions: list[ConcessionView]
    blocks: list[ReplanBlockView]


class CommitmentView(BaseModel):
    """A commitment read from something you parked. It joins the day when you confirm it."""

    id: str
    capture: str
    title: str
    owed_to: str | None
    deadline: datetime | None
    minutes: int


class GateView(BaseModel):
    """What the gate raised in the active block. Only "interrupt" is pushed."""

    id: str
    step: Literal["interrupt", "wrap_up"]
    title: str
    reason: str
    start_by: datetime


class DemandView(BaseModel):
    """Something an agent session needs from your thinking, as a node in the day."""

    id: str
    thread: str
    title: str
    demand: str  # approve, review, position, understand_first, tradeoff, gap, external
    minutes: int
    consequential: bool
    agent_waiting: bool
    mode: str  # efficient or growth, as planned
    context: str | None
    concept: str | None = None
    value: str = "none"


class AgentView(BaseModel):
    """An agent working now, and what to think about while it does."""

    thread: str
    minutes_left: int
    expected_min: int
    serves: str | None  # the intention, by title
    context: str | None
    while_you_wait: str | None


class PlacementView(BaseModel):
    title: str
    engagement: str
    minutes: int
    joins: str | None
    overlaps_agent: str | None
    changes_feasibility: bool
    shorten_current: bool
    why: str


class RevisionView(BaseModel):
    """A change Threadline made to the living plan, on the record."""

    id: str
    at: datetime
    reason: str
    source: str  # rules or engagement
    changes: list[str]
    note: str | None
    placements: list[PlacementView]
    concessions: list[ConcessionView] = []
    reverted: bool
    latest: bool  # only the latest can be put back


class MomentView(BaseModel):
    """A one-tap question about something you just did."""

    id: str
    question_id: str
    kind: str
    thread: str | None
    at: datetime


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
    engagement: str = ""  # the kind of thinking the block asks for
    demands: list[DemandView] = []  # what agents need from you, worked here
    windows: list[str] = []  # what to study while agents work
    growth: list[str] = []  # titles of items in growth mode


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


class ChangeView(BaseModel):
    """An agent's proposed change to one of your intentions: waits for you."""

    id: str
    candidate_id: str
    candidate_title: str
    field: str
    proposed: str
    minutes: int | None
    why: str
    thread: str | None


class QueueItemView(BaseModel):
    request_id: str | None = None  # the reading, for your label
    """An agent session whose latest turn needs you."""

    session_id: str
    thread: str
    root: str
    needs: str  # or "unassessed": its turn hasn't been read yet
    ask: str
    minutes: int
    effort: str
    urgency: str
    agent_waiting: bool
    summary: str
    serves: str | None
    serves_title: str | None
    value: str
    question: str | None
    knowledge: str | None
    mode: str
    faculties: list[str]
    since: datetime
    demand: str | None = None
    consequential: bool = False
    context: str | None = None
    artifacts: list[str] = []
    concept: str | None = None
    primer: str | None = None
    gap_question: str | None = None
    better_question: str | None = None
    faculty: str | None = None
    placed_in: str | None = None  # the block it was placed in


class ReviewDayView(BaseModel):
    workday: date
    condition: str | None  # "comparison" days are the baseline
    intentions: int
    completed: int
    blocks_run: int
    blocks_finished: int
    explain_back: float | None  # mean grade, 0-4, of explanations given that day
    questions: float | None  # mean grade, 1-4, of that day's questions to agents
    holds: int  # prompts friction held
    switches: int  # switched anyway
    growth_prompts: int
    gates: int  # times the gate raised something in a block


class QuestionExampleView(BaseModel):
    request_id: str
    n: int
    workday: date
    quote: str
    score: int
    strength: str
    sharper: str
    fair: bool | None  # your label, if you gave one


class ProfileView(BaseModel):
    id: str
    kind: str
    area: str
    text: str
    evidence: list[str]
    status: str


class EvalView(BaseModel):
    name: str
    n: int
    value: float | None
    detail: str


class PredictionView(BaseModel):
    workday: date
    predicted: float  # mean block prediction, 0-4
    graded: int  # the next morning's explain-back, graded blind, 0-4


class ReviewView(BaseModel):
    """A week or a month, with the comparison days alongside."""

    start: date
    end: date
    days: list[ReviewDayView]
    questions: list[QuestionExampleView]  # to label, and to learn from: the weakest first
    patterns: list[str]
    profile: list[ProfileView]
    growth_areas: list[str]
    block_calibration: float
    estimate_ratio: float
    switch_min: int
    evals: list[EvalView]
    predictions: list[PredictionView] = []
    prediction_bias: float | None = None
    continuity: float | None = None
    switch_reasons: dict[str, int] = {}
    weekly: dict[str, AnswerView] = {}  # this week's reflection, if given
    reflection: list[QuestionView] = []  # this week's questions, then the month's
    week: str = ""  # the ISO week the weekly answers are scoped to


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
    queue: list[QueueItemView] = []
    found: list[FoundView] = []  # discovered work not under any intention
    changes: list[ChangeView] = []
    day_forecast: DayForecastView | None = None
    replan: ReplanView | None = None
    commitments: list[CommitmentView] = []
    later: list[str] = []  # moved to tomorrow today, by title
    gates: list[GateView] = []
    revisions: list[RevisionView] = []  # how today changed, oldest first
    agents: list[AgentView] = []
    moment: MomentView | None = None
    weekly_due: bool = False
    monthly_due: bool = False
