"""Reads one thing you parked: is it a commitment, owed to someone by a time?"""

from __future__ import annotations

import json
import re
from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest, redact
from threadline.contracts.interpretations import CaptureOutput, CaptureRead

_BY = re.compile(r"\b(?:by|before|due(?: at)?)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.I)
_OWED = re.compile(r"\b(?:for|to|owe|promised|told)\s+([A-Z][a-z]+)\b")
_NEEDS = re.compile(r"\b([A-Z][a-z]+)\s+(?:needs|wants|is waiting on|expects)\b")


class CaptureReader:
    name = "capture_reader"
    prompt = "v1"
    output = CaptureOutput
    needs_llm = False  # "X needs Y by 3pm" reads without one
    per_request = True

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        body = {"now": data.get("now"), "captured": redact(data.get("text", "")), "today": data.get("intentions", [])}
        return LLMRequest(
            role="triage",
            effort="low",
            max_tokens=600,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False),
            timeout_s=90,
        )

    def fallback(self, data: dict[str, Any]) -> CaptureOutput | None:
        text = str(data.get("text", ""))
        by = _BY.search(text)
        who = _NEEDS.search(text) or _OWED.search(text)
        if by is None:
            return CaptureOutput(commitment=False)
        hour, minute, half = int(by.group(1)), int(by.group(2) or 0), (by.group(3) or "").lower()
        if half == "pm" and hour < 12:
            hour += 12
        elif not half and hour < 8:
            hour += 12  # "by 3" during a workday means the afternoon
        if hour > 23 or minute > 59:
            return CaptureOutput(commitment=False)
        title = " ".join(_BY.sub("", text).split()).strip(" ,.;:-")
        return CaptureOutput(
            commitment=True,
            title=title[:80] or text[:80],
            owed_to=who.group(1) if who else None,
            deadline=f"{hour:02d}:{minute:02d}",
            minutes=30,
        )

    def to_payload(self, request_id: str, subject: str, output: CaptureOutput) -> CaptureRead:
        return CaptureRead(request_id=request_id, reading=output)
