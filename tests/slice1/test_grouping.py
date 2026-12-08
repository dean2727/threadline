"""The post-submit attention graph: grouping intentions and their success checks.

The Claude-backed path uses a scripted stand-in for Claude (no credentials
exist here); everything after the model's output is the real data path:
runner, interpretation, reconciler, projections, deciders and the TodayView.
Basic mode runs the real rule-based fallback with no credentials at all.
"""

from __future__ import annotations

import json
import uuid

from tests.conftest import FakeClient, World, hook_body, make_repo
from tests.slice1.helpers import new_id
from threadline.contracts.envelope import Event
from threadline.contracts.interpretations import IntentionOut, IntentOutput, LinkOut, PlanOutput

GPU = (
    "today I want to test the serverless GPU work with the two cameras in my apartment at 720p I'd like to see if I "
    "can get onboarding tested in the local mobile app and make sure both streams get processed and their events "
    "reach the cloud besides that I want to see where I'm at with Zero to Twenty so I'm prepared for Monday and "
    "perhaps set an intention for Dell work for the week"
)
OTHER = (
    "first thing I need to finish the quarterly board deck because Priya needs it by 4pm and make sure the revenue "
    "chart matches the finance export then I want to review the hiring rubric with fresh eyes and maybe tidy up the "
    "garden planner app if there's time"
)


def _quote(transcript: str, start: str, end: str) -> str:
    i = transcript.index(start)
    return transcript[i : transcript.index(end, i) + len(end)]


def scripted_claude() -> FakeClient:
    """A stand-in for Claude that returns what a good grouping looks like. It uses
    a project name only if the request's context offers it, and adds one link
    without evidence, which the reconciler must drop."""

    def intent(req) -> IntentOutput:
        data = json.loads(req.user)
        t = data["transcript"]
        if "serverless GPU" in t:
            name = "CareKind's" if "carekind" in data["context"]["projects"] else "the"
            unfinished = data["unfinished"]
            return IntentOutput(
                intentions=(
                    IntentionOut(
                        op="add",
                        ref="n1",
                        title=f"Validate {name} two-camera GPU pipeline",
                        kind="intention",
                        checks=(
                            "Onboard both cameras in the local app",
                            "Verify both 720p streams are processed",
                            "Verify their events reach cloud analysis",
                        ),
                        quote=_quote(t, "test the serverless", "reach the cloud"),
                        links=tuple(LinkOut(target_id=o["id"], why="same topic", evidence="") for o in unfinished),
                    ),
                    IntentionOut(
                        op="add",
                        ref="n2",
                        title="Review Zero to Twenty before Monday",
                        kind="intention",
                        quote=_quote(t, "see where I'm at", "for Monday"),
                    ),
                    IntentionOut(
                        op="add",
                        ref="n3",
                        title="Set a Dell work intention for the week",
                        kind="optional",
                        hedge="perhaps",
                        quote=_quote(t, "perhaps", "for the week"),
                    ),
                )
            )
        if "board deck" in t:
            return IntentOutput(
                intentions=(
                    IntentionOut(
                        op="add",
                        ref="n1",
                        title="Finish the quarterly board deck",
                        kind="commitment",
                        checks=("Revenue chart matches the finance export",),
                        quote=_quote(t, "finish the quarterly", "finance export"),
                    ),
                    IntentionOut(
                        op="add",
                        ref="n2",
                        title="Review the hiring rubric",
                        kind="intention",
                        quote=_quote(t, "review the hiring", "fresh eyes"),
                    ),
                    IntentionOut(
                        op="add",
                        ref="n3",
                        title="Tidy up the garden planner app",
                        kind="optional",
                        hedge="maybe",
                        quote=_quote(t, "maybe tidy", "if there's time"),
                    ),
                )
            )
        return IntentOutput(intentions=(IntentionOut(op="add", ref="n1", title=t[:40], quote=t),))

    return FakeClient({IntentOutput: intent, PlanOutput: lambda req: PlanOutput(suggestions=())})


def _with_carekind_thread(w: World, tmp) -> None:
    repo = make_repo(tmp, "carekind")
    w.service.handle_hook("claude-code", hook_body("SessionStart", at=w.clock(), cwd=repo, source="startup"))


