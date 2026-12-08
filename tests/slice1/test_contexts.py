"""Intentions that share an intellectual context are orchestrated together:
one block per context, learning in the agent windows, dependencies in order.

As in test_grouping, a scripted stand-in plays Claude; everything after the
model's output is the real path. Basic mode runs the real fallback.
"""

from __future__ import annotations

import json

from tests.conftest import FakeClient, World
from tests.slice1.helpers import new_id
from threadline.contracts.interpretations import IntentionOut, IntentOutput, PlanOutput, RelationOut

FIVE = (
    "Review Carekind's event classification architecture. Improve Carekind's evaluation pipeline. "
    "Understand how to measure classification accuracy. Investigate Ring integration. Develop Threadline."
)
CTX = "CareKind event classification"


def scripted(relations=None, context_for_updates: str | None = None) -> FakeClient:
    """Plays Claude: one intention per sentence. The three CareKind sentences
    share a context, and the accuracy study informs the evaluation pipeline."""

    def intent(req) -> IntentOutput:
        data = json.loads(req.user)
        parts = [p.strip() for p in data["transcript"].split(".") if p.strip()]
        out = []
        for i, part in enumerate(parts, 1):
            low = part.lower()
            kind = "development" if low.startswith("understand") else "intention"
            ctx = CTX if ("carekind" in low or "classification" in low) else None
            out.append(IntentionOut(op="add", ref=f"n{i}", title=part, kind=kind, quote=part, context=ctx))
        if context_for_updates:
            out += [IntentionOut(op="update", ref=c["id"], context=context_for_updates) for c in data["candidates"]]
        rels = (
            relations(data, parts)
            if relations
            else (
                (RelationOut(kind="informs", source="n3", target="n2", why="accuracy metrics shape the pipeline"),)
                if len(parts) >= 3 and "accuracy" in parts[2]
                else ()
            )
        )
        return IntentOutput(intentions=tuple(out), relations=tuple(rels))

    return FakeClient({IntentOutput: intent, PlanOutput: lambda req: PlanOutput(suggestions=())})


def _submit(w: World, text: str = FIVE) -> None:
    w.act("intake.submitted", submission_id=new_id(), transcript=text)


def _deep(w: World):
    return [b for b in w.today().blocks if b.kind in ("deep", "development")]


def _ids(w: World) -> dict[str, str]:
    return {i.title.split()[0]: i.id for i in w.today().intentions}  # Review, Improve, Understand, Investigate, Develop


