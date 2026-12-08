"""The analyzers: intent parser, day planner, plan proposer, block exercise,
explain-back grader."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest, excerpts, redact
from threadline.contracts.interpretations import (
    DayPlanned,
    ExerciseGenerated,
    ExerciseOutput,
    ExplainBackGraded,
    GradeOutput,
    IntentionOut,
    IntentOutput,
    IntentParsed,
    LinkOut,
    PlanDrafted,
    PlannerOutput,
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


# --- basic mode: grouping by rules -------------------------------------------------
# Dictation often has no punctuation, so sentences alone don't separate
# intentions. These spoken cues usually start a new intention or a check.
_NEW_INTENTION = (
    r"besides that|apart from that|other than that|on top of that|after that|and then|and also|also|plus|"
    r"another thing|and finally|finally|and perhaps|perhaps|and maybe|maybe|"
    r"i want to|i'd like to|i would like to|i need to|i have to|i should|i'm going to|i plan to|i hope to|"
    r"i also want to|i'd also like to|today i want to|today i'd like to"
)
_CHECK = r"and make sure|make sure|and check that|check that|and verify|verify that|and confirm|confirm that|and ensure|ensure that|so that"
_CUES = re.compile(rf"\b(?:{_CHECK}|{_NEW_INTENTION})\b", re.I)
_CHECK_START = re.compile(rf"^(?:{_CHECK})\b", re.I)
_LEAD = re.compile(
    rf"^(?:(?:{_NEW_INTENTION}|first thing|first off|first|to start|to begin|right|today|and|so|then|oh|ok|okay)\b[\s,]*)+",
    re.I,
)
_HEDGE = re.compile(r"\b(perhaps|maybe|if there'?s time|if i get to it|ideally|might)\b|(?<!\bsee )\bif i can\b", re.I)
_DEVELOP = re.compile(r"\b(understand|learn|study|figure out how|get better at)\b", re.I)
_DEADLINE = re.compile(
    r"\b(by|before|due)\s+(\d|noon|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|eod|end of)", re.I
)
_DEPENDS = re.compile(r"\b([A-Z][a-z]+)\s+(needs?|is waiting|asked|expects)\b|\bpromised\b|\bfor ([A-Z][a-z]+)\b")
_DAYS = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Today", "Tomorrow"}
TITLE_WORDS = 14


def _fragments(transcript: str) -> tuple[list[str], bool]:
    """Split into clauses. Returns them and whether any split relied on spoken
    cues rather than punctuation (a guess the person should review)."""
    out, guessed = [], False
    for sentence in re.split(r"\n+|(?<=[.!?;])\s+", transcript.strip()):
        sentence = sentence.strip(" ,;-")
        if not sentence:
            continue
        cuts = [m.start() for m in _CUES.finditer(sentence) if m.start() > 0]
        pieces, last = [], 0
        for c in cuts:
            pieces.append(sentence[last:c])
            last = c
        pieces.append(sentence[last:])
        merged: list[str] = []
        carry = ""
        for piece in pieces:
            text = carry + piece
            if not _LEAD.sub("", text).strip(" ,"):
                carry = text  # only cue words or filler ("first thing"): join with what follows
                continue
            carry = ""
            merged.append(text.strip(" ,;-"))
        if carry and merged:
            merged[-1] += " " + carry.strip()
        guessed = guessed or len(merged) > 1
        out.extend(merged)
    return out, guessed


_TRAIL = re.compile(r"(?:[\s,]+(?:then|and|so|also|plus|but|or))+$", re.I)


def _clean(fragment: str) -> str:
    text = _TRAIL.sub("", _LEAD.sub("", fragment).strip(" ,.;-")).strip(" ,.;-")
    return text[:1].upper() + text[1:]


def _title(text: str) -> str:
    words = text.split()
    return text if len(words) <= TITLE_WORDS else " ".join(words[:TITLE_WORDS]) + "…"


def _commitment(fragment: str) -> bool:
    """Someone else depends on it by a deadline. A day alone ("for Monday") isn't a person."""
    if not _DEADLINE.search(fragment):
        return False
    return any(
        name and name not in _DAYS for m in _DEPENDS.finditer(fragment) for name in (m.group(1) or m.group(3) or "x",)
    )


