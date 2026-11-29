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


class IntentionView(BaseModel):
    id: str
    title: str
    kind: str
    est_min: int
    origin: Literal["you", "proposed"]  # "you" once you've edited it
    links: list[LinkView]
    growth_min: int = 0
    deferred: bool = False
    efficient: bool = False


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


class ExplainBackView(BaseModel):
    scope: str  # the workday being explained
    asked: str
    answered: bool
    answer: AnswerView | None = None
    grading: Literal["none", "pending", "waiting_for_credentials", "done", "failed"] = "none"
    reference: str | None = None
    missing: list[str] = []


class CheckpointView(BaseModel):
    block_id: str
    title: str
    kind: str
    question_ids: list[str]
    exercise: str | None
    exercise_pending: bool
    answers: dict[str, AnswerView]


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
    intentions: list[IntentionView]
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
