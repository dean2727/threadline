"""Renders hook replies and the status line from decisions and state."""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from threadline.contracts.decisions import PromptPolicyEvaluated
from threadline.contracts.envelope import Stored
from threadline.projections.state import State


def hook_reply(out: Sequence[Stored]) -> dict[str, Any] | None:
    """The UserPromptSubmit reply for the prompt-policy decision in this step."""
    p = next((s.payload for s in out if isinstance(s.payload, PromptPolicyEvaluated)), None)
    if p is None or p.action == "allow":
        return None
    if p.action == "block":
        return {
            "decision": "block",
            "reason": p.reason or "Threadline held this prompt.",
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit"},
        }
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": p.context or ""}}


def status_line(state: State, workday: date, now: datetime | None) -> str:
    """What every agent session's status line shows. Claims only what is logged:
    slice 1 has no running forecast after the plan is accepted, so it never
    says "on track"."""
    d = state.days.get(workday)
    growth = (
        " · growth on: " + ", ".join(sorted(state.threads[t].label for t in state.growth_threads if t in state.threads))
        if state.growth_threads
        else ""
    )
    if d is None:
        return "Threadline · no plan yet today · threadline open" + growth
    if d.condition == "comparison":
        return "Threadline · comparison day: no planning, friction or growth mode · reflections tonight"
    if d.closed:
        return "Threadline · day closed"
    if d.active_block and (b := d.block(d.active_block)) and (run := d.runs.get(d.active_block)):
        nxt = _next(d)
        tail = f" · next: {nxt}" if nxt else ""
        if run.due:
            return f"{b.kind.capitalize()} · {b.title} · time's up: wrap up at your next breakpoint{tail}{growth}"
        left = b.minutes - int(((now or run.started_at) - run.started_at).total_seconds() // 60)
        return f"{b.kind.capitalize()} · {b.title} · {max(0, left)}m left{tail}{growth}"
    if d.accepted_plan_id:
        nxt = _next(d)
        return (
            f"Threadline · between blocks · next: {nxt}" if nxt else "Threadline · plan done · evening reflection"
        ) + growth
    return "Threadline · intake not finished · threadline open" + growth


def _next(d) -> str | None:
    for b in d.plan.blocks if d.plan else ():
        run = d.runs.get(b.block_id)
        if b.block_id != d.active_block and not (run and run.outcome):
            return b.title if b.kind in ("batch", "dispatch") else f"{b.kind.capitalize()} · {b.title}"
    return None


def write_status(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(text + "\n")
    os.replace(tmp, path)
