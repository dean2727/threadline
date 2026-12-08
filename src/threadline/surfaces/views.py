"""Builds read models from state. Renders only: every verdict shown here (the
forecast, the plan, its concessions) was decided and logged by a decider."""

from __future__ import annotations

from datetime import date, datetime

from threadline import versioned
from threadline.contracts.views import (
    AgentView,
    AnalysisView,
    AnswerView,
    BlockView,
    ChangeView,
    CheckpointItem,
    CheckpointView,
    CommitmentView,
    ConcessionView,
    ContextView,
    DayForecastView,
    DemandView,
    EvalView,
    ExplainBackView,
    ForecastView,
    FoundView,
    GateView,
    IntentionView,
    LinkView,
    MomentView,
    PlacementView,
    PredictionView,
    ProfileView,
    QuestionExampleView,
    QuestionView,
    QueueItemView,
    RelationView,
    ReplanBlockView,
    ReplanView,
    ResearchView,
    ReviewDayView,
    ReviewView,
    RevisionView,
    RiskView,
    SuggestionView,
    TodayView,
    TranscriptView,
    UnfinishedView,
)
from threadline.projections.day import Day
from threadline.projections.selectors import (
    agent_windows,
    contexts,
    demands,
    effective_links,
    effective_relations,
    growth_minutes,
    live_candidates,
    queue,
    thread_label,
    unfinished_before,
    while_agent,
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
    found_items = [i for i in state.work.items.values() if i.workday == workday and i.status != "not_real"]

    def found_view(i) -> FoundView:
        return FoundView(
            id=i.item_id,
            title=i.title,
            kind=i.kind,
            minutes=i.minutes,
            why=i.why,
            under=i.under,
            thread=thread_label(state, i.thread_id),
            status=i.status,
        )

    live_ids = {c.candidate_id for c in live_candidates(d)}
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
                found=[found_view(i) for i in found_items if i.under == c.candidate_id],
                deadline=c.deadline,
                owed_to=c.owed_to,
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

    # The planning pipeline's analyses. Turn readings run all day and show in the queue instead.
    reqs = [r for r in state.evidence.requests.values() if r.workday == workday and r.analyzer != "turn_reader"]
    fallback = sorted({r.analyzer for r in reqs if r.result_id and _model(state, r.request_id) == FALLBACK})
    analysis = AnalysisView(
        pending=sorted({r.analyzer for r in reqs if r.status == "pending"}),
        fallback=fallback,
        set_aside=sum(1 for r in reqs if r.status == "set_aside"),
        failed=sorted(a for a, r in {r.analyzer: r for r in reqs}.items() if r.status == "failed"),
    )

    pending = {dm.id: dm for dm in demands(state, d, now)}
    # The batch is a view of the queue: routine demands not placed in any other
    # block wait there, without a revision for each.
    placed = {x for b in (d.plan.blocks if d.plan else ()) if b.kind != "batch" for x in b.demands}
    loose = tuple(x for x, dm in pending.items() if x not in placed and not dm.deep)
    batch_id = next(
        (
            b.block_id
            for b in (d.plan.blocks if d.plan else ())
            if b.kind == "batch" and not ((r := d.runs.get(b.block_id)) and r.outcome)
        ),
        None,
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
                lines=_batch_lines(state, b, pending, loose) if b.block_id == batch_id else list(b.lines),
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
                engagement=b.engagement,
                demands=[
                    _demand_view(state, pending[x], b)
                    for x in dict.fromkeys((*b.demands, *(loose if b.block_id == batch_id else ())))
                    if x in pending
                ]
                if st != "done"
                else [],
                windows=list(b.windows),
                growth=[
                    pending[x].title if x in pending else title(x)
                    for x in (*b.growth_items, *b.growth)
                    if x in pending or x in d.candidates
                ],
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
        queue=[_queue_item(state, d, s, a) for s, a in queue(state, now)],
        revisions=_revisions(state, d, title),
        agents=[
            AgentView(
                thread=thread_label(state, w.thread_id),
                minutes_left=w.left_min,
                expected_min=w.expected_min,
                serves=title(w.serves) if w.serves else None,
                context=w.context,
                while_you_wait=while_agent(state, d, w, now),
            )
            for w in agent_windows(state, now)
        ],
        moment=_moment(state, d, now),
        weekly_due=_due(state, workday, "weekly", 6, lambda wd: wd.weekday() >= 4),
        monthly_due=_due(state, workday, "monthly", 27, lambda wd: wd.day >= 25),
        found=[found_view(i) for i in found_items if i.under not in live_ids],
        changes=[
            ChangeView(
                id=x.proposal_id,
                candidate_id=x.candidate_id,
                candidate_title=title(x.candidate_id),
                field=x.field,
                proposed=x.proposed,
                minutes=x.minutes,
                why=x.why,
                thread=thread_label(state, x.thread_id) if x.thread_id else None,
            )
            for x in state.work.proposals.values()
            if x.workday == workday and x.status == "proposed" and x.candidate_id in live_ids
        ],
        day_forecast=_day_forecast(d),
        replan=_replan(d, title),
        commitments=[
            CommitmentView(
                id=prop.proposal_id,
                capture=prop.capture,
                title=prop.title,
                owed_to=prop.owed_to,
                deadline=prop.deadline,
                minutes=prop.minutes,
            )
            for prop, status in d.commitments.values()
            if status == "proposed"
        ],
        later=[title(x) for x in d.later],
        gates=[
            GateView(id=g.gate_id, step=g.step, title=g.title, reason=g.reason, start_by=g.start_by)
            for g, seen in d.gates.values()
            if not seen and g.block_id == d.active_block
        ],
    )


def _day_forecast(d: Day) -> DayForecastView | None:
    fc = d.day_forecast
    if fc is None or not d.accepted_plan_id:
        return None
    return DayForecastView(
        left_min=fc.left_min,
        need_low=fc.need_low,
        need_high=fc.need_high,
        status=fc.status,
        bottleneck=fc.bottleneck,
        risks=[
            RiskView(
                id=r.candidate_id,
                title=r.title,
                owed_to=r.owed_to,
                deadline=r.deadline,
                finish_low=r.finish_low,
                finish_high=r.finish_high,
                heads_up=r.heads_up,
                chain_bound=bool(r.chain_min) and r.finish_low > r.deadline,
            )
            for r in fc.risks
        ],
        calibration=fc.calibration,
        switch_min=fc.switch_min,
    )


def _replan(d: Day, title) -> ReplanView | None:
    r = d.replan
    if r is None or r.based_on != d.accepted_plan_id:
        return None
    return ReplanView(
        id=r.replan_id,
        reason=r.reason,
        changes=list(r.changes),
        # Deferrals already read as "To tomorrow" in the changes.
        concessions=[ConcessionView(rung=c.rung, text=c.text) for c in r.concessions if c.item not in r.deferred],
        blocks=[
            ReplanBlockView(kind=b.kind, title=b.title, minutes=b.minutes, items=[title(x) for x in b.objective_ids])
            for b in r.blocks
        ],
    )


def _queue_item(state: State, d: Day, s, a) -> QueueItemView:
    root = state.threads[s.thread_id].root if s.thread_id in state.threads else ""
    if a is None:
        return QueueItemView(
            session_id=s.session_id,
            thread=thread_label(state, s.thread_id),
            root=root,
            needs="unassessed",
            ask="Reading what the agent said…",
            minutes=0,
            effort="low",
            urgency="normal",
            agent_waiting=False,
            summary="",
            serves=None,
            serves_title=None,
            value="none",
            question=None,
            knowledge=None,
            mode="efficient",
            faculties=[],
            since=s.last_turn_at,
        )
    p = a.p
    c = d.candidates.get(p.serves) if p.serves else None
    o = state.work.opportunities.get(s.session_id)
    if o is not None and o.turn_at != a.turn_at:
        o = None
    placed = next(
        (
            b.title
            for b in (d.plan.blocks if d.plan else ())
            if f"d:{s.session_id}" in b.demands and not ((run := d.runs.get(b.block_id)) and run.outcome)
        ),
        None,
    )
    return QueueItemView(
        request_id=p.request_id,
        session_id=s.session_id,
        thread=thread_label(state, s.thread_id),
        root=root,
        needs=p.needs,
        ask=p.ask,
        minutes=p.minutes,
        effort=p.effort,
        urgency=p.urgency,
        agent_waiting=p.agent_waiting,
        summary=p.summary,
        serves=p.serves,
        serves_title=c.eff_label if c else None,
        value=o.value if o else p.value,
        question=(o.position_question if o else None) or p.question,
        knowledge=(o.primer if o else None) or p.knowledge,
        mode=o.mode if o else p.mode,
        faculties=list(p.faculties),
        since=a.turn_at,
        demand=p.demand,
        consequential=p.consequential,
        context=p.context,
        artifacts=list(p.artifacts),
        concept=o.concept if o else None,
        primer=o.primer if o else None,
        gap_question=o.gap_question if o else None,
        better_question=o.better_question if o else None,
        faculty=o.faculty if o else None,
        placed_in=placed,
    )


def _batch_lines(state: State, b, pending, loose) -> list[str]:
    ids = [x for x in dict.fromkeys((*b.demands, *loose)) if x in pending]
    if not ids:
        return list(b.lines)
    return [f"{pending[x].context or thread_label(state, pending[x].thread_id)}: {pending[x].title}" for x in ids[:4]]


def _demand_view(state: State, dm, b) -> DemandView:
    return DemandView(
        id=dm.id,
        thread=thread_label(state, dm.thread_id),
        title=dm.title,
        demand=dm.kind,
        minutes=dm.minutes,
        consequential=dm.consequential,
        agent_waiting=dm.agent_waiting,
        mode="growth" if dm.id in b.growth_items else "efficient",
        context=dm.context,
        concept=dm.concept,
        value=dm.value,
    )


def _revisions(state: State, d: Day, title) -> list[RevisionView]:
    live = [r for r in d.revisions if not r.reverted]
    last = live[-1].replan_id if live else None
    out = []
    for r in d.revisions:
        out.append(
            RevisionView(
                id=r.replan_id,
                at=r.at,
                reason=r.reason,
                source=r.source,
                changes=list(r.changes),
                note=r.note,
                placements=[
                    PlacementView(
                        title=x.title,
                        engagement=x.engagement,
                        minutes=x.minutes,
                        joins=x.joins,
                        overlaps_agent=x.overlaps_agent,
                        changes_feasibility=x.changes_feasibility,
                        shorten_current=x.shorten_current,
                        why=x.why,
                    )
                    for x in r.placements
                ],
                concessions=[ConcessionView(rung=c.rung, text=c.text) for c in r.concessions],
                reverted=r.reverted,
                latest=r.replan_id == last,
            )
        )
    return out


MOMENT_QUESTION = {"switch": "moment.switch.v1", "reveal": "moment.reveal.v1", "revert": "moment.revert.v1"}


def _moment(state: State, d: Day, now: datetime | None) -> MomentView | None:
    """One sampled one-tap question: every revert, every other switch or early reveal."""
    if now is None:
        return None
    seen: dict[str, int] = {}
    latest: MomentView | None = None
    for m in d.moments:
        n = seen.get(m.kind, 0)
        seen[m.kind] = n + 1
        if m.kind != "revert" and n % 2:
            continue
        qid = MOMENT_QUESTION[m.kind]
        if d.answer(qid, m.moment_id) is not None or (now - m.at).total_seconds() > 4 * 3600:
            continue
        latest = MomentView(
            id=m.moment_id,
            question_id=qid,
            kind=m.kind,
            thread=thread_label(state, m.thread_id) if m.thread_id else None,
            at=m.at,
        )
    return latest


def _due(state: State, workday: date, cadence: str, within: int, when) -> bool:
    from datetime import timedelta

    if not when(workday):
        return False
    for d in state.days.values():
        if workday - timedelta(days=within) <= d.workday <= workday and any(
            a.question_id.startswith(f"{cadence}.") for a in d.answers.values()
        ):
            return False
    return True


def _model(state: State, request_id: str) -> str | None:
    # The model that answered is in the interpretation's provenance; the view
    # only needs to know whether it was the rule-based fallback.
    return state.evidence.models.get(request_id)


def review(state: State, end: date, days: int) -> ReviewView:
    """The last ``days`` workdays up to ``end``: how they went, the questions
    you asked, what Threadline proposes about you, and how its judges score
    against your labels."""
    from datetime import timedelta

    from threadline.contracts.interpretations import ExplainBackGraded, QuestionsJudged
    from threadline.domain.measures import calibration, estimate_ratio, switch_minutes
    from threadline.evals import report
    from threadline.projections.labels import growth_areas
    from threadline.projections.selectors import (
        continuity,
        estimate_pairs,
        prediction_bias,
        prediction_pairs,
        switch_reasons,
    )

    start = end - timedelta(days=days - 1)
    explain: dict[date, list[int]] = {}
    judged: list[QuestionsJudged] = []
    for rid, r in state.evidence.results.items():
        req = state.evidence.requests.get(rid)
        if isinstance(r, ExplainBackGraded) and req is not None:
            explain.setdefault(req.workday, []).append(r.score)
        elif isinstance(r, QuestionsJudged) and start <= r.workday <= end:
            judged.append(r)
    asked = {r.workday: [g.score for g in r.grades] for r in judged}

    rows = []
    for wd in sorted(state.days):
        if not (start <= wd <= end):
            continue
        d = state.days[wd]
        cands = live_candidates(d)
        runs = [r for r in d.runs.values() if r.outcome]
        h, sw, g = state.labels.holds.get(wd, (0, 0, 0))
        rows.append(
            ReviewDayView(
                workday=wd,
                condition=d.condition,
                intentions=len(cands),
                completed=sum(
                    1 for c in cands if (o := state.objectives.get(c.candidate_id)) and o.status == "completed"
                ),
                blocks_run=len(runs),
                blocks_finished=sum(1 for r in runs if r.outcome == "finished"),
                explain_back=round(sum(explain[wd]) / len(explain[wd]), 1) if explain.get(wd) else None,
                questions=round(sum(asked[wd]) / len(asked[wd]), 1) if asked.get(wd) else None,
                holds=h,
                switches=sw,
                growth_prompts=g,
                gates=len(d.gates),
            )
        )
    examples = sorted(
        (
            QuestionExampleView(
                request_id=r.request_id,
                n=gr.n,
                workday=r.workday,
                quote=gr.quote,
                score=gr.score,
                strength=gr.strength,
                sharper=gr.sharper,
                fair=state.labels.judgments.get(f"{r.request_id}#{gr.n}"),
            )
            for r in judged
            for gr in r.grades
        ),
        key=lambda q: (q.fair is not None, q.score, q.workday),
    )[:8]
    hist = []
    for d in state.days.values():
        for b in d.plan.blocks if d.plan else ():
            run = d.runs.get(b.block_id)
            if run and run.outcome == "finished" and run.ended_at and b.kind in ("deep", "development"):
                hist.append((b.minutes, int((run.ended_at - run.started_at).total_seconds() // 60)))
    return ReviewView(
        start=start,
        end=end,
        days=rows,
        questions=examples,
        patterns=[r.pattern for r in sorted(judged, key=lambda r: r.workday, reverse=True) if r.pattern][:5],
        profile=[
            ProfileView(id=p.proposal_id, kind=p.kind, area=p.area, text=p.text, evidence=list(p.evidence), status=st)
            for p, st in state.labels.profile.values()
            if st != "dismissed"
        ],
        growth_areas=growth_areas(state),
        block_calibration=calibration(hist),
        estimate_ratio=estimate_ratio(estimate_pairs(state)),
        switch_min=switch_minutes(state.prompt_trail),
        evals=[EvalView(name=e.name, n=e.n, value=e.value, detail=e.detail) for e in report(state)],
        predictions=[
            PredictionView(workday=wd, predicted=round(pr, 1), graded=g)
            for wd, pr, g in prediction_pairs(state)
            if start <= wd <= end
        ],
        prediction_bias=prediction_bias(state),
        continuity=continuity(state, end, days),
        switch_reasons=switch_reasons(state, end, days),
        weekly={
            a.question_id: AnswerView(choice=a.choice, text=a.text, skipped=a.skipped)
            for d in state.days.values()
            if end - timedelta(days=6) <= d.workday <= end
            for a in d.answers.values()
            if a.question_id.startswith(("weekly.", "monthly."))
        },
        reflection=[
            QuestionView(id=q.id, text=q.text, scale=list(q.scale), kind=q.kind, only_if=q.only_if)
            for q in versioned.bank().values()
            if q.cadence in ("weekly", "monthly")
        ],
        week="{}-W{:02d}".format(*end.isocalendar()[:2]),
    )