def _submit(w: World, text: str) -> str:
    sid = new_id()
    w.act("intake.submitted", submission_id=sid, transcript=text)
    return sid


def _regroup(w: World, groups: list[dict]) -> None:
    w.act("grouping.set", groups=groups)


def _confirm(w: World) -> None:
    """Send the current grouping back unchanged: that is confirming it."""
    _regroup(
        w, [{"candidate_id": i.id, "title": i.title, "kind": i.kind, "checks": i.checks} for i in w.today().intentions]
    )


# --- nothing before Submit ------------------------------------------------------------------
def test_nothing_is_parsed_or_shown_before_submit(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    w.act("intake.started")
    w.act("intake.windows_set", windows=[{"start": "09:00", "end": "12:00"}])
    view = w.today()
    assert view.intentions == [] and view.transcripts == [] and view.forecast is None
    assert not [s for s in w.store.read() if s.type in ("analysis.requested", "graph.proposed", "intent.parsed")]


# --- the Claude-backed path -------------------------------------------------------------------
def test_claude_groups_goals_and_checks_for_the_dictated_example(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _with_carekind_thread(w, tmp_path)
    _submit(w, GPU)
    v = w.today()
    assert [i.title for i in v.intentions] == [
        "Validate CareKind's two-camera GPU pipeline",
        "Review Zero to Twenty before Monday",
        "Set a Dell work intention for the week",
    ]
    gpu, z2t, dell = v.intentions
    assert gpu.checks == [
        "Onboard both cameras in the local app",
        "Verify both 720p streams are processed",
        "Verify their events reach cloud analysis",
    ]
    assert [i.kind for i in v.intentions] == ["intention", "intention", "optional"], (
        "only the tentative goal is optional"
    )
    assert dell.hedge == "perhaps" and z2t.kind != "commitment"
    assert gpu.quote and "reach the cloud" in gpu.quote
    assert v.transcripts[0].text == GPU, "the original transcript stays available"
    assert all(i.est_basis == "default" for i in v.intentions)
    assert v.forecast.confidence == "provisional" and v.forecast.reasons, "no confident verdict yet"
    # The checks are what done means: one block for the goal, timed once.
    deep = [b for b in v.blocks if b.kind == "deep"]
    assert [b.title for b in deep] == [gpu.title, z2t.title, dell.title]
    assert deep[0].minutes == gpu.est_min


def test_project_name_only_when_context_supports_it(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _submit(w, GPU)  # no carekind thread known
    assert w.today().intentions[0].title == "Validate the two-camera GPU pipeline"


def test_a_link_without_evidence_in_your_words_is_dropped(tmp_path):
    from tests.slice1.helpers import run_yesterday

    w = World(tmp_path, full=True, client=scripted_claude())
    run_yesterday(w, tmp_path)  # leaves an unfinished objective the script links to without evidence
    w.act(
        "reflection.skipped",
        question_id="morning.explain_back.v1",
        cadence="morning",
        scope=w.today().explain_back.scope,
    )
    _submit(w, GPU)
    assert all(i.links == [] for i in w.today().intentions)


def test_unrelated_projects_group_the_same_way(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _submit(w, OTHER)
    v = w.today()
    assert [(i.title, i.kind) for i in v.intentions] == [
        ("Finish the quarterly board deck", "commitment"),
        ("Review the hiring rubric", "intention"),
        ("Tidy up the garden planner app", "optional"),
    ]
    assert v.intentions[0].checks == ["Revenue chart matches the finance export"]


# --- basic mode: no credentials ------------------------------------------------------------------
def test_basic_mode_splits_the_dictation_and_asks_for_review(tmp_path):
    w = World(tmp_path, full=True)  # FakeClient(available=False): the no-key path
    _submit(w, GPU)
    v = w.today()
    assert v.basic and v.needs_review and v.review_note, "the split is a guess, and the screen says so"
    assert len(v.intentions) >= 3, "never one paragraph-sized card"
    assert all(len(i.title.split()) <= 15 for i in v.intentions)
    assert [i.kind for i in v.intentions].count("optional") == 1
    assert next(i for i in v.intentions if i.kind == "optional").hedge == "perhaps"
    assert any("Make sure both streams" in c for i in v.intentions for c in i.checks)
    assert v.forecast.confidence == "provisional"


def test_basic_mode_unrelated_example(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w, OTHER)
    v = w.today()
    kinds = {i.title: i.kind for i in v.intentions}
    assert [k for k in kinds.values() if k == "optional"] == ["optional"]
    assert len(v.intentions) == 3, [i.title for i in v.intentions]
    assert all(len(i.title.split()) >= 3 for i in v.intentions), "no filler fragments as intentions"
    assert not any(c.lower().endswith((" then", " and")) for i in v.intentions for c in i.checks)
    deck = next(i for i in v.intentions if "board deck" in i.title.lower())
    assert deck.kind == "commitment" and deck.checks, (
        "the person and deadline make it a commitment; the check stays with it"
    )


def test_correcting_the_grouping_is_authoritative_and_enables_a_firm_verdict(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w, GPU)
    first, second, third, dell = w.today().intentions
    # Merge the onboarding clause into the GPU goal, as its checks.
    _regroup(
        w,
        [
            {
                "candidate_id": first.id,
                "title": "Validate the two-camera GPU pipeline",
                "kind": "intention",
                "checks": ["Onboard both cameras in the local app", *second.checks],
            },
            {"candidate_id": third.id, "title": "Review Zero to Twenty before Monday", "kind": "intention"},
            {"candidate_id": dell.id, "title": dell.title, "kind": "optional"},
        ],
    )
    v = w.today()
    assert [i.title for i in v.intentions] == [
        "Validate the two-camera GPU pipeline",
        "Review Zero to Twenty before Monday",
        dell.title,
    ]
    assert all(i.origin == "you" for i in v.intentions) and v.grouping_reviewed and not v.needs_review
    assert v.forecast.confidence == "provisional", "estimates are still defaults"
    assert "defaults" in " ".join(v.forecast.reasons)
    # Give every intention an estimate: now the verdict is firm.
    _regroup(
        w,
        [
            {"candidate_id": i.id, "title": i.title, "kind": i.kind, "checks": i.checks, "est_min": m}
            for i, m in zip(v.intentions, (90, 30, 20), strict=True)
        ],
    )
    v = w.today()
    assert [i.est_basis for i in v.intentions] == ["yours"] * 3
    assert v.forecast.confidence == "firm" and v.forecast.reasons == []
    assert sum(b.minutes for b in v.blocks if b.kind == "deep") == 140


def test_split_a_check_out_into_its_own_intention(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _submit(w, GPU)
    gpu, z2t, dell = w.today().intentions
    new = str(uuid.uuid4())
    _regroup(
        w,
        [
            {"candidate_id": gpu.id, "title": gpu.title, "kind": "intention", "checks": gpu.checks[:2]},
            {"candidate_id": new, "title": gpu.checks[2], "kind": "intention"},
            {"candidate_id": z2t.id, "title": z2t.title, "kind": z2t.kind},
            {"candidate_id": dell.id, "title": dell.title, "kind": dell.kind},
        ],
    )
    v = w.today()
    assert [i.title for i in v.intentions][:2] == [gpu.title, "Verify their events reach cloud analysis"]
    assert len(v.intentions[0].checks) == 2


# --- refresh, retries, late results ----------------------------------------------------------------
def test_refresh_and_retries_preserve_the_grouping(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    sid = _submit(w, GPU)
    w.act("intake.submitted", submission_id=sid, transcript=GPU)  # re-sent after a refresh
    ids = [i.id for i in w.today().intentions]
    groups = [
        {"candidate_id": ids[0], "title": "My GPU validation", "kind": "intention", "checks": ["it works"]},
        {"candidate_id": ids[1], "title": "Zero to Twenty", "kind": "intention"},
    ]
    action = new_id()
    w.service.act({"action_id": action, "type": "grouping.set", "groups": groups})
    w.service.act({"action_id": action, "type": "grouping.set", "groups": groups})  # a retried request
    assert len([s for s in w.store.read() if s.type == "grouping.set"]) == 1
    assert len([s for s in w.store.read() if s.type == "intake.submitted"]) == 1
    # A fresh daemon rebuilt from the log shows the same corrected graph.
    again = World(tmp_path, full=True, client=scripted_claude(), store=w.store)
    again.clock.at = w.clock.at
    assert again.today().intentions == w.today().intentions
    assert [i.title for i in again.today().intentions] == ["My GPU validation", "Zero to Twenty"]


def test_late_results_never_undo_your_grouping(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _submit(w, GPU)
    gpu, z2t, dell = w.today().intentions
    w.jobs.paused = True
    _submit(w, "Also call the landlord about the heater")  # its parse is still running...
    _regroup(
        w,
        [
            {"candidate_id": gpu.id, "title": "GPU check", "kind": "intention", "checks": ["streams ok"]},
            {"candidate_id": dell.id, "title": dell.title, "kind": "optional"},
        ],
    )  # ...when you regroup
    w.jobs.paused = False
    w.jobs.drain()
    v = w.today()
    titles = [i.title for i in v.intentions]
    assert titles[:2] == ["GPU check", dell.title], "your grouping stands"
    assert z2t.id not in [i.id for i in v.intentions], "what you removed stays removed"
    assert "Also call the landlord about the heater" in titles, "the late parse may still add new intentions"
    assert v.intentions[0].checks == ["streams ok"]


def test_confirming_unchanged_grouping_marks_it_reviewed(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    _submit(w, GPU)
    before = w.today()
    _confirm(w)
    after = w.today()
    assert after.grouping_reviewed and [i.title for i in after.intentions] == [i.title for i in before.intentions]
    assert all(i.origin == "you" for i in after.intentions)


# --- old logs ---------------------------------------------------------------------------------------
def test_v1_events_still_load_and_fold(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w, "Ship the fix")
    rid = next(s.id for s in w.store.read() if s.type == "analysis.requested")
    base = next(s.event for s in w.store.read() if s.type == "graph.proposed").model_dump(mode="json")
    v1_graph = {
        **base,
        "id": str(uuid.uuid4()),
        "source_key": "v1-graph",
        "v": 1,
        "payload": {
            "workday": base["payload"]["workday"],
            "request_id": str(rid),
            "candidates": [
                {
                    "candidate_id": "old-1",
                    "op": "add",
                    "title": "Old style",
                    "kind": "intention",
                    "est_min": 30,
                    "links": [{"target_id": "x", "why": "legacy"}],
                }
            ],
            "suggestions": [],
        },
    }
    ev = Event.model_validate_json(json.dumps(v1_graph))
    assert ev.v == 2 and ev.payload.candidates[0].est_basis == "stated" and ev.payload.candidates[0].checks == ()
    v1_parse = Event.model_validate(
        {
            **base,
            "kind": "interpretation",
            "type": "intent.parsed",
            "v": 1,
            "id": str(uuid.uuid4()),
            "source_key": "v1-parse",
            "policy": None,
            "llm": {
                "analyzer": "intent_parser",
                "prompt_id": "p",
                "prompt_version": "v1",
                "prompt_hash": "h",
                "model_requested": "m",
                "model_used": "m",
                "request_hash": "r",
                "output_hash": "o",
            },
            "payload": {
                "request_id": str(rid),
                "ops": [{"op": "add", "ref": "n1", "title": "Old", "links": [{"target_id": "t", "why": "w"}]}],
            },
        }
    )
    assert v1_parse.v == 2 and v1_parse.payload.intentions[0].links[0].evidence == ""
    w.reactor.ingest([ev])
    assert "Old style" in [i.title for i in w.today().intentions]


# --- Dispatch ----------------------------------------------------------------------------------------
def test_dispatch_separates_finished_agents_from_blocked_ones(tmp_path):
    w = World(tmp_path, full=True, client=scripted_claude())
    repo = make_repo(tmp_path, "api")
    w.service.handle_hook(
        "claude-code", hook_body("UserPromptSubmit", at=w.clock(), cwd=repo, prompt_id="p1", prompt="go")
    )
    w.service.handle_hook("claude-code", hook_body("Stop", at=w.clock.advance(minutes=1), cwd=repo, prompt_id="p1"))
    _submit(w, "Ship the fix")
    dispatch = next(b for b in w.today().blocks if b.kind == "dispatch")
    assert dispatch.agents_finished == ["api@main"] and dispatch.agents_blocked == []
    assert "unblock" not in " ".join(dispatch.lines).lower() and "not known" in dispatch.lines[0].lower()
