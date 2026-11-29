"""During work: growth mode, switching friction, the block clock, comparison days."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

from tests.conftest import World, hook_body, make_repo
from tests.slice1.helpers import claude, new_id


def _start_deep_block(w: World):
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    deep = next(b for b in w.today().blocks if b.kind == "deep")
    w.act("block.started", block_id=deep.block_id)
    return deep


def _prompt(w: World, repo, text: str, pid: str):
    return w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock.advance(seconds=30), cwd=repo, prompt_id=pid, prompt=text),
    )


def test_growth_mode_marker_injects_and_reveal_turns_it_off(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    repo = make_repo(tmp_path, "a")
    on = _prompt(w, repo, ";; which split should the eval use?", "p1")
    assert (
        "hold" in on["hookSpecificOutput"]["additionalContext"].lower()
        or "do not state" in on["hookSpecificOutput"]["additionalContext"].lower()
    )
    cont = _prompt(w, repo, "I'd split on event time", "p2")
    assert "still on" in cont["hookSpecificOutput"]["additionalContext"]
    rev = _prompt(w, repo, ";;r", "p3")
    assert "recommendation now" in rev["hookSpecificOutput"]["additionalContext"]
    assert _prompt(w, repo, "thanks", "p4") is None
    assert w.state.growth_threads == frozenset()


def test_friction_holds_a_switch_once_and_resending_confirms_it(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    a, b = make_repo(tmp_path, "a"), make_repo(tmp_path, "b")
    _start_deep_block(w)
    assert _prompt(w, a, "work on the split", "p1") is None  # the first thread joins the block
    held = _prompt(w, b, "approve the migration", "p2")
    assert held["decision"] == "block"
    assert "send the same prompt again" in held["reason"]
    assert "can't say what waiting costs" in held["reason"], "never claims more than it knows"
    assert _prompt(w, b, "approve the migration", "p3") is None, "the resend is a deliberate switch"
    assert _prompt(w, b, "and the next step", "p4") is None, "no more friction for that thread this block"
    assert any(s.payload.confirmed_switch for s in w.store.read() if s.type == "prompt_policy.evaluated")


def test_spooled_prompts_never_get_friction_or_growth_replies(tmp_path):
    from threadline.contracts.envelope import Channel

    w = World(tmp_path, full=True, client=claude())
    a, b = make_repo(tmp_path, "a"), make_repo(tmp_path, "b")
    _start_deep_block(w)
    _prompt(w, a, "work on the split", "p1")
    late = w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=b, prompt_id="p9", prompt=";; approve"),
        Channel.SPOOL,
    )
    assert late is None


def test_the_block_clock_marks_a_checkpoint_due_and_the_status_line_says_so(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    deep = _start_deep_block(w)
    w.clock.advance(minutes=deep.minutes + 1)
    w.service.tick()
    assert w.today().active.due
    assert "time's up" in w.today().status_line


def test_checkpoint_asks_the_bank_and_an_exercise_from_the_block(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    deep = _start_deep_block(w)
    w.act("checkpoint.opened", block_id=deep.block_id)
    cp = w.today().checkpoint
    assert cp.question_ids[:3] == ["block.continuity.v1", "block.energy.v1", "block.predict.v1"]
    assert cp.exercise == "Why a time-based split rather than a random one?"
    w.act("reflection.answered", question_id="block.predict.v1", cadence="block", scope=deep.block_id, choice=2)
    w.act("checkpoint.completed", block_id=deep.block_id, outcome="finished")
    assert w.today().phase == "day" and w.today().active is None


def _comparison_day(sha: str) -> date:
    """The weekday the draw makes a comparison day, in the week of 2026-11-23."""
    seed = hashlib.sha256(f"{sha}:2026-W48".encode()).hexdigest()
    return date(2026, 11, 23) + timedelta(days=int(seed[:8], 16) % 5)


def test_comparison_day_has_no_planning_friction_or_growth_but_keeps_reflection(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    sha = "ab" * 32
    w.act("criteria.registered", path="/tmp/criteria.md", sha256=sha)
    target = _comparison_day(sha)
    w.clock.at = w.clock.at + timedelta(days=(target - date(2026, 11, 25)).days)
    w.act("intake.started")
    view = w.today()
    assert view.condition == "comparison" and view.phase == "comparison"
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    assert w.today().intentions == [], "no planning"
    reply = _prompt(w, make_repo(tmp_path, "a"), ";; which split?", "p1")
    assert "comparison day" in reply["hookSpecificOutput"]["additionalContext"]
    assert w.state.growth_threads == frozenset()
    w.act("evening.started")
    assert "daily.enjoyment.v1" in w.today().evening_question_ids


def test_before_criteria_are_registered_days_are_development_days(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    w.act("intake.started")
    assert w.today().condition == "development"


def test_carryover_at_close_and_archive_after_repeated_deferral(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    w.act("intake.submitted", submission_id=new_id(), transcript="Write the release notes")
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    oid = d.intentions[0].id
    for _ in range(3):
        w.act("day.closed")
        w.clock.advance(days=1)
    assert w.state.objectives[oid].status == "archived"