# Long words that say nothing about the subject, so sharing one isn't overlap.
_GENERIC_LONG = {
    "understand", "understanding", "investigate", "investigation", "implement", "implementation", "integration",
    "integrate", "development", "developing", "architecture", "intention", "intentions", "something", "everything",
    "different", "important", "available", "documentation", "improvement", "improving", "experiment", "experiments",
    "requirements", "performance", "evaluation", "configuration", "management", "discussion", "presentation",
    "yesterday", "tomorrow", "afternoon", "prepared", "preparing", "following", "including", "probably", "certainly",
    "essentially", "basically", "generally", "currently", "especially", "eventually", "additional", "necessary",
    "potential", "potentially", "continuing", "continue", "accomplish", "completed", "completing", "reviewing",
}  # fmt: skip


def _subject_terms(text: str, projects: list[str]) -> tuple[dict[str, str], set[str]]:
    """Names (capitalised mid-sentence, or a known project) and long distinctive words."""
    known = {p.casefold(): p for p in projects}
    names: dict[str, str] = {}
    for i, raw in enumerate(text.split()):
        word = re.sub(r"[’']s$", "", raw.strip('.,;:!?()"“”…'))
        low = word.casefold()
        if low in known or (i > 0 and len(word) >= 3 and word[:1].isupper() and word not in _DAYS and low not in _STOP):
            names.setdefault(low, word)
    long_words = {w for w in re.findall(r"[a-z]{9,}", text.lower()) if w not in _GENERIC_LONG}
    return names, long_words - set(names)


