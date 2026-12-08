"""Slice 2: every agent turn is read; the queue fills without you; agents never
change your intentions without your say."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from tests.conftest import FakeClient, World, hook_body, make_repo
from threadline.contracts.envelope import Kind
from threadline.contracts.interpretations import ChangeOut, FoundOut, TurnOutput
from threadline.llm.client import NotConfigured
from threadline.projections.state import State, fold


class Turns(FakeClient):
    """Claude for turn readings only; everything else runs on its rules."""

    def __init__(self, reply, available: bool = True) -> None:
        super().__init__({TurnOutput: reply}, available=available)

    def complete(self, req, output):
        if output is not TurnOutput:
            raise NotConfigured("rules")
        return super().complete(req, output)


def reading(**kw) -> TurnOutput:
    base = dict(
        needs="judgment",
        ask="Choose between event-time and random split",
        minutes=15,
        effort="high",
        urgency="high",
        agent_waiting=True,
        summary="The split is implemented both ways; the agent wants a decision.",
        value="medium",
        question="What leaks if you split at random?",
    )
    return TurnOutput(**{**base, **kw})


def intention_id(req) -> str:
    return json.loads(req.user)["intentions"][0]["id"]


def start_day(w: World) -> str:
    w.act("intake.started")
    w.act("intake.submitted", submission_id=str(uuid.uuid7()), transcript="Fix the eval split, about an hour")
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    return d.intentions[0].id


def turn(w: World, repo: Path, pid: str, *, session: str = "s1", prompt: str = "go", reply: str = "done") -> None:
    w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, session=session, prompt_id=pid, prompt=prompt),
    )
    w.service.handle_hook(
        "claude-code",
        hook_body(
            "Stop",
            at=w.clock.advance(minutes=3),
            cwd=repo,
            session=session,
            prompt_id=pid,
            last_assistant_message=reply,
        ),
    )


def test_a_turn_that_needs_you_joins_the_queue_and_leaves_when_you_reply(tmp_path: Path) -> None:
    client = Turns(lambda req: reading(serves=intention_id(req)))
    w = World(tmp_path, full=True, client=client)
    cid = start_day(w)
    repo = make_repo(tmp_path, "evals")

    turn(w, repo, "p1", reply="Both splits work. Which one do you want?")
    [item] = w.today().queue
    assert (item.needs, item.urgency, item.agent_waiting) == ("judgment", "high", True)
    assert item.serves == cid and item.thread.startswith("evals")
    assert item.question == "What leaks if you split at random?"
    assert item.mode == "growth"  # a judgment worth reasoning through
    read = [c for c in client.calls if c[0] == "TurnOutput"]
    assert "Which one do you want?" in json.loads(read[0][1].user)["agent_replied"]

    w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock.advance(minutes=1), cwd=repo, prompt_id="p2", prompt="event time"),
    )
    assert w.today().queue == []


def test_cleared_by_hand_and_nothing_needed_stay_out(tmp_path: Path) -> None:
    replies = iter([reading(), reading(needs="nothing", ask="", minutes=0)])
    w = World(tmp_path, full=True, client=Turns(lambda req: next(replies)))
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    turn(w, repo, "p1", session="a")
    assert len(w.today().queue) == 1
    w.act("queue.cleared", session_id="a")
    assert w.today().queue == []
    turn(w, repo, "p2", session="b")  # still working: nothing for you
    assert w.today().queue == []


def test_an_unread_turn_shows_as_unassessed(tmp_path: Path) -> None:
    w = World(tmp_path, full=True, client=FakeClient(available=False))
    start_day(w)
    turn(w, make_repo(tmp_path, "evals"), "p1")
    [item] = w.today().queue
    assert item.needs == "unassessed"


def test_a_newer_turn_sets_aside_the_older_reading(tmp_path: Path) -> None:
    client = Turns(lambda req: reading())
    w = World(tmp_path, full=True, client=client)
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    w.jobs.paused = True
    turn(w, repo, "p1")
    turn(w, repo, "p2")
    w.jobs.paused = False
    w.jobs.drain()
    assert len([c for c in client.calls if c[0] == "TurnOutput"]) == 1
    assert len(w.of_type("turn.assessed")) == 1


def test_discovered_work_lands_under_an_intention_and_the_50_percent_rule_asks_you(tmp_path: Path) -> None:
    replies = iter(
        [
            lambda cid: reading(
                found=(
                    FoundOut(
                        title="Backfill old eval rows",
                        kind="task",
                        under=cid,
                        minutes=20,
                        why="old rows lack timestamps",
                    ),
                )
            ),
            lambda cid: reading(
                found=(
                    FoundOut(title="Decide the cutoff date", kind="decision", under=cid, minutes=25, why="agent asked"),
                )
            ),
        ]
    )
    w = World(tmp_path, full=True, client=Turns(lambda req: next(replies)(intention_id(req))))
    cid = start_day(w)
    repo = make_repo(tmp_path, "evals")

    est = w.today().intentions[0].est_min
    assert est == 45  # rules: a default estimate
    turn(w, repo, "p1")
    [i] = w.today().intentions
    assert [f.title for f in i.found] == ["Backfill old eval rows"]
    assert i.est_min == est and w.today().changes == []  # 20 of 45: under half, so it is simply added

    turn(w, repo, "p2")
    [i] = w.today().intentions
    assert len(i.found) == 2 and i.est_min == est  # the intention itself is unchanged
    [change] = w.today().changes
    assert (change.candidate_id, change.field, change.minutes) == (cid, "estimate", est + 45)

    w.act("change.accepted", proposal_id=change.id)
    assert w.today().intentions[0].est_min == est + 45 and w.today().changes == []


def test_a_proposed_change_to_what_done_means_waits_for_you(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        full=True,
        client=Turns(
            lambda req: reading(
                changes=(
                    ChangeOut(
                        intention_id=intention_id(req),
                        field="done_when",
                        proposed="Old runs are re-scored on the new split",
                        why="the agent found old scores are not comparable",
                    ),
                )
            )
        ),
    )
    start_day(w)
    turn(w, make_repo(tmp_path, "evals"), "p1")
    [change] = w.today().changes
    assert "re-scored" not in " ".join(w.today().intentions[0].checks)
    w.act("change.dismissed", proposal_id=change.id)
    assert w.today().changes == [] and "re-scored" not in " ".join(w.today().intentions[0].checks)


def test_no_intention_changes_without_your_event_behind_it(tmp_path: Path) -> None:
    """Slice 2's done-when, checked over the whole log: after you accept the
    plan, an intention's title, kind, estimate or checks change only on an
    event of yours."""
    script = iter(
        [
            lambda cid: reading(
                found=(FoundOut(title="Rewrite the loader", kind="task", under=cid, minutes=90, why="x"),),
                changes=(
                    ChangeOut(intention_id=cid, field="scope", proposed="Also migrate the loader", why="y"),
                    ChangeOut(intention_id=cid, field="estimate", proposed="Takes 3 hours", minutes=180, why="z"),
                ),
            ),
            lambda cid: reading(serves=cid),
        ]
    )
    w = World(tmp_path, full=True, client=Turns(lambda req: next(script)(intention_id(req))))
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    turn(w, repo, "p1")
    proposals = w.today().changes
    assert len(proposals) >= 2
    w.act("change.accepted", proposal_id=proposals[0].id)
    turn(w, repo, "p2")

    state, accepted = State(), False
    for s in w.store.read():
        before = _fields(state)
        state = fold(state, s)
        accepted = accepted or s.type == "plan.accepted"
        if accepted and _fields(state) != before:
            assert s.event.kind is Kind.FACT and s.event.source.component.startswith("user."), s.type


def _fields(state: State) -> dict:
    return {
        (day, c.candidate_id): (c.eff_title, c.eff_kind, c.eff_est, c.eff_checks)
        for day, d in state.days.items()
        for c in d.candidates.values()
    }
