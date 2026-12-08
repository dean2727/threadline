"""Builds read models from state. Renders only: every verdict shown here (the
forecast, the plan, its concessions) was decided and logged by a decider."""

from __future__ import annotations

from datetime import date, datetime

from threadline import versioned
from threadline.contracts.views import (
    AnalysisView,
    AnswerView,
    BlockView,
    CheckpointItem,
    CheckpointView,
    ConcessionView,
    ContextView,
    ExplainBackView,
    ForecastView,
    IntentionView,
    LinkView,
    QuestionView,
    RelationView,
    ResearchView,
    SuggestionView,
    TodayView,
    TranscriptView,
    UnfinishedView,
)
from threadline.projections.day import Day
from threadline.projections.selectors import (
    contexts,
    effective_links,
    effective_relations,
    growth_minutes,
    live_candidates,
    thread_label,
    unfinished_before,
)
from threadline.projections.state import State

MORNING_EXPLAIN = "morning.explain_back.v1"
DAILY_EXPLAIN = "daily.explain_tomorrow.v1"
FALLBACK = "fallback:rules-v1"


def _answer(d: Day | None, qid: str, scope: str) -> AnswerView | None:
    a = d.answer(qid, scope) if d else None
    return AnswerView(choice=a.choice, text=a.text, skipped=a.skipped) if a else None


def explain_back(state: State, d: Day, llm_configured: bool) -> ExplainBackView | None:
    earlier = sorted((x for x in state.days.values() if x.workday < d.workday), key=lambda x: x.workday, reverse=True)
    for src in earlier:
        a = src.answer(DAILY_EXPLAIN, src.workday.isoformat())
        if a is None or a.skipped or not a.text:
            continue
        scope = src.workday.isoformat()
        mine = d.answer(MORNING_EXPLAIN, scope)
        view = ExplainBackView(
            scope=scope, asked=a.text, answered=mine is not None, answer=_answer(d, MORNING_EXPLAIN, scope)
        )
        if mine is not None and not mine.skipped:
            reqs = [
                r
                for r in state.evidence.requests.values()
                if r.analyzer == "explain_back_grader" and r.subject == mine.event_id
            ]
            if not reqs:
                view.grading = "none"
            elif reqs[-1].status == "done" and (g := state.evidence.results.get(reqs[-1].request_id)) is not None:
                view.grading, view.reference, view.missing = "done", g.reference, list(g.missing)
            elif reqs[-1].status == "failed":
                view.grading = "failed"
            else:
                view.grading = "pending" if llm_configured else "waiting_for_credentials"
        return view
    return None


