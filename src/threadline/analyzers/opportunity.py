"""The opportunity analyzer (A7): what responding to one agent turn could do
for the person's own thinking. It reads both sides of the exchange, knows
their growth areas and what their explain-backs keep missing, and never
decides fit: the engagement plan does.

It runs only for turns whose demand is more than routine, so its cost follows
the turns that can teach something."""

from __future__ import annotations

import json
from typing import Any, get_args

from threadline.analyzers.base import ContentReader, LLMRequest
from threadline.analyzers.turns import PROMPT_CHARS, _reply, _text
from threadline.contracts.interpretations import Faculty, OpportunityOutput, OpportunityRead

GROWTH_PREMIUM = {"high": 15, "medium": 10, "low": 0, "none": 0}


class OpportunityReader:
    name = "opportunity_reader"
    prompt = "v1"
    output = OpportunityOutput
    needs_llm = False  # without Claude, the turn reading's own triage stands in
    per_request = True

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        prompt = _text(content, data.get("prompt_hash"))
        body = {
            "thread": data.get("thread"),
            "demand": data.get("demand"),
            "ask": data.get("ask"),
            "context": data.get("context"),
            "where_it_stands": data.get("summary"),
            "intentions": data.get("intentions", []),
            "growth_areas": data.get("growth_areas", []),
            "often_missing": data.get("often_missing", []),
            "recent_faculties": data.get("recent_faculties", []),
            "they_asked": prompt[:PROMPT_CHARS] + ("…" if len(prompt) > PROMPT_CHARS else ""),
            "agent_replied": _reply(_text(content, data.get("reply_hash"))),
        }
        return LLMRequest(
            role="triage",
            effort="medium",
            max_tokens=2500,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
            timeout_s=150,
        )

    def fallback(self, data: dict[str, Any]) -> OpportunityOutput:
        """The turn reader's triage: its value, question and background."""
        value = data.get("value") or "none"
        areas = [a for a in data.get("growth_areas", []) if a.lower() in (data.get("context") or "").lower()]
        known = {f.lower(): f for f in get_args(Faculty)}
        faculty = next((known[f.lower()] for f in data.get("faculties", []) if f.lower() in known), None)
        return OpportunityOutput(
            value=value,
            faculty=faculty,
            position_question=data.get("question"),
            primer=data.get("knowledge"),
            growth_minutes=GROWTH_PREMIUM.get(value, 0),
            growth_area=areas[0] if areas else None,
        )

    def to_payload(self, request_id: str, subject: str, output: OpportunityOutput) -> OpportunityRead:
        return OpportunityRead(request_id=request_id, session_id=subject, reading=output)
