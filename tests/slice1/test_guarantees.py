"""The two log guarantees slice 1 adds: work survives a restart, and a result
is applied only to the revision it read."""

from __future__ import annotations

from tests.conftest import World
from tests.slice1.helpers import claude, new_id
from threadline.log.sqlite import SqliteEventStore


def test_a_parse_of_an_older_submission_is_kept_but_not_applied(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    w.jobs.paused = True  # the first analysis is still running...
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    w.act("intake.submitted", submission_id=new_id(), transcript="Write the release notes")  # ...when you add more
    w.jobs.paused = False
    w.jobs.drain()
    asides = [s for s in w.store.read() if s.type == "result.set_aside"]
    parses = [s for s in w.store.read() if s.type == "intent.parsed"]
    assert len(parses) == 2 and len(asides) == 1, "the stale parse is evidence, not state"
    assert [i.title for i in w.today().intentions] == ["Write the release notes"]


def test_your_edit_wins_over_a_later_proposal(tmp_path):
    w = World(tmp_path, full=True, client=claude())
    w.jobs.paused = True
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    w.jobs.drain()  # the parse lands; the plan proposer is now pending
    cid = w.today().intentions[0].id
    w.act("candidate.edited", candidate_id=cid, title="Ship the split fix and tests", est_min=90)
    w.act("candidate.kind_changed", candidate_id=cid, kind="commitment")
    w.jobs.paused = False
    w.jobs.drain()
    i = w.today().intentions[0]
    assert (i.title, i.kind, i.est_min, i.origin) == ("Ship the split fix and tests", "commitment", 90, "you")
    assert w.today().suggestions, "the proposal still applied, around your edit"


def test_a_request_committed_before_a_crash_runs_once_after_restart(tmp_path):
    store = SqliteEventStore(tmp_path / "t.db")
    client = claude()
    w = World(tmp_path, full=True, client=client, store=store)
    w.jobs.paused = True  # the daemon dies after the commit, before the analysis starts
    w.act("intake.submitted", submission_id=new_id(), transcript="Ship the eval split fix")
    assert w.state.evidence.pending()

    again = World(tmp_path, full=True, client=client, store=store)
    again.clock.at = w.clock.at
    again.jobs.resume()
    again.jobs.resume()
    assert [s.type for s in store.read()].count("intent.parsed") == 1
    assert [name for name, _ in client.calls].count("IntentOutput") == 1
    assert again.today().intentions


def test_grading_waits_for_credentials_then_resumes(tmp_path):
    from tests.slice1.helpers import run_yesterday

    client = claude()
    client._available = False
    w = World(tmp_path, full=True, client=client)
    run_yesterday(w, tmp_path)
    eb = w.today().explain_back
    w.act(
        "reflection.answered", question_id="morning.explain_back.v1", cadence="morning", scope=eb.scope, text="leakage"
    )
    assert w.today().explain_back.grading == "waiting_for_credentials"
    client._available = True
    w.jobs.resume()
    assert w.today().explain_back.grading == "done"
