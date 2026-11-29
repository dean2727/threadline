"""Prompt-time policy: growth mode and switching friction, in the moment.

Runs on live prompts only (never late or historical ones), inside the same step
as the prompt, so its decision is the hook's reply.

- Growth mode: ";;" at the start of a prompt turns it on for the thread,
  ";;r" asks the agent to reveal its conclusion, ";;off" turns it off.
- Friction: in a deep or development block, a prompt to a thread outside the
  block's context is held once, with what waiting costs. Sending the same
  prompt again within the confirm window is a deliberate switch: the thread
  joins the block and gets no more friction.
- On a comparison day there is neither.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from pydantic import BaseModel

from threadline.contracts.decisions import PromptPolicyEvaluated
from threadline.contracts.envelope import Payload, Stored
from threadline.contracts.facts.agent import PromptSubmitted
from threadline.projections.selectors import thread_label, waiting_threads
from threadline.projections.state import State


class SessionTexts(BaseModel):
    """Injected into agent sessions. Loaded from versioned files at startup."""

    growth_on: str
    growth_continue: str
    growth_reveal: str
    growth_off: str
    version: str  # e.g. "growth_mode@v1"


class Settings(BaseModel):
    texts: SessionTexts
    confirm_window_s: int = 300
    friction_blocks: tuple[str, ...] = ("deep", "development")


class PromptPolicy:
    name = "prompt_policy"
    version = "1"
    triggers = frozenset({"agent.prompt_submitted"})
    reacts_to_late = False

    def __init__(self, texts: SessionTexts) -> None:
        self._settings = Settings(texts=texts)

    def settings(self) -> Settings:
        return self._settings

    def decide(self, state: State, trigger: Stored, settings: Settings) -> Sequence[Payload]:
        p = trigger.payload
        tid = trigger.event.thread_id
        if not isinstance(p, PromptSubmitted) or tid is None:
            return ()
        workday = trigger.event.day
        d = state.days.get(workday)
        condition = d.condition if d else None
        base = {"workday": workday, "prompt_event_id": str(trigger.id), "thread_id": tid, "text_hash": p.text_hash}
        t = settings.texts

        if condition == "comparison":
            if p.marker:
                note = "Threadline: today is a comparison day, so growth mode is off. Ignore the ';;' marker."
                return (PromptPolicyEvaluated(**base, action="inject", growth="none", context=note),)
            return (PromptPolicyEvaluated(**base, action="allow", growth="none"),)

        growth, context = "none", None
        if p.marker == ";;off":
            growth, context = "off", t.growth_off
        elif p.marker == ";;r":
            growth, context = "reveal", t.growth_reveal
        elif p.marker == ";;":
            growth, context = "on", t.growth_on
        elif tid in state.growth_threads:
            growth, context = "continue", t.growth_continue
        instruction = t.version if context else None

        adopt = confirmed = False
        b = d.block(d.active_block) if d else None
        run = d.runs.get(d.active_block) if d and d.active_block else None
        if (
            d is not None
            and b is not None
            and run is not None
            and b.kind in settings.friction_blocks
            and tid not in run.threads
        ):
            if not run.threads:
                adopt = True  # the first thread you work in becomes the block's context
            elif (
                d.last_friction is not None
                and d.last_friction[0] == tid
                and d.last_friction[1] == p.text_hash
                and trigger.occurred_at - d.last_friction[2] <= timedelta(seconds=settings.confirm_window_s)
            ):
                confirmed = True
            else:
                return (
                    PromptPolicyEvaluated(
                        **base, action="block", growth="none", reason=self._reason(state, d, b, run, tid, trigger)
                    ),
                )

        action = "inject" if context else "allow"
        return (
            PromptPolicyEvaluated(
                **base,
                action=action,
                growth=growth,
                adopt_thread=adopt,
                confirmed_switch=confirmed,
                context=context,
                instruction=instruction,
            ),
        )

    def _reason(self, state: State, d, b, run, tid: str, trigger: Stored) -> str:
        here = thread_label(state, tid)
        left = max(0, b.minutes - int((trigger.recorded_at - run.started_at).total_seconds() // 60))
        later = [x for x in (d.plan.blocks if d.plan else ()) if x.kind == "batch" and (d.runs.get(x.block_id) is None)]
        if tid in waiting_threads(state, trigger.recorded_at):
            when = (
                "It's accounted for: it goes in the next batch block."
                if later
                else "It's accounted for: it's waiting for you."
            )
            cost = "Its latest response hasn't been assessed yet, so Threadline can't say what waiting costs."
        else:
            when = "Nothing there is waiting on you that Threadline knows of."
            cost = "Threadline hasn't assessed that thread, so it can't say what waiting costs."
        return (
            f'Threadline: you\'re in a {b.kind} block on "{b.title}" ({left} min left). {here}: {when} {cost} '
            "To switch anyway, send the same prompt again."
        )
