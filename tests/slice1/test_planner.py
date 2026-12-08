"""The day planner reads the code behind today's intentions, then proposes
what each involves, what done means, the minutes it takes, what informs what,
and the day's blocks.

A scripted stand-in plays Claude (reading code is Claude Code's job, tested in
tests/unit/test_claude_code.py). Everything after the model's output is the
real path: the reconciler, the day projection, the forecast and the blocks.
"""

from __future__ import annotations

import json

from tests.conftest import FakeClient, World
from tests.slice1.helpers import new_id
from threadline.contracts.interpretations import (
    IntentionOut,
    IntentOutput,
    PlannedBlockOut,
    PlannerOutput,
    PlanOutput,
    RelationOut,
    ResearchOut,
)
from threadline.llm.client import Fatal

SAID = "Fix the login redirect. Add rate limiting to the API. Understand how the session store works. Call the dentist."
FOUND = {
    "Fix": ResearchOut(
        id="",
        project="webapp",
        involves=("auth/callback.py builds the same redirect and needs the fix too",),
        done_when=("Signing in from /settings lands back on /settings",),
        minutes=40,
        minutes_why="Two call sites and one integration test to update.",
        looked_at=("auth/login.py", "auth/callback.py"),
        confidence="read",
    ),
    "Add": ResearchOut(
        id="",
        project="webapp",
        involves=("No shared middleware yet: each router registers its own", "Redis is not in the dev compose file"),
        done_when=("A burst of 100 requests gets 429s after the limit",),
        minutes=150,
        minutes_why="Needs a middleware decision first; will not finish in one sitting.",
        looked_at=("api/app.py",),
        confidence="read",
    ),
    "Understand": ResearchOut(
        id="", project="webapp", minutes=45, minutes_why="One module, 300 lines.", confidence="read"
    ),
    "Call": ResearchOut(id="", minutes=10, minutes_why="A phone call.", confidence="guess"),
}


def _by(data: dict) -> dict[str, str]:
    return {i["title"].split()[0]: i["id"] for i in data["intentions"]}


def default_plan(data: dict) -> PlannerOutput:
    by = _by(data)
    return PlannerOutput(
        intentions=tuple(FOUND[k].model_copy(update={"id": cid}) for k, cid in by.items() if k in FOUND),
        relations=(
            RelationOut(
                kind="informs", source=by["Understand"], target=by["Fix"], why="the redirect reads the session"
            ),
        ),
        blocks=(
            PlannedBlockOut(
                title="Sessions and login", intentions=(by["Understand"], by["Fix"]), why="both live in the session"
            ),
            PlannedBlockOut(title="API rate limiting", intentions=(by["Add"],), why="its own subsystem"),
            PlannedBlockOut(title="Dentist", intentions=(by["Call"],), why="not code"),
        ),
        note="The rate limiting alone is most of an afternoon.",
    )


def scripted(plan=default_plan, during=None) -> FakeClient:
    """Plays Claude: one intention per sentence, then ``plan`` for the planner.
    ``during`` runs while the planner is "reading", to stage what you do meanwhile."""

    def intent(req) -> IntentOutput:
        parts = [p.strip() for p in json.loads(req.user)["transcript"].split(".") if p.strip()]
        return IntentOutput(
            intentions=tuple(
                IntentionOut(
                    op="add",
                    ref=f"n{i}",
                    title=part,
                    kind="development" if part.lower().startswith("understand") else "intention",
                    quote=part,
                )
                for i, part in enumerate(parts, 1)
            )
        )

    def planner(req) -> PlannerOutput:
        data = json.loads(req.user)
        if during:
            during.pop(0)(data)
        return plan(data)

    return FakeClient(
        {IntentOutput: intent, PlannerOutput: planner, PlanOutput: lambda req: PlanOutput(suggestions=())}
    )


def _submit(w: World, text: str = SAID) -> None:
    w.act("intake.submitted", submission_id=new_id(), transcript=text)


def _ids(w: World) -> dict[str, str]:
    return {i.title.split()[0]: i.id for i in w.today().intentions}


