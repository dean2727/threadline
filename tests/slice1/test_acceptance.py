"""The slice 1 acceptance test, clause by clause.

> I dictate my intentions and edit the transcript. When I press Submit,
> Threadline records one submission and opens the graph. I see my intentions
> appear, their connections to yesterday's work, and Threadline's suggested
> additions. I can correct a mistaken connection before accepting the plan.
> Refreshing halfway through brings me back to the same submission without
> creating duplicate objectives.
"""

from __future__ import annotations

from tests.conftest import World
from tests.slice1.helpers import claude, new_id, run_yesterday
from threadline.log.memory import MemoryEventStore


def test_submit_shows_the_graph_lets_you_correct_it_and_survives_a_refresh(tmp_path):
    store = MemoryEventStore()
    w = World(tmp_path, full=True, client=claude(), store=store)
    yesterday = run_yesterday(w, tmp_path)

    # Morning: explain yesterday's learning first.
    assert w.today().phase == "morning"
    eb = w.today().explain_back
    w.act(
        "reflection.answered",
        question_id="morning.explain_back.v1",
        cadence="morning",
        scope=eb.scope,
        text="future rows leak into training on a random split",
    )
    assert w.today().explain_back.grading == "done"
    assert w.today().phase == "intake"

    # Submit: one submission, and the graph.
    submission = new_id()
    transcript = "Finish the split fix. Understand how leakage gets into evals"
    w.act("intake.started")
    w.act("intake.submitted", submission_id=submission, transcript=transcript)
    assert len([s for s in store.read() if s.type == "intake.submitted" and s.payload.submission_id == submission]) == 1
    view = w.today()
    titles = [i.title for i in view.intentions]
    assert titles == ["Finish the split fix", "Understand how leakage gets into evals"]
    fix = view.intentions[0]
    assert [ln.target_id for ln in fix.links] == [yesterday], "connected to yesterday's work"
    assert [g.kind for g in view.suggestions] == ["growth"], "a suggested addition"
    assert view.forecast is not None and view.plan_id is not None

    # Refresh halfway through: the browser re-sends the same submission.
    w.act("intake.submitted", submission_id=submission, transcript=transcript)
    assert len([s for s in store.read() if s.type == "intake.submitted" and s.payload.submission_id == submission]) == 1
    assert [i.id for i in w.today().intentions] == [i.id for i in view.intentions]
    # A fresh daemon rebuilt from the log shows the same submission.
    again = World(tmp_path, full=True, client=claude(), store=store)
    again.clock.at = w.clock.at
    assert again.today().intentions == w.today().intentions

    # Correct a mistaken connection before accepting.
    w.act("link.rejected", candidate_id=fix.id, target_id=yesterday)
    assert w.today().intentions[0].links == []
    plan_id = w.today().plan_id

    # Accept twice (a double press, or a retry after a refresh).
    ids = [i.id for i in w.today().intentions]
    w.act("plan.accepted", plan_id=plan_id, candidate_ids=ids)
    w.act("plan.accepted", plan_id=plan_id, candidate_ids=ids)
    objectives = [o for o in w.state.objectives.values() if o.created_on == w.today().workday]
    assert sorted(o.objective_id for o in objectives) == sorted(ids), "no duplicate objectives"
    assert w.state.objectives[yesterday].status == "open", (
        "the rejected link did not mark yesterday's work as continued"
    )
    assert w.today().phase == "day"


def test_without_claude_the_day_still_works_and_says_so(tmp_path):
    w = World(tmp_path, full=True)  # no credentials
    w.act("intake.started")
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix. Maybe the SDK sketch.")
    view = w.today()
    assert [i.kind for i in view.intentions] == ["intention", "optional"]
    assert set(view.analysis.fallback) == {"intent_parser", "plan_proposer", "day_planner"}
    assert view.plan_id is not None


def test_a_correction_submitted_later_keeps_earlier_candidates(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    first = [i.id for i in w.today().intentions]
    w.act("intake.submitted", submission_id=new_id(), transcript="Write the release notes")
    ids = [i.id for i in w.today().intentions]
    assert ids[: len(first)] == first and len(ids) == 2
