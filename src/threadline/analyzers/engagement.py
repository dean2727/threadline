"""The engagement planner: the rest of the day as engagement with ideas.

Given what is left of your intentions, what every agent session demands of
your thinking, what each could develop, which agents are working and for how
long, and how your energy and switching have gone, it groups the work into
blocks by intellectual context and kind of thinking, chooses growth or
efficient mode per item, fills agent windows, and says how each new demand
fits. The rules then check it: capacity, commitments and the active block are
theirs, never the model's.

Its input carries the rule baseline, which is also its fallback.
"""

from __future__ import annotations

import json
from typing import Any

from threadline.analyzers.base import ContentReader, LLMRequest
from threadline.contracts.interpretations import EngagementOutput, EngagementPlanned


class EngagementPlanner:
    name = "engagement_planner"
    prompt = "v1"
    output = EngagementOutput
    needs_llm = False  # the rule baseline stands
    per_request = True

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest:
        body = {k: v for k, v in data.items() if k not in ("sig", "because", "baseline_placements")}
        return LLMRequest(
            role="analyzer",
            effort="medium",
            max_tokens=6000,
            system=template,
            user=json.dumps(body, indent=1, ensure_ascii=False, default=str),
            timeout_s=240,
        )

    def fallback(self, data: dict[str, Any]) -> EngagementOutput:
        return EngagementOutput.model_validate(
            {"blocks": data.get("baseline", []), "placements": data.get("baseline_placements", []), "note": None}
        )

    def to_payload(self, request_id: str, subject: str, output: EngagementOutput) -> EngagementPlanned:
        from datetime import date

        return EngagementPlanned(request_id=request_id, workday=date.fromisoformat(subject), plan=output)
