"""Slice 4: the interrupt gate, the only way into the active block.

1. Interrupt now only if a commitment or a closing window can't wait for
   your next natural breakpoint.
2. Otherwise, if it can't wait for the checkpoint, suggest wrapping up the
   block at your next breakpoint inside it, and say why.
3. Otherwise wait for the checkpoint. Waiting is the default and leaves no
   event: agent completions, routine changes to the work model and
   development opportunities never get past here.

What counts as "can't wait": the latest moment the work can start and still
land before its deadline (what's left of it, calibrated, plus a margin) falls
before the block ends. A commitment is one you confirmed. A closing window is
an agent session that waits on you for work serving such a commitment.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from threadline.contracts.decisions import GateDecided
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.identity import derived_id
from threadline.deciders.rules import DayRules
from threadline.projections.selectors import live_candidates, queue, thread_label
from threadline.projections.state import State


class Settings(BaseModel):
    tz: str = "UTC"
    breakpoint_min: int = 10  # a natural breakpoint inside a block comes about this often
    margin_min: int = 10
    focus_blocks: tuple[str, ...] = ("deep", "development")


class InterruptGate:
    name = "interrupt_gate"
    version = "1"
    triggers = frozenset(
        {"day.forecast", "turn.assessed", "clock.tick", "commitment.confirmed", "block.started", "replan.accepted"}
    )
    reacts_to_late = False  # only what's live can interrupt

    def __init__(self, rules: DayRules | None = None) -> None:
        self._settings = Settings(tz=rules.tz if rules else "UTC")

    def settings(self) -> Settings:
        return self._settings

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        now = trigger.recorded_at
        workday = getattr(trigger.payload, "workday", None) or trigger.event.day
        d = state.days.get(workday)
        if d is None or d.condition == "comparison" or d.closed:
            return ()
        b = d.block(d.active_block)
        run = d.runs.get(d.active_block) if d.active_block else None
        if b is None or run is None or b.kind not in settings.focus_blocks or run.outcome:
            return ()
        block_end = run.started_at + timedelta(minutes=b.minutes)
        if block_end <= now:
            return ()  # the checkpoint is already due: that is the breakpoint
        cal = d.day_forecast.calibration if d.day_forecast else 1.0
        inside = set(b.objective_ids)
        out: list[Payload] = []

        def consider(subject: str, title: str, deadline: datetime, minutes: int, why: str) -> None:
            start_by = deadline - timedelta(minutes=minutes * cal + settings.margin_min)
            if start_by >= block_end:
                return  # it can wait for the checkpoint: step 3
            step = "interrupt" if start_by <= now + timedelta(minutes=settings.breakpoint_min) else "wrap_up"
            gate_id = str(derived_id("gate", b.block_id, subject, step))
            if gate_id in d.gates:
                return
            when = _hm(deadline, settings)
            reason = (
                f"{why} is due {when} and needs about {minutes} min: it can't wait for this block to end."
                if step == "interrupt"
                else f"{why} is due {when}: wrap up at your next breakpoint and start it by {_hm(start_by, settings)}."
            )
            out.append(
                GateDecided(
                    workday=workday,
                    gate_id=gate_id,
                    block_id=b.block_id,
                    step=step,  # type: ignore[arg-type]
                    subject_id=subject,
                    title=title,
                    reason=reason,
                    start_by=start_by,
                )
            )

        # Commitments outside the block whose own work can't wait.
        for c in live_candidates(d):
            if c.eff_kind != "commitment" or c.deadline is None or c.candidate_id in inside:
                continue
            if c.deadline <= now:
                continue  # already late: the replan and the heads-up handle it, not an interruption
            who = f" for {c.owed_to}" if c.owed_to and c.owed_to.lower() not in c.eff_title.lower() else ""
            consider(c.candidate_id, c.eff_title, c.deadline, c.eff_est, f"{c.eff_title}{who}")

        # Closing windows: an agent blocked on you, for a commitment due before the block ends.
        live = {c.candidate_id: c for c in live_candidates(d)}
        for s, a in queue(state, now):
            if a is None or not a.p.agent_waiting or a.p.urgency != "high" or s.thread_id in run.threads:
                continue
            c = live.get(a.p.serves or "")
            if c is None or c.deadline is None or c.deadline <= now or c.eff_kind != "commitment":
                continue
            # The agent can't continue until you answer: its remaining work waits behind you.
            need = a.p.minutes + (c.eff_est if c.candidate_id not in inside else 0)
            consider(
                s.session_id,
                a.p.ask,
                c.deadline,
                need,
                f"{thread_label(state, s.thread_id)} waits on you for {c.eff_title}, which",
            )
        return out


def _hm(at: datetime, settings: Settings) -> str:
    return at.astimezone(ZoneInfo(settings.tz)).strftime("%-I:%M %p").lower().replace(":00 ", " ")