def _work(w: World):
    return [b for b in w.today().blocks if b.kind in ("deep", "development")]


def _one(w: World, word: str):
    return next(i for i in w.today().intentions if i.title.startswith(word))


def _runs(w: World) -> int:
    return sum(1 for name, _ in w.client.calls if name == "PlannerOutput")


# --- what it proposes ---------------------------------------------------------------------
def test_the_planner_sizes_each_intention_and_forms_the_blocks(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    v = w.today()
    assert v.planned and v.plan_note == "The rate limiting alone is most of an afternoon."

    fix = _one(w, "Fix")
    assert (fix.est_min, fix.est_basis) == (40, "researched")
    assert fix.checks == ["Signing in from /settings lands back on /settings"], "what done means, from the code"
    assert fix.research.involves == ["auth/callback.py builds the same redirect and needs the fix too"]
    assert fix.research.looked_at == ["auth/login.py", "auth/callback.py"] and fix.research.confidence == "read"
    assert _one(w, "Call").research.confidence == "guess"
    assert _one(w, "Understand").relates == ["informs Fix the login redirect"]

    assert [(c.name, len(c.ids)) for c in v.contexts] == [("Sessions and login", 2), (None, 1), (None, 1)]
    first, second, third = _work(w)
    assert (first.title, first.items, first.in_agent_windows) == (
        "Sessions and login",
        ["Fix the login redirect"],
        ["Understand how the session store works"],
    )
    assert first.why == "both live in the session" and first.minutes == 40, "the study fills the agent windows"
    assert (second.title, second.minutes) == ("Add rate limiting to the API", 120), "one block holds at most 120"
    assert second.why == "its own subsystem" and third.title == "Call the dentist"

    assert v.forecast.reasons == ["You haven't confirmed the grouping yet."], "sized from code is a basis"
    assert v.forecast.need_min == 40 + 120 + 10 + 30 + 3 * 5, "today's part of the long one, plus batch and switches"
    assert v.analysis.pending == [] and "day_planner" not in v.analysis.fallback


def test_the_planners_order_stands_even_with_learning_first(tmp_path):
    def study_first(data):
        by = _by(data)
        plan = default_plan(data)
        return plan.model_copy(
            update={
                "relations": (),
                "blocks": (
                    PlannedBlockOut(title="Session store", intentions=(by["Understand"],), why="read it first"),
                    PlannedBlockOut(title="Dentist", intentions=(by["Call"],), why=""),
                    PlannedBlockOut(title="Login", intentions=(by["Fix"],), why=""),
                    PlannedBlockOut(title="Rate limiting", intentions=(by["Add"],), why=""),
                ),
            }
        )

    w = World(tmp_path, full=True, client=scripted(study_first))
    _submit(w)
    assert [b.title for b in _work(w)] == [
        "Understand how the session store works",
        "Call the dentist",
        "Fix the login redirect",
        "Add rate limiting to the API",
    ]
    assert _work(w)[0].kind == "development" and _work(w)[0].minutes == 45


def test_what_it_was_given_to_read(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    repo = tmp_path / "webapp"
    repo.mkdir()
    w.jobs.runner.projects = lambda roots: [{"name": "webapp", "aliases": ["web app"], "paths": [str(repo)]}]
    _submit(w)
    req = next(r for name, r in w.client.calls if name == "PlannerOutput")
    body = json.loads(req.user)
    assert req.tools == ("Read", "Grep", "Glob") and req.dirs == (str(repo),)
    assert body["said"] == [SAID] and body["projects"][0]["aliases"] == ["web app"]
    assert next(i["title"] for i in body["intentions"]) == "Fix the login redirect"
    assert body["rules"] == {"max_block_min": 120}


def test_it_renames_a_garbled_title_but_never_one_you_wrote(tmp_path):
    def renaming(data):
        by = _by(data)
        plan = default_plan(data)
        named = {by["Fix"]: "Repair the post-login redirect", by["Call"]: "Book the dentist"}
        return plan.model_copy(
            update={"intentions": tuple(r.model_copy(update={"title": named.get(r.id)}) for r in plan.intentions)}
        )

    w = World(tmp_path, full=True, client=scripted(renaming, during=[lambda data: None]))
    w.jobs.paused = True
    _submit(w)
    parse = next(r for r in w.state.evidence.pending() if r.analyzer == "intent_parser")
    w.reactor.ingest([w.jobs.runner.execute(parse)])  # the parse lands; the planner is still reading
    w.act("candidate.edited", candidate_id=_ids(w)["Call"], title="Call Dr. Okafor's office")
    w.jobs.paused = False
    w.jobs.drain()
    titles = [i.title for i in w.today().intentions]
    assert "Repair the post-login redirect" in titles and "Fix the login redirect" not in titles
    assert "Call Dr. Okafor's office" in titles and "Book the dentist" not in titles
    assert _work(w)[0].items == ["Repair the post-login redirect"]


def test_a_fragment_is_left_out_and_said_so_unless_you_touched_it(tmp_path):
    def trimming(data):
        by = _by(data)
        plan = default_plan(data)
        flagged = {by["Call"], by["Add"]}
        return plan.model_copy(
            update={
                "intentions": tuple(
                    r.model_copy(update={"leave_out": True, "minutes": 0, "minutes_why": "a fragment of another one"})
                    if r.id in flagged
                    else r
                    for r in plan.intentions
                )
            }
        )

    w = World(tmp_path, full=True, client=scripted(trimming, during=[lambda data: None]))
    w.jobs.paused = True
    _submit(w)
    parse = next(r for r in w.state.evidence.pending() if r.analyzer == "intent_parser")
    w.reactor.ingest([w.jobs.runner.execute(parse)])
    w.act("candidate.edited", candidate_id=_ids(w)["Add"], est_min=60)  # yours now: it stays
    w.jobs.paused = False
    w.jobs.drain()
    v = w.today()
    assert [i.title.split()[0] for i in v.intentions] == ["Understand", "Fix", "Add"]
    assert v.plan_note.endswith("Left out “Call the dentist”: a fragment of another one")
    assert [b.title for b in _work(w)] == ["Sessions and login", "Add rate limiting to the API"]


def test_it_may_not_leave_out_most_of_the_day(tmp_path):
    def gutting(data):
        plan = default_plan(data)
        return plan.model_copy(
            update={"intentions": tuple(r.model_copy(update={"leave_out": True}) for r in plan.intentions)}
        )

    w = World(tmp_path, full=True, client=scripted(gutting))
    _submit(w)
    assert len(w.today().intentions) == 4


def test_each_node_gets_a_short_task_title_but_yours_wins(tmp_path):
    def labelled(data):
        by = _by(data)
        plan = default_plan(data)
        short = {by["Fix"]: "Fix login redirect", by["Call"]: "Call dentist", by["Add"]: "Add API rate limits"}
        return plan.model_copy(
            update={"intentions": tuple(r.model_copy(update={"label": short.get(r.id, "")}) for r in plan.intentions)}
        )

    w = World(tmp_path, full=True, client=scripted(labelled))
    _submit(w)
    fix, add = _one(w, "Fix"), _one(w, "Add")
    assert (fix.title, fix.label) == ("Fix the login redirect", "Fix login redirect"), "the full title is kept"
    assert _one(w, "Understand").label == "Understand how the session store works", "no label: the title"
    assert [b.title for b in _work(w)][1:] == ["Add API rate limits", "Call dentist"], "a block of one takes its label"
    w.act("candidate.edited", candidate_id=add.id, title="Rate-limit the public API")
    assert _one(w, "Rate").label == "Rate-limit the public API"
    assert _work(w)[1].title == "Rate-limit the public API"


# --- yours comes first --------------------------------------------------------------------
def test_your_estimate_context_and_rejections_outrank_the_planner(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    ids = _ids(w)
    w.act("candidate.edited", candidate_id=ids["Fix"], est_min=20)
    w.act("context.set", candidate_id=ids["Fix"], context=None)
    w.act("relation.rejected", source_id=ids["Understand"], target_id=ids["Fix"])
    fix = _one(w, "Fix")
    assert (fix.est_min, fix.est_basis, fix.research.est_min) == (20, "yours", 40), "its number stays visible"
    assert [(c.name, len(c.ids)) for c in w.today().contexts][:2] == [(None, 1), (None, 1)]

    _submit(w, "Write the changelog")  # a new parse: the planner runs again and proposes the same blocks
    assert _runs(w) == 2
    v = w.today()
    fix = _one(w, "Fix")
    assert (fix.est_min, fix.context) == (20, None), "you put it on its own, at 20 minutes"
    assert v.relations == [], "a pair you said is unrelated stays unrelated"
    assert all(len(c.ids) == 1 for c in v.contexts)


def test_your_checks_replace_the_proposed_ones(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    groups = [
        {"candidate_id": i.id, "title": i.title, "kind": i.kind, "checks": i.checks} for i in w.today().intentions
    ]
    next(g for g in groups if g["title"].startswith("Fix"))["checks"] = ["The redirect test passes"]
    w.act("grouping.set", groups=groups)
    assert _one(w, "Fix").checks == ["The redirect test passes"]
    assert _one(w, "Add").checks == ["A burst of 100 requests gets 429s after the limit"], "confirmed as proposed"
    assert _one(w, "Fix").research.checks == ["Signing in from /settings lands back on /settings"]
    assert _runs(w) == 1, "confirming doesn't send it reading again"
    assert w.today().forecast.confidence == "firm", "reviewed, and every estimate has a basis"


def test_a_stated_estimate_is_kept_and_the_code_says_otherwise(tmp_path):
    def with_minutes(req) -> IntentOutput:
        return IntentOutput(
            intentions=(IntentionOut(op="add", ref="n1", title="Fix the login redirect", quote="x", est_min=15),)
        )

    client = scripted(
        lambda data: PlannerOutput(intentions=(FOUND["Fix"].model_copy(update={"id": _by(data)["Fix"]}),))
    )
    client.responses[IntentOutput] = with_minutes
    w = World(tmp_path, full=True, client=client)
    _submit(w, "Fix the login redirect, fifteen minutes")
    fix = _one(w, "Fix")
    assert (fix.est_min, fix.est_basis, fix.research.est_min) == (15, "stated", 40)
    assert not w.today().planned, "it sized the work but proposed no blocks, so the contexts stay as they were"


# --- what it may not do -------------------------------------------------------------------
def test_a_careless_plan_is_made_whole(tmp_path):
    def careless(data):
        by = _by(data)
        return PlannerOutput(
            intentions=(
                FOUND["Fix"].model_copy(update={"id": by["Fix"], "minutes": 9000}),
                FOUND["Add"].model_copy(update={"id": by["Add"], "minutes": 3}),
                FOUND["Fix"].model_copy(update={"id": by["Fix"], "minutes": 1}),  # twice: the first stands
                FOUND["Call"].model_copy(update={"id": "no-such-intention"}),
            ),
            relations=(
                RelationOut(kind="depends_on", source=by["Fix"], target=by["Add"], why="a"),
                RelationOut(kind="depends_on", source=by["Add"], target=by["Fix"], why="a cycle"),
                RelationOut(kind="informs", source=by["Call"], target="no-such-intention", why="nothing"),
                RelationOut(kind="informs", source=by["Understand"], target=by["Fix"], why="b", evidence="never said"),
            ),
            blocks=(
                PlannedBlockOut(title="Work", intentions=(by["Fix"], "no-such-intention"), why=""),
                PlannedBlockOut(title="Work", intentions=(by["Add"], by["Fix"]), why=""),  # Fix again, same title
                PlannedBlockOut(title="Empty", intentions=(), why=""),
            ),
        )

    w = World(tmp_path, full=True, client=scripted(careless))
    _submit(w)
    v = w.today()
    assert (_one(w, "Fix").est_min, _one(w, "Add").est_min) == (600, 5), "minutes are kept within reason"
    assert _one(w, "Understand").research is None and _one(w, "Understand").est_basis == "default"
    assert [(r.kind, r.why, r.basis) for r in v.relations] == [
        ("depends_on", "a", "inferred"),
        ("informs", "b", "inferred"),
    ]
    assert sorted(i for c in v.contexts for i in c.ids) == sorted(i.id for i in v.intentions), "each exactly once"
    assert all(len(c.ids) == 1 for c in v.contexts), "the two blocks named Work stayed two blocks"
    assert [b.title for b in _work(w)][:2] == ["Add rate limiting to the API", "Fix the login redirect"], (
        "Fix waits for what it depends on"
    )
    assert _runs(w) == 1, "an intention it skipped isn't asked about again and again"


def test_a_plan_for_an_older_graph_is_set_aside(tmp_path):
    w: World

    def more(data):  # while the planner reads, you add an intention and its parse lands
        _submit(w, "Write the changelog")
        parse = next(r for r in w.state.evidence.pending() if r.analyzer == "intent_parser")
        w.reactor.ingest([w.jobs.runner.execute(parse)])

    w = World(tmp_path, full=True, client=scripted(during=[more, lambda data: None]))
    _submit(w)
    assert [s.payload.reason for s in w.of_type("result.set_aside")] == ["graph changed since the request"]
    assert _runs(w) == 2 and len(w.of_type("day.planned")) == 2, "the stale plan is evidence, not state"
    v = w.today()
    assert v.planned and len(v.intentions) == 5 and v.analysis.pending == []
    assert _one(w, "Write").research is None and _one(w, "Fix").research is not None


def test_after_you_accept_the_plan_only_the_research_is_added(tmp_path):
    w: World
    accepted: list[str] = []

    def accept(data):
        d = w.today()
        accepted.append(d.plan_id)
        w.act("plan.accepted", plan_id=d.plan_id, candidate_ids=[i.id for i in d.intentions])

    w = World(tmp_path, full=True, client=scripted(during=[accept]))
    _submit(w)
    v = w.today()
    assert v.accepted and not v.planned and all(len(c.ids) == 1 for c in v.contexts), "your accepted plan stands"
    assert _one(w, "Fix").research.involves and v.relations == []
    assert v.plan_id == accepted[0], "no new plan was proposed over the one you accepted"


def test_an_intention_you_add_while_grouping_gets_read_too(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    groups = [
        {"candidate_id": i.id, "title": i.title, "kind": i.kind, "checks": i.checks} for i in w.today().intentions
    ]
    w.act("grouping.set", groups=[*groups, {"candidate_id": new_id(), "title": "Fix the logout redirect"}])
    assert _runs(w) == 2
    asked = json.loads(w.client.calls[-1][1].user)["intentions"]
    assert asked[-1]["title"] == "Fix the logout redirect" and len(asked) == 5


def test_you_can_ask_it_to_read_again_but_not_twice_at_once(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    w.act("planning.requested")
    assert _runs(w) == 2 and w.today().planned
    w.jobs.paused = True
    w.act("planning.requested")
    w.act("planning.requested")  # one is already on its way
    w.jobs.paused = False
    w.jobs.drain()
    assert _runs(w) == 3


# --- when it can't run --------------------------------------------------------------------
def test_without_claude_nothing_is_read_and_the_day_is_as_before(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w)
    v = w.today()
    assert not v.planned and all(i.research is None for i in v.intentions)
    assert "day_planner" in v.analysis.fallback and v.analysis.pending == []
    assert v.blocks, "the rule-based plan is still proposed"


def test_a_failed_run_is_reported_and_the_proposal_from_your_words_stands(tmp_path):
    def broken(data):
        raise Fatal("Claude Code took longer than 600s")

    w = World(tmp_path, full=True, client=scripted(broken))
    _submit(w)
    v = w.today()
    assert v.analysis.failed == ["day_planner"] and v.analysis.pending == []
    assert len(v.intentions) == 4 and v.blocks and not v.planned
    w.client.responses[PlannerOutput] = lambda req: default_plan(json.loads(req.user))
    w.act("planning.requested")
    v = w.today()
    assert v.planned and v.analysis.failed == [], "asking again is the retry"
