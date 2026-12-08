"""Slice 5: personalization.

``QuestionRequests`` asks the question judge to grade the day's questions
when the evening starts, comparison days included: question quality is an
outcome, and comparison days are its baseline.

``ProfileProposer`` looks back two weeks when a day closes and raises at most
two things as questions: a faculty your work keeps asking of you, which you
could make a growth area; and a point your explain-backs keep leaving out.
Nothing joins your profile unless you accept it, and nothing you dismissed
is raised again.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from datetime import timedelta

from pydantic import BaseModel

from threadline.contracts.decisions import AnalysisRequested, ProfileProposed
from threadline.contracts.envelope import Arrival, Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.contracts.interpretations import ExplainBackGraded, QuestionsJudged
from threadline.projections.state import State


class Settings(BaseModel):
    min_prompts: int = 3
    lookback_days: int = 14
    faculty_times: int = 4
    missing_times: int = 2
    low_question_score: float = 2.0
    per_close: int = 2


class QuestionRequests:
    name = "question_requests"
    version = "1"
    triggers = frozenset({"evening.started"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        if trigger.arrival is Arrival.HISTORICAL:
            return ()
        workday = getattr(trigger.payload, "workday", None) or trigger.event.day
        d = state.days.get(workday)
        if d is None:
            return ()
        prompts = [h for kind, h in d.record if kind == "prompt"]
        if len(prompts) < settings.min_prompts:
            return ()
        subject = workday.isoformat()
        if any(r.analyzer == "question_judge" and r.subject == subject for r in state.evidence.requests.values()):
            return ()
        return (
            AnalysisRequested(
                analyzer="question_judge",
                subject=subject,
                workday=workday,
                input_json=json.dumps({"workday": subject, "prompts": prompts[-40:]}),
            ),
        )


def _key(text: str) -> str:
    return " ".join(text.lower().split())


class ProfileProposer:
    name = "profile_proposer"
    version = "1"
    triggers = frozenset({"day.closed"})
    reacts_to_late = True

    def settings(self) -> Settings:
        return Settings()

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        workday = getattr(trigger.payload, "workday", None) or trigger.event.day
        since = workday - timedelta(days=settings.lookback_days)
        known = {(p.kind, _key(p.area)) for p, _ in state.labels.profile.values()}
        out: list[Payload] = []

        # A faculty the work keeps asking of you.
        faculties = Counter(f for day, f in state.labels.exercised if since < day <= workday)
        for faculty, n in faculties.most_common(3):
            if n < settings.faculty_times or ("growth_area", _key(faculty)) in known:
                continue
            out.append(
                ProfileProposed(
                    proposal_id=str(derived_id("profile", "growth_area", _key(faculty))),
                    kind="growth_area",
                    area=faculty,
                    text=f"Your agents' work asked for {faculty} {n} times in the last two weeks. "
                    "Make it a growth area, so Threadline looks for chances to practise it?",
                    evidence=(f"{n} readings worth reasoning through named it",),
                )
            )
            break

        # A point your explain-backs keep leaving out.
        missing: Counter[str] = Counter()
        shown: dict[str, str] = {}
        examples: dict[str, list[str]] = {}
        for rid, result in state.evidence.results.items():
            req = state.evidence.requests.get(rid)
            if not isinstance(result, ExplainBackGraded) or req is None or not (since < req.workday <= workday):
                continue
            # Graded with a faculty: the pattern is in the faculty, since the same
            # gap is rarely worded the same way twice. Older grades: by wording.
            if result.missing_faculty:
                missing[_key(result.missing_faculty)] += 1
                shown.setdefault(_key(result.missing_faculty), result.missing_faculty)
                examples.setdefault(_key(result.missing_faculty), []).extend(result.missing[:1])
            else:
                for m in result.missing:
                    missing[_key(m)] += 1
                    shown.setdefault(_key(m), m)
        for point, n in missing.most_common(3):
            if n < settings.missing_times or ("question", point) in known:
                continue
            ex = examples.get(point, [])
            text = (
                f"Your explain-backs keep falling short on {shown[point]} ({n} times; for example, “{ex[0]}”). "
                "Make it a growth area?"
                if ex
                else f"Your explain-backs left out “{shown[point]}” {n} times. Is that worth a closer look?"
            )
            out.append(
                ProfileProposed(
                    proposal_id=str(derived_id("profile", "question", point)),
                    kind="growth_area" if ex else "question",
                    area=shown[point],
                    text=text,
                    evidence=(f"missing from {n} graded explain-backs", *ex[:2]),
                )
            )
            break

        # Questions that mostly hand the problem over.
        scores = [
            g.score
            for rid, result in state.evidence.results.items()
            if isinstance(result, QuestionsJudged) and since < result.workday <= workday
            for g in result.grades
        ]
        if len(scores) >= 8 and sum(scores) / len(scores) <= settings.low_question_score:
            area = "asking with your own view first"
            if ("question", _key(area)) not in known:
                out.append(
                    ProfileProposed(
                        proposal_id=str(derived_id("profile", "question", _key(area))),
                        kind="question",
                        area=area,
                        text="Most of your questions to agents asked for an answer without saying what you "
                        "thought first. Want to try leading with your guess for a week?",
                        evidence=(f"{len(scores)} graded questions, mean {sum(scores) / len(scores):.1f} of 4",),
                    )
                )
        return out[: settings.per_close]