# --- the five-intention morning ---------------------------------------------------------
def test_shared_context_becomes_one_block_with_learning_in_agent_windows(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    v = w.today()
    ids = _ids(w)
    assert [(c.name, len(c.ids)) for c in v.contexts] == [(CTX, 3), (None, 1), (None, 1)]
    care, ring, thread = _deep(w)
    assert care.title == CTX and care.context == CTX
    assert care.items == [
        "Review Carekind's event classification architecture",
        "Improve Carekind's evaluation pipeline",
    ]
    assert care.in_agent_windows == ["Understand how to measure classification accuracy"]
    assert care.minutes == 90, "two pieces of work; the study fills agent windows and takes no scheduled time"
    assert [ring.title, thread.title] == ["Investigate Ring integration", "Develop Threadline"]
    assert [b.kind for b in v.blocks] == ["deep", "batch", "deep", "deep"], "no separate block for the study"
    study = next(i for i in v.intentions if i.id == ids["Understand"])
    assert study.in_agent_windows and study.context == CTX
    # 4 pieces of timed work, a batch block, and transitions between 4 blocks.
    assert v.forecast.need_min == 4 * 45 + 30 + 3 * 5
    [rel] = v.relations
    assert (rel.kind, rel.source_title.split()[0], rel.target_title.split()[0]) == ("informs", "Understand", "Improve")
    assert rel.basis == "inferred" and rel.origin == "proposed"
    assert "4 of 4 estimates are defaults, not yours." in v.forecast.reasons, (
        "the study isn't timed, so it isn't counted"
    )


def test_accepting_and_checking_in_on_a_context_block(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    ids = _ids(w)
    v = w.today()
    w.act("plan.accepted", plan_id=v.plan_id, candidate_ids=[i.id for i in v.intentions])
    care = _deep(w)[0]
    w.act("block.started", block_id=care.block_id)
    w.act("checkpoint.opened", block_id=care.block_id)
    cp = w.today().checkpoint
    assert [i.title.split()[0] for i in cp.items] == ["Review", "Improve", "Understand"]
    w.act(
        "checkpoint.completed",
        block_id=care.block_id,
        outcome="unfinished",
        resume_note="pipeline half done",
        completed_ids=[ids["Review"]],
    )
    status = {o.title.split()[0]: o.status for o in w.state.objectives.values()}
    assert status["Review"] == "completed" and status["Improve"] == "open" and status["Understand"] == "open"
    assert w.state.objectives[ids["Improve"]].resume_note == "pipeline half done"


# --- your corrections are authoritative ------------------------------------------------------
def test_taking_an_intention_out_of_a_context(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    ids = _ids(w)
    w.act("context.set", candidate_id=ids["Understand"], context=None)
    assert _deep(w)[0].in_agent_windows == ["Understand how to measure classification accuracy"], (
        "still joined by the informs relation"
    )
    w.act("relation.rejected", source_id=ids["Understand"], target_id=ids["Improve"])
    v = w.today()
    assert v.relations == []
    assert (v.contexts[0].name, len(v.contexts[0].ids)) == (CTX, 2)
    blocks = _deep(w)
    assert blocks[0].in_agent_windows == [] and blocks[-1].kind == "development"
    assert blocks[-1].title == "Understand how to measure classification accuracy"
    assert v.forecast.need_min == 4 * 45 + 30 + 30 + 4 * 5, "the study is timed again (30 min by default)"


def test_adding_to_a_context_and_splitting_long_contexts(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    ids = _ids(w)
    w.act("context.set", candidate_id=ids["Investigate"], context=CTX)
    blocks = _deep(w)
    assert [b.title for b in blocks] == [f"{CTX} (1 of 2)", f"{CTX} (2 of 2)", "Develop Threadline"]
    assert sum(len(b.items) for b in blocks[:2]) == 3 and all(b.minutes <= 120 for b in blocks)
    assert next(i for i in w.today().intentions if i.id == ids["Investigate"]).origin == "you"


def test_a_dependency_you_add_orders_the_blocks(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    ids = _ids(w)
    w.act("relation.added", kind="depends_on", source_id=ids["Review"], target_id=ids["Develop"])
    assert [b.title for b in _deep(w)] == ["Develop Threadline", CTX, "Investigate Ring integration"]
    rel = next(r for r in w.today().relations if r.kind == "depends_on")
    assert rel.origin == "you"
    w.act("relation.rejected", source_id=ids["Review"], target_id=ids["Develop"])
    assert _deep(w)[0].title == CTX


def test_later_proposals_never_override_your_context_or_revive_a_rejected_relation(tmp_path):
    def again(data, parts):
        by = {c["title"].split()[0]: c["id"] for c in data["candidates"]}
        if "Understand" in by:  # the second submission: propose the rejected relation again
            return (RelationOut(kind="informs", source=by["Understand"], target=by["Improve"], why="again"),)
        return (RelationOut(kind="informs", source="n3", target="n2", why="accuracy metrics shape the pipeline"),)

    w = World(tmp_path, full=True, client=scripted(relations=again, context_for_updates="Everything"))
    _submit(w)
    ids = _ids(w)
    w.act("context.set", candidate_id=ids["Develop"], context=None)
    w.act("relation.rejected", source_id=ids["Understand"], target_id=ids["Improve"])
    _submit(w, "Call the landlord")  # this parse proposes "Everything" for all, and the relation again
    v = w.today()
    develop = next(i for i in v.intentions if i.id == ids["Develop"])
    assert develop.context is None, "you put it on its own"
    assert v.relations == [], "a pair you said is unrelated stays unrelated"


def test_cycles_and_unsupported_evidence_are_handled(tmp_path):
    def rels(data, parts):
        return (
            RelationOut(kind="depends_on", source="n1", target="n2", why="a"),
            RelationOut(kind="depends_on", source="n2", target="n1", why="b"),  # would make a cycle
            RelationOut(kind="informs", source="n1", target="n2", why="c", evidence="so I can ship the fix"),
            RelationOut(kind="informs", source="n2", target="n1", why="d", evidence="words never said"),
            RelationOut(kind="informs", source="n1", target="n9", why="e"),  # no such intention
        )

    w = World(tmp_path, full=True, client=scripted(relations=rels))
    _submit(w, "Read the paper so I can ship the fix. Ship the fix")
    got = {(r.kind, r.source_title.split()[0], r.basis, r.evidence) for r in w.today().relations}
    assert got == {
        ("depends_on", "Read", "inferred", ""),
        ("informs", "Read", "stated", "so I can ship the fix"),
        ("informs", "Ship", "inferred", ""),
    }


# --- basic mode: no credentials -------------------------------------------------------------
def test_basic_mode_groups_only_on_clear_overlap(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w)
    v = w.today()
    assert len(v.intentions) == 5, "short intentions like 'Develop Threadline' are kept"
    assert [(c.name, len(c.ids)) for c in v.contexts] == [("Carekind", 3), (None, 1), (None, 1)]
    care = _deep(w)[0]
    assert care.title == "Carekind" and len(care.items) == 2 and len(care.in_agent_windows) == 1
    assert v.relations == [], "basic mode can't tell what informs what, so it doesn't claim to"


def test_basic_mode_leaves_unrelated_intentions_alone(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w, "Finish the board deck. Review the hiring rubric. Tidy up the garden planner app")
    v = w.today()
    assert all(c.name is None and len(c.ids) == 1 for c in v.contexts)
    assert [b.kind for b in v.blocks] == ["deep", "batch", "deep", "deep"]


def test_basic_mode_joins_a_later_addition_to_an_earlier_intention(tmp_path):
    w = World(tmp_path, full=True)
    _submit(w, "Review Carekind's event classification architecture. Develop Threadline")
    _submit(w, "Write the Carekind release notes")
    v = w.today()
    assert [(c.name, len(c.ids)) for c in v.contexts] == [("Carekind", 2), (None, 1)]


# --- grouping corrections keep contexts --------------------------------------------------------
def test_regrouping_keeps_contexts(tmp_path):
    w = World(tmp_path, full=True, client=scripted())
    _submit(w)
    v = w.today()
    groups = [{"candidate_id": i.id, "title": i.title, "kind": i.kind, "checks": i.checks} for i in v.intentions[:4]]
    w.act("grouping.set", groups=groups)  # removes "Develop Threadline", confirms the rest
    v = w.today()
    assert [(c.name, len(c.ids)) for c in v.contexts] == [(CTX, 3), (None, 1)]
    assert len(_deep(w)) == 2
