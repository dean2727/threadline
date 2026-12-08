"""Slice 5: Threadline's rankings and judges, scored against your labels.

Each eval says how many labels it rests on. With too few it reports nothing
rather than a number that means nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean, median

from threadline.contracts.interpretations import ExplainBackGraded, QuestionsJudged
from threadline.domain.measures import estimate_ratio, opportunity_bar
from threadline.projections.selectors import estimate_pairs
from threadline.projections.state import State

MIN_LABELS = 5


@dataclass(frozen=True)
class Eval:
    name: str
    n: int
    value: float | None  # None: not enough labels yet
    detail: str


def opportunity(state: State) -> list[Eval]:
    """The turn reader's ranking of what's worth reasoning through, against your yes/no."""
    labels = list(state.labels.opportunity.values())
    out = []
    flagged = [worth for value, worth in labels if value in ("medium", "high")]
    out.append(
        Eval(
            "opportunity precision",
            len(flagged),
            round(sum(flagged) / len(flagged), 2) if len(flagged) >= MIN_LABELS else None,
            "of readings ranked medium or high, the share you said were worth it",
        )
    )
    by = {v: [w for value, w in labels if value == v] for v in ("low", "medium", "high")}
    detail = ", ".join(f"{v}: {sum(ws)}/{len(ws)}" for v, ws in by.items() if ws) or "no labels yet"
    high, med = by["high"], by["medium"]
    ordered = None
    if len(high) >= 3 and len(med) >= 3:
        ordered = 1.0 if sum(high) / len(high) >= sum(med) / len(med) else 0.0
    out.append(Eval("opportunity ordering", len(labels), ordered, f"worth it by rank: {detail}"))
    out.append(
        Eval(
            "opportunity bar",
            len(med),
            None,
            f"growth mode is offered from '{opportunity_bar(labels)}' up",
        )
    )
    return out


def question_judge(state: State) -> list[Eval]:
    agree = list(state.labels.judgments.values())
    scores = [g.score for r in state.evidence.results.values() if isinstance(r, QuestionsJudged) for g in r.grades]
    return [
        Eval(
            "question judge agreement",
            len(agree),
            round(sum(agree) / len(agree), 2) if len(agree) >= MIN_LABELS else None,
            "share of its grades you called fair",
        ),
        Eval(
            "question quality",
            len(scores),
            round(mean(scores), 2) if scores else None,
            "mean grade of your questions to agents, 1 to 4",
        ),
    ]


def explain_back(state: State) -> list[Eval]:
    scores = [r.score for r in state.evidence.results.values() if isinstance(r, ExplainBackGraded)]
    return [
        Eval(
            "explain-back",
            len(scores),
            round(mean(scores), 2) if scores else None,
            "mean grade of next-morning explanations, 0 to 4",
        )
    ]


def estimates(state: State) -> list[Eval]:
    pairs = estimate_pairs(state)
    blocks = []
    for d in state.days.values():
        for b in d.plan.blocks if d.plan else ():
            run = d.runs.get(b.block_id)
            if run and run.outcome and run.ended_at and b.kind in ("deep", "development"):
                blocks.append(abs((run.ended_at - run.started_at).total_seconds() / 60 - b.minutes))
    return [
        Eval(
            "estimate corrections",
            len(pairs),
            estimate_ratio(pairs) if len(pairs) >= 3 else None,
            "your estimate over the one sized from the code (median)",
        ),
        Eval(
            "block overrun",
            len(blocks),
            round(median(blocks), 1) if blocks else None,
            "median minutes a focus block ran over or under its plan",
        ),
    ]


def report(state: State) -> list[Eval]:
    return [*opportunity(state), *question_judge(state), *explain_back(state), *estimates(state)]
