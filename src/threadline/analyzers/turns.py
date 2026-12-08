"""Reads one agent turn: what it demands of your thinking, work it surfaced,
where the thread stands, and its intellectual context and artifacts. What it
offers your understanding is the opportunity reader's job (A7). One request
per turn."""

from __future__ import annotations

import json
from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest, redact
from threadline.contracts.interpretations import TurnOutput, TurnRead

PROMPT_CHARS = 2500
REPLY_HEAD = 1500
REPLY_TAIL = 5000


def _text(content: ContentReader, h: str | None) -> str:
    raw = content(h) if h else None
    return redact(raw.decode("utf-8", "replace")).strip() if raw else ""


def _reply(text: str) -> str:
    """The start says what was done; the end says what it needs. Keep both."""
    if len(text) <= REPLY_HEAD + REPLY_TAIL:
        return text
    return text[:REPLY_HEAD] + "\n\n[… middle of the reply left out …]\n\n" + text[-REPLY_TAIL:]


class TurnReader:
    name = "turn_reader"
    prompt = "v2"
    output = TurnOutput
    needs_llm = True  # no rule can tell what a reply needs: unread turns show as unassessed
    per_request = True  # two turns that read alike are still two turns

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        prompt = _text(content, data.get("prompt_hash"))
        body = {
            "thread": data.get("thread"),
            "working_in": data.get("root"),
            "agent_still_running_tasks": data.get("background_tasks", 0),
            "before": data.get("summary"),
            "earlier_turns": data.get("history", []),
            "intentions": data.get("intentions", []),
            "contexts_today": data.get("contexts", []),
            "growth_areas": data.get("growth_areas", []),
            "they_asked": prompt[:PROMPT_CHARS] + ("…" if len(prompt) > PROMPT_CHARS else ""),
            "agent_replied": _reply(_text(content, data.get("reply_hash"))),
        }
        return LLMRequest(
            role="triage",
            effort="low",
            max_tokens=3000,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
            timeout_s=150,
        )

    def fallback(self, data: dict[str, Any]) -> TurnOutput | None:
        return None

    def to_payload(self, request_id: str, subject: str, output: TurnOutput) -> TurnRead:
        return TurnRead(request_id=request_id, session_id=subject, reading=output)
