"""Intellectual orchestration: what a reply demands of your thinking shapes
the plan, development shapes it too, agent windows are filled from the same
context, and what you do and say feeds back into planning."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from tests.conftest import FakeClient, World, hook_body, make_repo
from tests.slice2.test_queue import reading, turn
from threadline.adapters.claude_code.normalize import decision_cue
from threadline.contracts.interpretations import (
    EngagementBlockOut,
    EngagementItemOut,
    EngagementOutput,
    OpportunityOutput,
    PlacementOut,
    TurnOutput,
)


class Claude(FakeClient):
    def __init__(self, replies: dict) -> None:
        super().__init__(replies)


def two_intentions(w: World) -> tuple[str, str]:
    w.act("intake.started")
    w.act(
        "intake.submitted",
        submission_id=str(uuid.uuid7()),
        transcript="Redesign the job queue storage, about 90 minutes. Update the docs site, about 30 minutes.",
    )
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    ids = [i.id for i in w.today().intentions]
    return ids[0], ids[1]


def first(req) -> str:
    return json.loads(req.user)["intentions"][0]["id"]


def test_a_call_to_own_goes_into_the_work_it_bears_on_never_the_batch(tmp_path: Path) -> None:
    replies = {
        TurnOutput: lambda req: reading(
            needs="judgment",
            demand="tradeoff",
            consequential=True,
            context="job queue storage",
            ask="Choose Postgres or Redis for the job queue",
            minutes=15,
            serves=first(req),
            value="high",
        )
    }
    w = World(tmp_path, full=True, client=Claude(replies))
    queue_id, _ = two_intentions(w)
    turn(w, make_repo(tmp_path, "jobs"), "p1", reply="Postgres or Redis? Trade-offs below.")
    t = w.today()
    holder = next(b for b in t.blocks if any(dm.demand == "tradeoff" for dm in b.demands))
    assert queue_id in holder.item_ids and holder.kind == "deep"
    assert all(not b.demands for b in t.blocks if b.kind == "batch")
    [dm] = holder.demands
    assert dm.mode == "growth" and dm.consequential  # worth owning: reasoned through first
    [item] = t.queue
    assert item.placed_in == holder.title and item.demand == "tradeoff"
    assert t.revisions and t.revisions[-1].reason == "An agent needs your thinking"


def test_a_quick_go_ahead_that_unblocks_an_agent_goes_first_and_routine_review_is_batched(tmp_path: Path) -> None:
    def read(req):
        body = json.loads(req.user)
        if "approve" in body["agent_replied"]:
            return reading(needs="confirm", demand="approve", minutes=2, agent_waiting=True, value="none")
        return reading(
            needs="review",
            demand="review",
            minutes=8,
            agent_waiting=False,
            urgency="low",
            value="low",
            context="docs",
            serves=None,
        )

    w = World(tmp_path, full=True, client=Claude({TurnOutput: read}))
    two_intentions(w)
    turn(w, make_repo(tmp_path, "a"), "p1", session="s1", reply="Shall I go ahead? approve?")
    turn(w, make_repo(tmp_path, "b"), "p2", session="s2", reply="The docs build passes; have a look.")
    blocks = [b for b in w.today().blocks if b.state != "done"]
    assert blocks[0].kind == "dispatch" and blocks[0].demands[0].demand == "approve"
    batch = next(b for b in blocks if b.kind == "batch")
    assert [d.demand for d in batch.demands] == ["review"] and batch.lines[0].startswith("docs:")


def test_the_opportunity_reader_teaches_and_fills_the_agent_window(tmp_path: Path) -> None:
    replies = {
        TurnOutput: lambda req: reading(
            needs="learn", demand="understand_first", context="job queue storage", serves=first(req), value="medium"
        ),
        OpportunityOutput: lambda req: OpportunityOutput(
            value="high",
            faculty="system design",
            concept="advisory locks",
            primer="Postgres advisory locks let workers claim jobs without a row lock.",
            gap_question="What happens to a claimed job if the worker dies?",
            while_agent="Sketch how a dead worker's job gets reclaimed",
            while_agent_minutes=5,
            growth_minutes=10,
        ),
    }
    w = World(tmp_path, full=True, client=Claude(replies))
    two_intentions(w)
    repo = make_repo(tmp_path, "jobs")
    turn(w, repo, "p1", reply="This relies on advisory locks.")
    [item] = w.today().queue
    assert item.concept == "advisory locks" and item.primer and item.faculty == "system design"
    sent = [c for c in w.client.calls if c[0] == "OpportunityOutput"]
    assert sent and "growth_areas" in json.loads(sent[0][1].user)
    # You answer; while the agent works, Threadline says what to think about, from the same context.
    w.service.handle_hook(
        "claude-code", hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, session="s1", prompt_id="p2", prompt="ok")
    )
    [agent] = w.today().agents
    assert agent.while_you_wait == "Sketch how a dead worker's job gets reclaimed"


def test_the_engagement_plan_is_checked_by_rules_and_lives_on_the_record(tmp_path: Path) -> None:
    def plan(req) -> EngagementOutput:
        body = json.loads(req.user)
        ids = [i["id"] for i in body["intentions"]]
        if not body["demands"]:
            return EngagementOutput(blocks=())  # nothing from agents yet: the rules' plan stands
        dm = body["demands"][0]["id"]
        return EngagementOutput(
            blocks=(
                # A batch holding a call to own: the rules make it deep.
                EngagementBlockOut(
                    title="Queue storage decision",
                    kind="batch",
                    engagement="Weigh the storage trade-off, then redesign",
                    items=(
                        EngagementItemOut(id=dm, mode="growth"),
                        EngagementItemOut(id=ids[0], mode="growth"),
                        EngagementItemOut(id="made-up", mode="efficient"),
                    ),
                    while_agents=("Read how SKIP LOCKED works",),
                    why="One decision drives the redesign",
                ),
            ),  # it forgot the docs intention: the rules place it
            placements=(
                PlacementOut(
                    id=dm,
                    engagement="A trade-off to own",
                    joins="Queue storage decision",
                    changes_feasibility=False,
                    shorten_current=True,
                    why="It shapes the redesign",
                ),
            ),
            note="One long think, then the docs.",
        )

    replies = {
        TurnOutput: lambda req: reading(
            needs="judgment",
            demand="tradeoff",
            consequential=True,
            context="job queue storage",
            serves=None,
            value="high",
        ),
        EngagementOutput: plan,
    }
    w = World(tmp_path, full=True, client=Claude(replies))
    queue_id, docs_id = two_intentions(w)
    turn(w, make_repo(tmp_path, "jobs"), "p1", reply="Postgres or Redis?")
    t = w.today()
    r = next(x for x in reversed(t.revisions) if x.source == "engagement")
    assert r.note == "One long think, then the docs." and r.latest
    [pl] = r.placements
    assert pl.joins == "Queue storage decision" and not pl.shorten_current  # only for commitments
    b = next(x for x in t.blocks if x.title == "Queue storage decision")
    assert b.kind == "deep" and queue_id in b.item_ids and b.windows == ["Read how SKIP LOCKED works"]
    assert any(docs_id in x.item_ids for x in t.blocks)  # nothing is lost
    w.act("replan.reverted", replan_id=r.id)
    assert not any(x.title == "Queue storage decision" for x in w.today().blocks)


def test_the_fast_check_wants_a_question_not_a_brief() -> None:
    assert decision_cue("Should we split by event time or at random?") == "should we"
    brief = "Audit the implementation. " + "Explain each stage and the trade-offs we made. " * 30
    assert decision_cue(brief) is None
    assert decision_cue("Explain the trade-offs we made in the cache.") is None  # not asking for a call


def test_what_you_say_feeds_back_into_planning(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    w.act("intake.started")
    w.act("reflection.answered", question_id="weekly.focus.v1", cadence="weekly", scope="w", text="system design")
    assert "system design" in w.service.review(7).growth_areas
    planned = [c for c in w.of_type("analysis.requested") if c.payload.analyzer == "day_planner"]
    w.act("intake.submitted", submission_id=str(uuid.uuid7()), transcript="Redesign the job queue, 90 minutes")
    planned = [c for c in w.of_type("analysis.requested") if c.payload.analyzer == "day_planner"]
    assert planned and "system design" in json.loads(planned[-1].payload.input_json)["growth_areas"]


def test_a_switch_you_confirm_asks_why_once_and_the_reason_reaches_the_planner(tmp_path: Path) -> None:
    from tests.slice4.test_gate import in_block, prompt

    w = World(tmp_path, full=True)
    in_block(w)
    home, away = make_repo(tmp_path, "evals"), make_repo(tmp_path, "docs")
    prompt(w, home, "go", "h0", session="home")
    w.clock.advance(minutes=1)
    prompt(w, away, "look at this", "a0", session="away")
    p, _ = prompt(w, away, "look at this", "a1", session="away")  # sent again: a deliberate switch
    assert p.confirmed_switch
    m = w.today().moment
    assert m is not None and m.question_id == "moment.switch.v1" and m.thread and m.thread.startswith("docs")
    w.act("reflection.answered", question_id=m.question_id, cadence="moment", scope=m.id, choice=3)
    assert w.today().moment is None
    assert w.service.review(7).switch_reasons == {"plan was wrong": 1}


def test_agent_work_that_keeps_arriving_is_planned_once_not_every_minute(tmp_path: Path) -> None:
    replies = {
        TurnOutput: lambda req: reading(needs="judgment", demand="tradeoff", consequential=True, value="high"),
        EngagementOutput: lambda req: EngagementOutput(blocks=()),
    }
    w = World(tmp_path, full=True, client=Claude(replies))
    two_intentions(w)

    def planned() -> int:
        return sum(1 for name, _ in w.client.calls if name == "EngagementOutput")

    # Agents in four projects each bring something that needs you, minutes apart.
    for n in range(4):
        turn(w, make_repo(tmp_path, f"repo{n}"), f"p{n}", session=f"s{n}", reply="Which way do you want it?")
        for _ in range(5):
            w.clock.advance(minutes=1)
            w.service.tick()
    before = planned()
    # Nothing new arrives for a quarter of an hour: the clock alone asks for nothing more.
    for _ in range(15):
        w.clock.advance(minutes=1)
        w.service.tick()
    assert planned() - before <= 1
    assert before <= 9  # one per change in the work, with the catch-up the interval allows
