"""The four slice 1 analyzers: intent parser, plan proposer, block exercise,
explain-back grader."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest, excerpts, redact
from threadline.contracts.interpretations import (
    CandidateOp,
    ExerciseGenerated,
    ExerciseOutput,
    ExplainBackGraded,
    GradeOutput,
    IntentOutput,
    IntentParsed,
    LinkOut,
    PlanDrafted,
    PlanOutput,
    SuggestionOut,
)

_WORD = re.compile(r"[a-z]{4,}")
_STOP = {
    "that",
    "this",
    "with",
    "from",
    "have",
    "want",
    "really",
    "today",
    "there",
    "time",
    "then",
    "also",
    "need",
    "should",
    "would",
    "could",
    "into",
    "about",
    "work",
    "finish",
    "start",
}


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


class IntentParser:
    name = "intent_parser"
    prompt = "v1"
    output = IntentOutput
    needs_llm = False

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        body = {
            "transcript": redact(data["transcript"]),
            "candidates": data.get("candidates", []),
            "unfinished": data.get("unfinished", []),
        }
        return LLMRequest(
            role="analyzer",
            effort="low",
            max_tokens=4000,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
        )

    def fallback(self, data: dict[str, Any]) -> IntentOutput:
        """Without Claude: one intention per sentence, keyword kinds, word-overlap links."""
        parts = [s.strip(" ,;-") for s in re.split(r"\n+|(?<=[.!?])\s+", data["transcript"]) if s.strip(" ,;-")]
        ops = []
        for i, s in enumerate(parts, 1):
            low = s.lower()
            kind = (
                "development"
                if re.search(r"\b(understand|learn|study|figure out how|get better at)\b", low)
                else "optional"
                if re.search(r"\b(if there'?s time|maybe|ideally|if i can)\b", low)
                else "commitment"
                if re.search(r"\b(needs?|promised|by \d|due)\b", low) and re.search(r"\b[A-Z][a-z]+\b", s[1:])
                else "intention"
            )
            title = re.sub(r"^(and|also|oh|ok|so|then)[, ]+", "", s, flags=re.I)
            title = re.sub(r"^(i want to|i'd like to|i need to|i should|i'll|really)\s+", "", title, flags=re.I).rstrip(
                ".!"
            )
            links = []
            for o in data.get("unfinished", []):
                shared = _words(s) & _words(o["title"] + " " + (o.get("resume_note") or ""))
                if len(shared) >= 2 or (len(shared) == 1 and len(_words(o["title"])) == 1):
                    links.append(LinkOut(target_id=o["id"], why=f'shares "{sorted(shared)[0]}" (matched by keyword)'))
            ops.append(
                CandidateOp(
                    op="add", ref=f"n{i}", title=title[:1].upper() + title[1:], kind=kind, links=tuple(links[:1])
                )
            )
        return IntentOutput(ops=tuple(ops))

    def to_payload(self, request_id: str, subject: str, output: IntentOutput) -> IntentParsed:
        return IntentParsed(request_id=request_id, ops=output.ops)


class PlanProposer:
    name = "plan_proposer"
    prompt = "v1"
    output = PlanOutput
    needs_llm = False

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        return LLMRequest(
            role="analyzer",
            effort="low",
            max_tokens=3000,
            system=template,
            user=json.dumps(data, indent=1, ensure_ascii=False),
        )

    def fallback(self, data: dict[str, Any]) -> PlanOutput:
        """Without Claude: only remind about unfinished work you didn't mention."""
        out = [
            SuggestionOut(
                kind="carryover",
                target_id=o["id"],
                text=f"Also continue: {o['title']}",
                why=o.get("resume_note") or "unfinished from an earlier day",
            )
            for o in data.get("unmentioned_unfinished", [])[:3]
        ]
        return PlanOutput(suggestions=tuple(out))

    def to_payload(self, request_id: str, subject: str, output: PlanOutput) -> PlanDrafted:
        return PlanDrafted(request_id=request_id, suggestions=output.suggestions)


_GENERIC = (
    "Why did you choose this approach over the alternative?",
    "What assumptions does the decision you just made depend on?",
    "Which trade-off in this block did you identify yourself, before the agent did?",
    "What question should you ask the agent next, and why?",
    "What broader principle can you extract from the problem you just worked on?",
)


class BlockExercise:
    name = "block_exercise"
    prompt = "v1"
    output = ExerciseOutput
    needs_llm = False

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        asked = excerpts(data.get("prompt_hashes", []), content)
        user = f"Block: {data['block']} ({data['kind']})\n\nWhat the person asked during the block:\n\n" + (
            "\n\n---\n\n".join(asked) or "(no prompts recorded)"
        )
        return LLMRequest(role="analyzer", effort="low", max_tokens=1500, system=template, user=user)

    def fallback(self, data: dict[str, Any]) -> ExerciseOutput:
        i = int(hashlib.sha256(data["block"].encode()).hexdigest()[:4], 16) % len(_GENERIC)
        return ExerciseOutput(question=_GENERIC[i])

    def to_payload(self, request_id: str, subject: str, output: ExerciseOutput) -> ExerciseGenerated:
        return ExerciseGenerated(request_id=request_id, block_id=subject, question=output.question)


class ExplainBackGrader:
    name = "explain_back_grader"
    prompt = "v1"
    output = GradeOutput
    needs_llm = True  # no fallback: blind grading waits until credentials exist

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        prompts = [h for kind, h in data.get("record", []) if kind == "prompt"]
        replies = [h for kind, h in data.get("record", []) if kind == "reply"]
        user = (
            f"Asked to explain: {redact(data['asked'] or '')}\n\nTheir answer next morning:\n{redact(data['answer'])}\n\n"
            "Record of that day. What they asked:\n\n"
            + "\n---\n".join(excerpts(prompts, content, total=6000))
            + "\n\nWhat the agents concluded:\n\n"
            + "\n---\n".join(excerpts(replies, content, total=8000))
        )
        return LLMRequest(role="grader", effort="medium", max_tokens=3000, system=template, user=user)

    def fallback(self, data: dict[str, Any]) -> None:
        return None

    def to_payload(self, request_id: str, subject: str, output: GradeOutput) -> ExplainBackGraded:
        return ExplainBackGraded(
            request_id=request_id,
            answer_id=subject,
            reference=output.reference,
            missing=output.missing,
            score=output.score,
        )


ANALYZERS = {a.name: a for a in (IntentParser(), PlanProposer(), BlockExercise(), ExplainBackGrader())}
