"""A scripted Claude and a scripted yesterday, shared by the slice 1 tests."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

from tests.conftest import FakeClient, World, hook_body, make_repo
from threadline.contracts.interpretations import (
    ExerciseOutput,
    GradeOutput,
    IntentionOut,
    IntentOutput,
    LinkOut,
    PlanOutput,
    SuggestionOut,
)


def _intent(req) -> IntentOutput:
    """One intention per sentence; links to unfinished work that the sentence names."""
    data = json.loads(req.user)
    out = []
    for i, part in enumerate([p.strip() for p in data["transcript"].split(".") if p.strip()], 1):
        links = tuple(
            LinkOut(target_id=o["id"], why="continues the split fix", evidence="split fix")
            for o in data["unfinished"]
            if "split fix" in part.lower() and "split" in o["title"].lower()
        )
        kind = "development" if part.lower().startswith("understand") else "intention"
        out.append(IntentionOut(op="add", ref=f"n{i}", title=part, kind=kind, quote=part, links=links))
    return IntentOutput(intentions=tuple(out))


def _plan(req) -> PlanOutput:
    data = json.loads(req.user)
    first = data["candidates"][0]
    return PlanOutput(
        suggestions=(
            SuggestionOut(
                kind="growth",
                candidate_id=first["id"],
                text="Growth mode: the leakage guard",
                why="consequential",
                minutes=20,
            ),
        )
    )


def claude() -> FakeClient:
    return FakeClient(
        {
            IntentOutput: _intent,
            PlanOutput: _plan,
            ExerciseOutput: lambda req: ExerciseOutput(question="Why a time-based split rather than a random one?"),
            GradeOutput: lambda req: GradeOutput(
                reference="Random splits leak future rows into training.", missing=("dedupe",), score=2
            ),
        }
    )


def new_id() -> str:
    return str(uuid.uuid7())


def run_yesterday(w: World, tmp) -> str:
    """Day 1: one intention, worked on, left unfinished; an explain-tomorrow answer.
    Returns the objective ID. Leaves the clock on day 2 at 10:00."""
    w.act("intake.started")
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    deep = next(b for b in w.today().blocks if b.kind == "deep")
    w.act("block.started", block_id=deep.block_id)
    repo = make_repo(tmp, "evals")
    w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="y1", prompt="how should the eval split work?"),
    )
    w.service.handle_hook(
        "claude-code",
        hook_body(
            "Stop",
            at=w.clock.advance(minutes=2),
            cwd=repo,
            prompt_id="y1",
            last_assistant_message="Split on event time and dedupe.",
        ),
    )
    w.act("checkpoint.opened", block_id=deep.block_id)
    w.act(
        "checkpoint.completed", block_id=deep.block_id, outcome="unfinished", resume_note="resume at the leakage check"
    )
    w.act("evening.started")
    w.act(
        "reflection.answered",
        question_id="daily.explain_tomorrow.v1",
        cadence="daily",
        scope=w.today().workday.isoformat(),
        text="why the eval set needs a time-based split",
    )
    w.act("day.closed")
    [oid] = [o.objective_id for o in w.state.objectives.values()]
    w.clock.at += timedelta(days=1) - timedelta(minutes=2)
    return oid
