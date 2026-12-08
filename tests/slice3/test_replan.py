"""Slice 3: the day keeps its plan honest. The plan is living: at each turn
of events it changes at once, on the record with what changed and why, and
you can put any change back. A forecast with a range, commitments as
constraints, and objectives that change only with you."""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

from tests.conftest import TZ, World, hook_body, make_repo


def day(w: World, transcript: str) -> list[str]:
    w.act("intake.started")
    w.act("intake.submitted", submission_id=str(uuid.uuid7()), transcript=transcript)
    d = w.today()
    w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])
    return [i.id for i in w.today().intentions]


def first_deep(w: World):
    return next(b for b in w.today().blocks if b.kind in ("deep", "development") and b.state != "done")


THREE = "Fix the eval split, about an hour. Write the migration guide, about an hour. Review the cache PR, 30 minutes."


def latest(w: World):
    t = w.today()
    return t.revisions[-1] if t.revisions else None


def test_an_unfinished_block_changes_the_rest_of_the_day_on_the_record(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    b = first_deep(w)
    w.act("block.started", block_id=b.block_id)
    w.clock.advance(minutes=b.minutes)
    w.act("checkpoint.opened", block_id=b.block_id)
    w.act("checkpoint.completed", block_id=b.block_id, outcome="unfinished", resume_note="half the split done")

    t = w.today()
    r = latest(w)
    assert r is not None and "unfinished" in r.reason and r.latest and not r.reverted
    assert t.replan is None  # nothing waits for a click
    assert t.day_forecast is not None and t.day_forecast.need_low <= t.day_forecast.need_high
    assert next(x.state for x in t.blocks) == "done"
    left = [x for x in t.blocks if x.kind in ("deep", "development") and x.state != "done"]
    assert any(b.items[0] in x.items for x in left)  # the unfinished work is still planned
    assert any(c.startswith("Continue") for c in r.changes)


def test_a_change_you_put_back_is_not_applied_again(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    b = first_deep(w)
    w.act("block.started", block_id=b.block_id)
    w.clock.advance(minutes=20)
    w.act("checkpoint.opened", block_id=b.block_id)
    before = [x.title for x in w.today().blocks]
    w.act("checkpoint.completed", block_id=b.block_id, outcome="unfinished")
    r = latest(w)
    assert r is not None
    w.act("replan.reverted", replan_id=r.id)
    t = w.today()
    assert t.revisions[-1].reverted and [x.title for x in t.blocks] == before
    assert t.moment is not None and t.moment.question_id == "moment.revert.v1"  # one tap: why?
    # Something else happens that leaves the same rest-of-day: not applied again.
    n = len(t.revisions)
    i = t.intentions[-1]
    w.act("candidate.edited", candidate_id=i.id, title=i.title + " ")
    assert len(w.today().revisions) == n


def test_a_capture_becomes_a_commitment_only_when_you_confirm_it(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    n = len(w.today().intentions)
    w.act("capture.added", text="Maya needs the budget numbers by 3pm")
    t = w.today()
    [c] = t.commitments
    assert c.owed_to == "Maya" and c.deadline is not None
    assert c.deadline.astimezone(TZ).hour == 15
    assert len(t.intentions) == n  # not yours until you say so

    w.act("commitment.confirmed", proposal_id=c.id, title="Send Maya the budget numbers")
    t = w.today()
    assert t.commitments == []
    mine = next(i for i in t.intentions if i.id == c.id)
    assert (mine.kind, mine.owed_to, mine.title) == ("commitment", "Maya", "Send Maya the budget numbers")
    assert latest(w).reason == "You took on a commitment"
    work = [x for x in t.blocks if x.kind in ("deep", "development") and x.state != "done"]
    assert mine.title in work[0].items  # a commitment due today goes first


def test_not_every_capture_is_a_commitment(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    w.act("capture.added", text="Look into faster tokenizers someday")
    assert w.today().commitments == []


def test_a_commitment_its_own_work_cannot_meet_asks_you_to_renegotiate(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    due = w.clock().astimezone(TZ).replace(minute=0) + timedelta(hours=1)
    w.act("capture.added", text=f"Priya needs the launch deck by {due.strftime('%-I%p').lower()}")
    [c] = w.today().commitments
    w.act("commitment.confirmed", proposal_id=c.id, minutes=180)
    fc = w.today().day_forecast
    assert fc is not None
    [risk] = fc.risks
    assert risk.chain_bound and fc.bottleneck == "chain"
    assert "Priya" in risk.heads_up or risk.owed_to == "Priya"
    r = latest(w)
    assert r is not None
    rungs = [x.rung for x in r.concessions]
    assert rungs == sorted(rungs) and rungs[-1] == 5
    assert "Renegotiate" in r.concessions[-1].text


def test_an_overloaded_day_climbs_the_ladder_in_order(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    ids = day(w, "Fix the eval split. Write the migration guide. Review the cache PR. Refactor the loader.")
    for cid, m in zip(ids, (120, 120, 120, 120), strict=True):
        w.act("candidate.edited", candidate_id=cid, est_min=m)  # after acceptance: yours, so it replans
    t = w.today()
    r = next(x for x in reversed(t.revisions) if any("tomorrow" in c.lower() for c in x.changes))
    rungs = [x.rung for x in r.concessions]
    assert rungs == sorted(rungs) and rungs[0] == 1
    # Moved to tomorrow, still yours: objectives change only with you.
    assert t.later and len(t.intentions) == 4
    assert t.day_forecast is not None and t.day_forecast.status != "over"  # the rest of the day fits again
    w.act("replan.reverted", replan_id=t.revisions[-1].id)
    assert w.today().revisions[-1].reverted  # and you can put it back


def test_growth_mode_is_time_boxed_when_a_commitment_is_due(tmp_path: Path) -> None:
    w = World(tmp_path, full=True)
    day(w, THREE)
    w.act("capture.added", text="Maya needs the budget numbers by 4pm")
    [c] = w.today().commitments
    w.act("commitment.confirmed", proposal_id=c.id)
    b = next(x for x in w.today().blocks if c.id in x.item_ids)
    w.act("block.started", block_id=b.block_id)
    repo = make_repo(tmp_path, "budget")
    out = w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="p1", prompt=";; work out the totals"),
    )
    assert "time-box" in str(out) and "ends at" in str(out)  # announced, so the reveal is agreed in advance
    until = w.state.growth_until.get(next(iter(w.state.growth_threads)))
    assert until is not None
    w.clock.advance(minutes=20)
    out = w.service.handle_hook(
        "claude-code",
        hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="p2", prompt="still thinking"),
    )
    assert "time box agreed" in str(out)  # it ran out: the agent reveals
