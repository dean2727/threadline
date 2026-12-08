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
from threadline.projections.selectors import queue, thread_label, waiting_threads, worth_values
from threadline.projections.state import State


class SessionTexts(BaseModel):
    """Injected into agent sessions. Loaded from versioned files at startup."""

    growth_on: str
    growth_continue: str
    growth_reveal: str
    growth_off: str
    version: str  # e.g. "growth_mode@v1"


DEMAND_NOUN = {
    "approve": "go-ahead",
    "review": "review",
    "position": "call of your own",
    "tradeoff": "trade-off decision",
    "understand_first": "read-up, then a reply",
    "gap": "check of your understanding",
    "external": "follow-up",
}
NOUN = {"confirm": "approval", "review": "review", "judgment": "decision", "learn": "read-up", "external": "follow-up"}

# Reassurance fades as trust builds: holds you let stand in the last two weeks.
FADE_SHORT = 8
FADE_TO_LINE = 20
FADE_DAYS = 14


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
        reveal_at = None
        early = False
        until = state.growth_until.get(tid)
        if p.marker == ";;off":
            growth, context = "off", t.growth_off
        elif p.marker == ";;r":
            growth, context, early = "reveal", t.growth_reveal, True
        elif p.marker == ";;":
            growth, context = "on", t.growth_on
        elif tid in state.growth_threads and until is not None and trigger.occurred_at >= until:
            # The time box you agreed to when growth mode started has run out.
            growth = "reveal"
            context = (
                f"{t.growth_reveal}\n\nThreadline: the time box agreed for this decision has ended, so reveal now."
            )
        elif tid in state.growth_threads:
            growth, context = "continue", t.growth_continue
        elif p.decision_cue and tid not in state.growth_declined and self._worth_it(state, trigger):
            # The fast check: a prompt asking the agent to decide is the one
            # moment to catch the opportunity before the answer streams.
            growth = "fast"
            context = (
                f"{t.growth_on}\n\nThreadline: growth mode is on for this one decision because the prompt asks for "
                f'one ("{p.decision_cue}"). The person can reply ;;r to see your recommendation now, '
                "or ;;off to keep this thread efficient."
            )
        if growth in ("on", "fast") and context:
            # What the opportunity reader found worth reasoning through, for the agent to put to the person.
            o = state.work.opportunities.get(trigger.event.session_id or "")
            if o is not None and o.position_question:
                context += f"\n\nThreadline: a question worth putting to the person first: {o.position_question}"
        instruction = t.version if context else None

        adopt = confirmed = False
        b = d.block(d.active_block) if d else None
        run = d.runs.get(d.active_block) if d and d.active_block else None
        if growth in ("on", "continue", "fast") and d is not None and b is not None:
            # Growth mode is time-boxed when a commitment is due: learning
            # stays, but it can't cost the deadline.
            due = [
                c
                for x in b.objective_ids
                if (c := d.candidates.get(x)) is not None
                and c.live
                and c.eff_kind == "commitment"
                and c.deadline is not None
                and c.deadline > trigger.occurred_at
            ]
            if due:
                c = min(due, key=lambda c: c.deadline or trigger.occurred_at)
                assert c.deadline is not None
                mins = int((c.deadline - trigger.occurred_at).total_seconds() // 60)
                who = f" to {c.owed_to}" if c.owed_to else ""
                box = max(5, min(15, mins // 4))
                if growth == "on" or until is None:
                    reveal_at = trigger.occurred_at + timedelta(minutes=box)
                at = (reveal_at or until or trigger.occurred_at).astimezone().strftime("%-I:%M")
                context = (
                    f"{context}\n\nThreadline: time-box this. {c.eff_title} is owed{who} in {mins} min. "
                    f"Tell the person now that growth mode ends at {at}: if they haven't reached a position by "
                    "then, you will give your recommendation, and they agree to that by carrying on. Keep the "
                    "teaching to one short check of understanding per step: the deadline comes first."
                )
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
                reveal_at=reveal_at,
                early_reveal=early,
            ),
        )

    def _worth_it(self, state: State, trigger: Stored) -> bool:
        """Selective: not when the turn reading ranked this session's opportunities low."""
        a = state.work.assessments.get(trigger.event.session_id or "")
        return a is None or a.p.value in worth_values(state)

    def _reason(self, state: State, d, b, run, tid: str, trigger: Stored) -> str:
        here = thread_label(state, tid)
        left = max(0, b.minutes - int((trigger.recorded_at - run.started_at).total_seconds() // 60))
        later = [x for x in (d.plan.blocks if d.plan else ()) if x.kind == "batch" and (d.runs.get(x.block_id) is None)]
        assessed = [(s, a) for s, a in queue(state, trigger.recorded_at) if s.thread_id == tid and a is not None]
        if assessed:
            sess, found = assessed[0]
            a = found.p
            placed = next(
                (
                    x
                    for x in (d.plan.blocks if d.plan else ())
                    if f"d:{sess.session_id}" in x.demands and x.block_id not in d.runs
                ),
                None,
            )
            where = f"in {placed.title}" if placed else "in the next batch" if later else "when this block ends"
            noun = DEMAND_NOUN.get(a.demand or "", NOUN.get(a.needs, "look"))
            what = f"needs a {a.minutes}-minute {noun} {where}"
            c = d.candidates.get(a.serves or "")
            risky = bool(d.day_forecast and d.day_forecast.risks)
            if c is not None and c.eff_kind == "commitment":
                cost = f"It serves {c.eff_title}; Threadline will interrupt you if that can't wait."
            elif risky:
                cost = "Waiting costs this thread time; your commitments are tracked separately."
            else:
                cost = "Waiting delays nothing you've committed to."
            when = f"It {what}." + (" The agent is paused until you answer." if a.agent_waiting else "")
        elif tid in waiting_threads(state, trigger.recorded_at):
            when = (
                "It's accounted for: it goes in the next batch block."
                if later
                else "It's accounted for: it's waiting for you."
            )
            cost = "Its latest response hasn't been assessed yet, so Threadline can't say what waiting costs."
        else:
            when = "Nothing there is waiting on you that Threadline knows of."
            cost = "Threadline hasn't assessed that thread, so it can't say what waiting costs."
        # Reassurance fades as trust builds: each hold you let stand counts.
        trust = sum(1 for at in state.trusted_holds if at > trigger.occurred_at - timedelta(days=FADE_DAYS))
        if trust >= FADE_TO_LINE:
            return f"Threadline: {b.title}, {left} min left. Send again to switch."
        if trust >= FADE_SHORT:
            return f"Threadline: {here} is accounted for. {left} min left in {b.title}. Send again to switch."
        return (
            f'Threadline: you\'re in a {b.kind} block on "{b.title}" ({left} min left). {here}: {when} {cost} '
            "To switch anyway, send the same prompt again."
        )
