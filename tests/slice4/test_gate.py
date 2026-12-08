"""Slice 4: one gate for every interruption, growth mode only when it's worth
it, and reassurance that fades. Every push traces to a gate decision, and the
prompt path stays inside its latency budget."""

from __future__ import annotations

import json
import statistics
import time
import uuid
from datetime import timedelta
from pathlib import Path

from tests.conftest import SETTINGS, TZ, World, hook_body, make_repo
from tests.slice2.test_queue import Turns, reading, turn
from threadline.surfaces.push import Pusher

THREE = "Fix the eval split. Write the migration guide. Review the cache PR."


def in_block(w: World) -> tuple[str, int]:
    """Accept a plan and start its first focus block; returns (block id, minutes)."""
    w.act("intake.started")
    w.act("intake.submitted", submission_id=str(uuid.uuid7()), transcript=THREE)
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    b = next(b for b in w.today().blocks if b.kind == "deep")
    w.act("block.started", block_id=b.block_id)
    return b.block_id, b.minutes


def owe(w: World, who: str, in_min: int, minutes: int = 30) -> str:
    due = (w.clock() + timedelta(minutes=in_min)).astimezone(TZ)
    w.act("capture.added", text=f"{who} needs the budget numbers by {due.strftime('%-I:%M%p').lower()}")
    [c] = w.today().commitments
    w.act("commitment.confirmed", proposal_id=c.id, minutes=minutes)
    return c.id


def pushes(tmp: Path, w: World) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    w.reactor.after_commit.append(Pusher(tmp / "push.log", send=lambda t, b: sent.append((t, b))))
    return sent


def test_a_commitment_that_cant_wait_interrupts_and_is_the_only_push(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    sent = pushes(tmp_path, w)
    in_block(w)
    cid = owe(w, "Maya", in_min=45, minutes=30)  # must start within ~5 min
    [g] = w.today().gates
    assert (g.step, g.title) == ("interrupt", "Maya needs the budget numbers")
    assert len(sent) == 1 and "Maya" in sent[0][0]
    log = (tmp_path / "push.log").read_text().splitlines()
    gates = {s.payload.gate_id for s in w.of_type("gate.decided")}
    assert len(log) == 1 and all(json.loads(x)["gate_id"] in gates for x in log)
    from threadline.surfaces.session import status_line

    assert "needs you now" in status_line(w.state, w.service.workday(), w.clock())
    w.act("gate.acknowledged", gate_id=g.id)
    assert w.today().gates == []
    w.clock.advance(minutes=1)
    w.act("commitment.confirmed", proposal_id=cid)  # nothing new: no second push
    assert len(sent) == 1


def test_one_that_can_wait_for_a_breakpoint_asks_you_to_wrap_up_without_a_push(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    sent = pushes(tmp_path, w)
    _, minutes = in_block(w)
    owe(w, "Sam", in_min=minutes + 15, minutes=30)  # has to start before the block would end
    [g] = w.today().gates
    assert g.step == "wrap_up" and "wrap up" in g.reason
    assert sent == []


def test_what_can_wait_for_the_checkpoint_waits(tmp_path: Path) -> None:
    w = World(tmp_path, full=True, client=Turns(lambda req: reading()))
    sent = pushes(tmp_path, w)
    _, minutes = in_block(w)
    owe(w, "Lee", in_min=minutes + 120)
    # An agent blocked on an urgent decision is still not an interruption: it serves no commitment.
    turn(w, make_repo(tmp_path, "other"), "p1", reply="Which split do you want?")
    assert w.today().gates == [] and sent == []
    assert not w.of_type("gate.decided")


def prompt(w: World, repo: Path, text: str, pid: str, session: str = "s1"):
    out = w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, session=session, prompt_id=pid, prompt=text),
    )
    [p] = [s.payload for s in w.of_type("prompt_policy.evaluated") if s.payload.prompt_event_id][-1:]
    return p, out


def test_the_fast_check_turns_growth_on_for_a_decision_and_respects_off(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    repo = make_repo(tmp_path, "evals")
    p, _ = prompt(w, repo, "Should we split by event time or at random?", "p1")
    assert p.growth == "fast" and "should we" in (p.context or "")
    p, _ = prompt(w, repo, "fix the flaky test", "p2")
    assert p.growth == "none"
    prompt(w, repo, ";;off", "p3")
    p, _ = prompt(w, repo, "Which approach is better here?", "p4")
    assert p.growth == "none"  # you said off for this thread
    assert w.state.growth_threads == frozenset()  # the fast check never turns it on for good


def test_reassurance_fades_as_you_let_holds_stand(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    in_block(w)
    home, away = make_repo(tmp_path, "evals"), make_repo(tmp_path, "docs")
    prompt(w, home, "go", "h0", session="home")  # the block adopts this thread
    texts = []
    for i in range(22):
        w.clock.advance(minutes=1)
        p, _ = prompt(w, away, f"look at {i}", f"a{i}", session="away")
        assert p.action == "block"
        texts.append(p.reason or "")
    assert "To switch anyway" in texts[0]
    assert "accounted for" in texts[10] and "To switch anyway" not in texts[10]
    assert len(texts[-1]) < len(texts[10]) < len(texts[0])


def test_the_prompt_path_meets_its_latency_budget(tmp_path: Path) -> None:
    w = World(tmp_path, full=True, client=Turns(lambda req: reading()))
    in_block(w)
    repo = make_repo(tmp_path, "evals")
    for i in range(40):  # a day's worth of turns already folded
        turn(w, repo, f"warm{i}", session=f"s{i % 6}", reply="Which one?")
    took = []
    for i in range(30):
        w.clock.advance(seconds=20)
        t0 = time.perf_counter()
        prompt(w, repo, "Should we cache this or recompute?", f"q{i}", session=f"s{i % 6}")
        took.append(time.perf_counter() - t0)
    assert statistics.median(took) < SETTINGS.prompt_reply_deadline_s
