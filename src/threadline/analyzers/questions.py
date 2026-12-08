"""Slice 5: the question-quality judge. Reads the questions you asked agents
on a day and grades each, so question quality can be measured over weeks.
Growth is measured by delayed explain-back and by this."""

from __future__ import annotations

from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest, redact
from threadline.contracts.interpretations import QuestionsJudged, QuestionsOutput

MIN_CHARS = 40  # shorter prompts are mostly "go on" and "yes"
MAX_PROMPTS = 10
EACH = 900


class QuestionJudge:
    name = "question_judge"
    prompt = "v1"
    output = QuestionsOutput
    needs_llm = True  # grading a question takes reading it; no rule can

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        texts = []
        for h in data.get("prompts", []):
            raw = content(h)
            text = redact(raw.decode("utf-8", "replace")).strip() if raw else ""
            if len(text) >= MIN_CHARS and not text.startswith(";;"):
                texts.append(text)
        texts = texts[-MAX_PROMPTS:]
        body = "\n\n".join(f"[{n}] {t[:EACH]}{'…' if len(t) > EACH else ''}" for n, t in enumerate(texts, 1))
        return LLMRequest(
            role="grader",
            effort="low",
            max_tokens=3000,
            system=template,
            user=f"The person's prompts to their coding agents on {data.get('workday')}:\n\n{body or '(none)'}",
            timeout_s=150,
        )

    def fallback(self, data: dict[str, Any]) -> None:
        return None

    def to_payload(self, request_id: str, subject: str, output: QuestionsOutput) -> QuestionsJudged:
        from datetime import date

        return QuestionsJudged(
            request_id=request_id, workday=date.fromisoformat(subject), grades=output.grades, pattern=output.pattern
        )
