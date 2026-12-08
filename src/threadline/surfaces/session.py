"""Renders hook replies and the status line from decisions and state."""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from threadline.contracts.decisions import PromptPolicyEvaluated
from threadline.contracts.envelope import Stored
from threadline.projections.selectors import agent_windows, queue, thread_label, while_agent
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
    "on track" only from the running forecast, never before there is one."""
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
    waiting = len(queue(state, now))
    if d.active_block and (b := d.block(d.active_block)) and (run := d.runs.get(d.active_block)):
        nxt = _next(d)
        tail = f" · next: {nxt}" if nxt else ""
        # In a block, what waits is accounted for: said so, never as a call to switch.
        held = f" · {waiting} waiting, accounted for" if waiting else ""
        held += _fit(d)
        raised = [g for g, seen in d.gates.values() if not seen and g.block_id == b.block_id]
        if raised:
            g = raised[-1]
            verb = "needs you now" if g.step == "interrupt" else "wrap up at your next breakpoint"
            return f"{b.kind.capitalize()} · {b.title} · {g.title} {verb}{tail}{growth}"
        if run.due:
            return f"{b.kind.capitalize()} · {b.title} · time's up: wrap up at your next breakpoint{tail}{held}{growth}"
        left = b.minutes - int(((now or run.started_at) - run.started_at).total_seconds() // 60)
        return (
            f"{b.kind.capitalize()} · {b.title} · {max(0, left)}m left{_window(state, d, run, now)}{held}{tail}{growth}"
        )
    needs = f" · {waiting} need{'s' if waiting == 1 else ''} you" if waiting else ""
    fc = d.day_forecast
    if fc is not None and fc.risks:
        needs += f" · {fc.risks[0].title} at risk"
    elif fc is not None and d.replan is None:
        needs += _fit(d)
    elif d.replan is not None and d.replan.based_on == d.accepted_plan_id:
        needs += " · updated plan waiting"
    if d.accepted_plan_id:
        nxt = _next(d)
        return (
            f"Threadline · between blocks{needs} · next: {nxt}"
            if nxt
            else f"Threadline · plan done{needs} · evening reflection"
        ) + growth
    return "Threadline · intake not finished · threadline open" + growth


def _window(state: State, d, run, now: datetime | None) -> str:
    """While an agent in this block works: what to think about, from the same context."""
    mine = [w for w in agent_windows(state, now) if w.thread_id in run.threads] or agent_windows(state, now)[:1]
    for w in mine:
        if (what := while_agent(state, d, w, now)) is not None:
            return f" · while {thread_label(state, w.thread_id)} works (~{w.left_min}m): {what}"
    return ""


def _fit(d) -> str:
    fc = d.day_forecast
    if fc is None or not d.accepted_plan_id:
        return ""
    return {"on_track": " · on track", "at_risk": " · tight", "over": " · doesn't fit: see the updated plan"}[fc.status]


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