def _shared_contexts(
    titles: list[str], existing: list[dict[str, Any]], projects: list[str]
) -> tuple[dict[int, str], dict[str, str]]:
    """Basic mode's context guess: intentions share a context only on clear
    overlap, a shared name or a long distinctive word. Returns names for the new
    intentions (by position) and for existing candidates that lack one (by ID)."""
    nodes = [(None, t, None) for t in titles] + [(c["id"], c["title"], c.get("context")) for c in existing]
    terms = [_subject_terms(t, projects) for _, t, _ in nodes]
    parent = list(range(len(nodes)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if i >= len(titles) and j >= len(titles):
                continue  # never regroup earlier intentions among themselves
            if set(terms[i][0]) & set(terms[j][0]) or terms[i][1] & terms[j][1]:
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(nodes)):
        groups.setdefault(find(i), []).append(i)
    new: dict[int, str] = {}
    old: dict[str, str] = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        name = next((nodes[m][2] for m in members if nodes[m][2]), None)
        if name is None:
            counts: dict[str, int] = {}
            for m in members:
                for low in terms[m][0]:
                    counts[low] = counts.get(low, 0) + 1
            shared = [low for low, n in counts.items() if n > 1]
            if shared:
                best = max(shared, key=lambda low: counts[low])
                name = next(terms[m][0][best] for m in members if best in terms[m][0])
            else:
                words = set.intersection(*(terms[m][1] for m in members)) or set().union(
                    *(terms[m][1] for m in members)
                )
                name = sorted(words, key=len, reverse=True)[0].capitalize() if words else None
        if name is None:
            continue
        for m in members:
            if m < len(titles):
                new[m] = name
            elif not nodes[m][2] and (cid := nodes[m][0]):
                old[cid] = name
    return new, old


class IntentParser:
    name = "intent_parser"
    prompt = "v3"
    output = IntentOutput
    needs_llm = False

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        body = {
            "transcript": redact(data["transcript"]),
            "candidates": data.get("candidates", []),
            "unfinished": data.get("unfinished", []),
            "context": data.get("context", {}),
        }
        return LLMRequest(
            role="analyzer",
            effort="medium",
            max_tokens=6000,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
        )

    def fallback(self, data: dict[str, Any]) -> IntentOutput:
        """Without Claude: split at punctuation and spoken cues, keep "make sure…"
        clauses as checks of the intention before them, scope hedges to their
        own clause, and say when the split is a guess."""
        transcript = data["transcript"]
        fragments, guessed = _fragments(transcript)
        intentions: list[dict[str, Any]] = []
        for frag in fragments:
            text = _clean(frag)
            if not text:
                continue
            if _CHECK_START.match(frag.strip()) and intentions:
                intentions[-1]["checks"].append(text)
                intentions[-1]["quote"] += " " + frag
                continue
            hedge = _HEDGE.search(frag)
            kind = (
                "development"
                if _DEVELOP.search(frag)
                else "optional"
                if hedge
                else "commitment"
                if _commitment(frag)
                else "intention"
            )
            title = _HEDGE.sub("", text).strip(" ,") if kind == "optional" else text
            links = []
            for o in data.get("unfinished", []):
                shared = _words(frag) & _words(o["title"] + " " + (o.get("resume_note") or ""))
                if len(shared) >= 2:
                    links.append(
                        LinkOut(target_id=o["id"], why=f"both mention {', '.join(sorted(shared)[:2])}", evidence=frag)
                    )
            intentions.append(
                {
                    "title": _title(title[:1].upper() + title[1:]),
                    "kind": kind,
                    "checks": [],
                    "quote": frag,
                    "hedge": hedge.group(0) if hedge and kind == "optional" else None,
                    "links": links[:1],
                }
            )
        long_single = len(intentions) == 1 and len(transcript.split()) > 25
        unpunctuated = not re.search(r"[.!?;\n]", transcript.strip().rstrip(".!?")) and len(transcript.split()) > 20
        needs_review = guessed or long_single or unpunctuated
        note = None
        if needs_review:
            note = (
                "Dictated without punctuation, so this split is a guess. Check which details belong together."
                if unpunctuated or guessed
                else "This may be more than one intention. Split it if so."
            )
        existing = data.get("candidates", [])
        projects = data.get("context", {}).get("projects", [])
        new_ctx, old_ctx = _shared_contexts([it["title"] for it in intentions], existing, projects)
        out = [
            IntentionOut(
                op="add",
                ref=f"n{i}",
                title=it["title"],
                kind=it["kind"],
                hedge=it["hedge"],
                checks=tuple(it["checks"]),
                quote=it["quote"],
                links=tuple(it["links"]),
                context=new_ctx.get(i - 1),
            )
            for i, it in enumerate(intentions, 1)
        ]
        # An earlier intention that a new one clearly belongs with gets the shared name too.
        out += [IntentionOut(op="update", ref=cid, context=name) for cid, name in old_ctx.items()]
        return IntentOutput(
            intentions=tuple(out),
            needs_review=needs_review,
            review_note=note,
        )

    def to_payload(self, request_id: str, subject: str, output: IntentOutput) -> IntentParsed:
        return IntentParsed(
            request_id=request_id,
            intentions=output.intentions,
            relations=output.relations,
            needs_review=output.needs_review,
            review_note=output.review_note,
        )


class DayPlanner:
    """Reads the code today's intentions are about, then proposes what each
    involves, what done means, the minutes it takes and the day's blocks.

    ``research`` asks the runner to add the folders it may read ("projects")
    to the input; they are found on this machine, which an analyzer can't do.
    """

    name = "day_planner"
    prompt = "v3"
    output = PlannerOutput
    needs_llm = False
    research = True

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        projects = data.get("projects", [])
        dirs = tuple(dict.fromkeys(path for p in projects for path in p.get("paths", [])))
        body = {
            "said": [redact(t) for t in data.get("said", [])],
            "intentions": data.get("intentions", []),
            "relations": data.get("relations", []),
            "unrelated": data.get("unrelated", []),
            "projects": projects,
            "rules": data.get("rules", {}),
            "growth_areas": data.get("growth_areas", []),
        }
        return LLMRequest(
            role="analyzer",
            effort="medium",
            max_tokens=8000,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
            tools=("Read", "Grep", "Glob") if dirs else (),
            dirs=dirs,
            timeout_s=600,
        )

    def fallback(self, data: dict[str, Any]) -> PlannerOutput:
        """Without Claude nothing can be read, and rules don't guess at code."""
        return PlannerOutput(intentions=())

    def to_payload(self, request_id: str, subject: str, output: PlannerOutput) -> DayPlanned:
        return DayPlanned(
            request_id=request_id,
            intentions=output.intentions,
            relations=output.relations,
            blocks=output.blocks,
            note=output.note,
        )


class PlanProposer:
    name = "plan_proposer"
    prompt = "v2"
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
                why=(
                    f"owed to someone; {o.get('resume_note') or 'unfinished'}"
                    if o.get("commitment")
                    else f"put off {o['deferred']} times: do it first today, or let it go"
                    if (o.get("deferred") or 0) >= 2
                    else o.get("resume_note") or "unfinished from an earlier day"
                ),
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
    prompt = "v2"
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
            missing_faculty=output.missing_faculty,
        )


from threadline.analyzers.captures import CaptureReader  # noqa: E402
from threadline.analyzers.engagement import EngagementPlanner  # noqa: E402
from threadline.analyzers.opportunity import OpportunityReader  # noqa: E402
from threadline.analyzers.questions import QuestionJudge  # noqa: E402
from threadline.analyzers.turns import TurnReader  # noqa: E402

ANALYZERS = {
    a.name: a
    for a in (
        IntentParser(),
        DayPlanner(),
        PlanProposer(),
        BlockExercise(),
        ExplainBackGrader(),
        TurnReader(),
        CaptureReader(),
        QuestionJudge(),
        OpportunityReader(),
        EngagementPlanner(),
    )
}
