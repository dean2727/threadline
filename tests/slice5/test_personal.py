"""Slice 5: rankings and judges are scored against your labels, calibration
learns from your overrides, and nothing joins your profile without you."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import FakeClient, World, make_repo
from tests.slice2.test_queue import reading, start_day, turn
from tests.slice4.test_gate import prompt
from threadline.contracts.interpretations import QuestionGrade, QuestionsOutput, TurnOutput
from threadline.evals import report
from threadline.llm.client import NotConfigured


class Scripted(FakeClient):
    """Claude for turn readings and the question judge; rules for the rest."""

    def __init__(self, replies: dict) -> None:
        super().__init__(replies)

    def complete(self, req, output):
        if output not in (TurnOutput, QuestionsOutput):
            raise NotConfigured("rules")
        return super().complete(req, output)


def judged(req) -> QuestionsOutput:
    n = req.user.count("\n[")
    return QuestionsOutput(
        grades=tuple(
            QuestionGrade(n=i, quote=f"question {i}", score=1 + i % 2, sharper=f"Ask {i} with your guess first")
            for i in range(1, n + 1)
        ),
        pattern="Most questions asked for a fix without saying what you suspected.",
    )


def test_your_labels_raise_the_bar_for_growth_mode(tmp_path: Path) -> None:
    w = World(
        tmp_path, full=True, client=Scripted({TurnOutput: lambda req: reading(value="medium"), QuestionsOutput: judged})
    )
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    for i in range(5):
        turn(w, repo, f"p{i}", session=f"s{i}")
        [item] = [x for x in w.today().queue if x.session_id == f"s{i}"]
        assert item.request_id and item.mode == "growth"
        w.act("opportunity.rated", session_id=f"s{i}", request_id=item.request_id, worth=False)
    turn(w, repo, "p9", session="s9")
    [item] = [x for x in w.today().queue if x.session_id == "s9"]
    assert item.mode == "efficient" and item.question is None  # medium no longer counts as worth it
    p, _ = prompt(w, repo, "Should we split by time or at random?", "q1", session="s9")
    assert p.growth == "none"  # nor does the fast check fire on it
    ev = {e.name: e for e in report(w.state)}
    assert ev["opportunity precision"].value == 0.0 and ev["opportunity precision"].n == 5
    assert "'high'" in ev["opportunity bar"].detail


def test_the_evening_grades_your_questions_and_you_can_say_if_it_was_fair(tmp_path: Path) -> None:
    w = World(tmp_path, full=True, client=Scripted({TurnOutput: lambda req: reading(), QuestionsOutput: judged}))
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    for i, text in enumerate(
        [
            "Fix the failing eval split test please, it is broken again",
            "Should we dedupe before or after the split? I suspect after leaks rows",
            "Why does the loader double count rows when the cache is warm?",
        ]
    ):
        prompt(w, repo, text, f"q{i}")
    w.act("evening.started")
    calls = [c for c in w.client.calls if c[0] == "QuestionsOutput"]
    assert len(calls) == 1 and "[3]" in calls[0][1].user
    r = w.service.review(7)
    [today] = r.days
    assert today.questions is not None and r.patterns
    q = r.questions[0]
    assert q.score == 1 and q.sharper  # the weakest first
    w.act("judgment.rated", request_id=q.request_id, n=q.n, agree=False)
    assert w.service.review(7).questions[-1].fair is False  # labelled ones go last
    w.act("evening.started")  # once a day
    assert len([c for c in w.client.calls if c[0] == "QuestionsOutput"]) == 1


def test_profile_proposals_are_questions_and_wait_for_you(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        full=True,
        client=Scripted(
            {TurnOutput: lambda req: reading(faculties=("statistical reasoning",)), QuestionsOutput: judged}
        ),
    )
    start_day(w)
    repo = make_repo(tmp_path, "evals")
    for i in range(4):
        turn(w, repo, f"p{i}", session=f"s{i}")
    w.act("evening.started")
    w.act("day.closed")
    [p] = w.service.review(7).profile
    assert p.kind == "growth_area" and p.status == "proposed" and p.text.endswith("?")
    assert w.service.review(7).growth_areas == []
    w.act("profile.dismissed", proposal_id=p.id)
    assert w.service.review(7).profile == []
    w.clock.advance(days=1)
    start_day(w)
    for i in range(4):
        turn(w, repo, f"r{i}", session=f"t{i}")
    w.act("evening.started")
    w.act("day.closed")
    assert w.service.review(7).profile == []  # never raised again


def test_estimates_you_correct_calibrate_the_rest(tmp_path: Path) -> None:
    from threadline.domain.measures import estimate_ratio, opportunity_bar

    assert estimate_ratio([(30, 60), (40, 80), (20, 40)]) == 2.0
    assert estimate_ratio([(30, 45), (40, 60)]) == 1.0  # too few to say
    assert opportunity_bar([("medium", True)] * 3 + [("medium", False)] * 2) == "medium"
    assert opportunity_bar([("medium", False)] * 4 + [("medium", True)]) == "high"