def today(state: State, workday: date, now: datetime | None, *, llm_configured: bool, status_line: str) -> TodayView:
    d = state.days.get(workday) or Day(workday=workday)
    f = d.forecast

    def title(cid: str) -> str:
        c = d.candidates.get(cid)
        return c.eff_title if c else state.objectives[cid].title if cid in state.objectives else cid

    deferred = set(f.deferred) if f else set()
    efficient = set(f.efficient) if f else set()

    in_windows = {cid for b in (d.plan.blocks if d.plan else ()) for cid in b.concurrent}
    relates: dict[str, list[str]] = {}
    for r in effective_relations(d):
        if r.kind == "informs":
            relates.setdefault(r.source_id, []).append(f"informs {title(r.target_id)}")
        else:
            relates.setdefault(r.source_id, []).append(f"after {title(r.target_id)}")
    intentions = []
    for c in live_candidates(d):
        found = c.research
        links = [
            LinkView(
                target_id=ln.target_id,
                title=state.objectives[ln.target_id].title if ln.target_id in state.objectives else ln.target_id,
                why=ln.why,
                evidence=ln.evidence,
            )
            for ln in effective_links(d, c)
        ]
        intentions.append(
            IntentionView(
                id=c.candidate_id,
                title=c.eff_title,
                label=c.eff_label,
                kind=c.eff_kind,
                est_min=c.eff_est,
                origin="you" if c.yours else "proposed",
                links=links,
                checks=list(c.eff_checks),
                quote=c.quote,
                hedge=c.hedge if c.eff_kind == "optional" else None,
                est_basis=c.basis,
                research=ResearchView(
                    project=found.project,
                    label=found.label,
                    involves=list(found.involves),
                    checks=list(found.checks),
                    est_min=found.est_min,
                    est_why=found.est_why,
                    looked_at=list(found.looked_at),
                    confidence=found.confidence,
                )
                if found is not None and (found.est_min or found.involves or found.checks)
                else None,
                relates=relates.get(c.candidate_id, []),
                context=c.eff_context,
                in_agent_windows=c.candidate_id in in_windows,
                growth_min=growth_minutes(d, c.candidate_id),
                deferred=c.candidate_id in deferred,
                efficient=c.candidate_id in efficient,
            )
        )
    linked = {ln.target_id for c in live_candidates(d) for ln in effective_links(d, c)}
    unfinished = [
        UnfinishedView(
            id=o.objective_id,
            title=o.title,
            kind=o.kind,
            resume_note=o.resume_note,
            created_on=o.created_on,
            deferrals=o.deferrals,
            linked=o.objective_id in linked,
            decision=d.carry.get(o.objective_id),
        )
        for o in unfinished_before(state, workday)
    ]

    reqs = [r for r in state.evidence.requests.values() if r.workday == workday]
    fallback = sorted({r.analyzer for r in reqs if r.result_id and _model(state, r.request_id) == FALLBACK})
    analysis = AnalysisView(
        pending=sorted({r.analyzer for r in reqs if r.status == "pending"}),
        fallback=fallback,
        set_aside=sum(1 for r in reqs if r.status == "set_aside"),
        failed=sorted(a for a, r in {r.analyzer: r for r in reqs}.items() if r.status == "failed"),
    )

    blocks: list[BlockView] = []
    next_marked = False
    for b in d.plan.blocks if d.plan else ():
        run = d.runs.get(b.block_id)
        if run and run.outcome:
            st = "done"
        elif d.active_block == b.block_id:
            st = "active"
        elif not next_marked:
            st, next_marked = "next", True
        else:
            st = "later"
        left = None
        if run and st == "active" and now:
            left = b.minutes - int((now - run.started_at).total_seconds() // 60)
        blocks.append(
            BlockView(
                block_id=b.block_id,
                kind=b.kind,
                title=b.title,
                minutes=b.minutes,
                lines=list(b.lines),
                state=st,
                started_at=run.started_at if run else None,
                minutes_left=left,
                due=bool(run and run.due),
                threads=[thread_label(state, t) for t in sorted(run.threads)] if run else [],
                outcome=run.outcome if run else None,
                context=b.context,
                items=[title(x) for x in b.objective_ids if x not in b.concurrent],
                in_agent_windows=[title(x) for x in b.concurrent],
                item_ids=[x for x in b.objective_ids if x not in b.concurrent],
                window_ids=list(b.concurrent),
                why=b.why,
                agents_finished=[thread_label(state, x) for x in b.agents_finished],
                agents_blocked=[thread_label(state, x) for x in b.agents_blocked],
            )
        )
    active = next((b for b in blocks if b.state == "active"), None)

    checkpoint = None
    open_run = next((r for r in d.runs.values() if r.opened and not r.outcome), None)
    if open_run is not None and (b := d.block(open_run.block_id)) is not None:
        reqs_b = [
            r for r in state.evidence.requests.values() if r.analyzer == "block_exercise" and r.subject == b.block_id
        ]
        ex = state.evidence.latest("block_exercise", b.block_id)
        qids = list(d.selected.get(f"block@{b.block_id}", ()))
        checkpoint = CheckpointView(
            block_id=b.block_id,
            title=b.title,
            kind=b.kind,
            question_ids=qids,
            exercise=ex.question if ex else None,
            exercise_pending=bool(reqs_b and reqs_b[-1].status == "pending"),
            answers={q: a for q in qids if (a := _answer(d, q, b.block_id))},
            items=[CheckpointItem(id=x, title=title(x)) for x in b.objective_ids] if len(b.objective_ids) > 1 else [],
        )

    eb = explain_back(state, d, llm_configured)
    scope = workday.isoformat()
    if d.closed:
        phase = "closed"
    elif d.evening:
        phase = "evening"
    elif eb is not None and not eb.answered:
        phase = "morning"
    elif d.condition == "comparison":
        phase = "comparison"
    elif checkpoint is not None:
        phase = "checkpoint"
    elif d.accepted_plan_id:
        phase = "day"
    else:
        phase = "intake"

    evening_ids = list(d.selected.get(f"daily@{scope}", ()))
    bank = versioned.bank()
    return TodayView(
        workday=workday,
        now=now,
        condition=d.condition,
        phase=phase,
        llm_configured=llm_configured,
        explain_back=eb,
        morning_answers={q: a for q in ("morning.change.v1",) if (a := _answer(d, q, scope))},
        windows=[w.model_dump() for w in d.windows],
        submissions=len(d.submissions),
        transcripts=[TranscriptView(submission_id=sid, text=text) for sid, text in d.transcripts],
        grouping_reviewed=d.grouping_reviewed,
        needs_review=d.needs_review and not d.grouping_reviewed,
        review_note=d.review_note,
        basic=d.basic,
        planned=bool(d.planned),
        plan_note=d.plan_note,
        intentions=intentions,
        contexts=[ContextView(name=name, ids=list(ids)) for name, ids in contexts(d)],
        relations=[
            RelationView(
                kind=r.kind,
                source_id=r.source_id,
                target_id=r.target_id,
                source_title=title(r.source_id),
                target_title=title(r.target_id),
                why=r.why,
                evidence=r.evidence,
                basis=r.basis,
                origin=r.origin,
            )
            for r in effective_relations(d)
        ],
        suggestions=[
            SuggestionView(
                id=g.suggestion_id,
                kind=g.kind,
                candidate_id=g.candidate_id,
                text=g.text,
                why=g.why,
                minutes=g.minutes,
                status=g.status,
            )
            for g in d.suggestions.values()
        ],
        unfinished=unfinished,
        protection=d.protection,
        analysis=analysis,
        forecast=ForecastView(
            available_min=f.available_min,
            usable_min=f.usable_min,
            need_min=f.need_min,
            over_min=f.over_min,
            needs_choice=f.needs_choice,
            concessions=[ConcessionView(rung=c.rung, text=c.text) for c in f.concessions],
            confidence=f.confidence,
            reasons=list(f.reasons),
            default_estimates=len(f.default_estimates),
        )
        if f
        else None,
        plan_id=d.plan_id,
        accepted=bool(d.accepted_plan_id),
        blocks=blocks,
        active=active,
        checkpoint=checkpoint,
        evening_question_ids=evening_ids,
        evening_answers={q: a for q in evening_ids if (a := _answer(d, q, scope))},
        captures=list(d.captures),
        growth_threads=[thread_label(state, t) for t in sorted(state.growth_threads)],
        questions={
            q.id: QuestionView(id=q.id, text=q.text, scale=list(q.scale), kind=q.kind, only_if=q.only_if)
            for q in bank.values()
        },
        status_line=status_line,
    )


def _model(state: State, request_id: str) -> str | None:
    # The model that answered is in the interpretation's provenance; the view
    # only needs to know whether it was the rule-based fallback.
    return state.evidence.models.get(request_id)
