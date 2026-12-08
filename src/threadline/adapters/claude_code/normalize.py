"""Turns a hook observation, as the shim sends it, into facts.

The body is ``{observation_id, received_at, config_dir, harness, payload}``,
where ``payload`` is exactly what the agent passed to the hook on stdin.

Claude Code and Codex send the same events with nearly the same fields. Codex
names a turn ``turn_id`` where Claude Code names its prompt ``prompt_id``;
both identify one prompt and the turn that answers it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from threadline.adapters import workspace
from threadline.adapters.claude_code import turns
from threadline.config import VERSION, RuntimeSettings
from threadline.contracts.envelope import Channel, Event, Source
from threadline.contracts.facts.agent import Harness, PromptSubmitted, SessionEnded, SessionStarted, TurnEnded
from threadline.contracts.identity import derived_id, observation_key, prompt_key, turn_key, turn_key_prefix
from threadline.domain.threads import thread_id
from threadline.domain.time import parse_instant, workday
from threadline.log.store import ContentStore, EventStore

HARNESS: Harness = "claude_code"
HARNESSES: dict[str, Harness] = {"claude-code": "claude_code", "codex": "codex"}
HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "SessionEnd")
_MARKER = re.compile(r"^;;(off|r)?(?=\s|$)")


def marker(text: str) -> str | None:
    """The growth-mode marker at the start of a prompt, if any."""
    m = _MARKER.match(text.lstrip())
    return m.group(0) if m else None


_DECISION = re.compile(
    r"\b(should (?:i|we)\b|which (?:one|option|approach|way|is better|would you)|what would you (?:pick|choose|do)"
    r"|what do you (?:recommend|suggest)|(?:pick|choose|decide) between|pros and cons|trade-?offs?"
    r"|is it better to|or should (?:i|we))",
    re.I,
)


CUE_MAX_CHARS = 1200
_SENTENCE = re.compile(r"(?<=[?.!])\s+|\n+")


def decision_cue(text: str) -> str | None:
    """The fast check: does this prompt ask the agent to make a decision for
    you? Only a question does: a sentence ending in "?" that asks which option,
    or what to choose. A long brief that mentions trade-offs is asking for
    work, not for a call, so it never counts. Microseconds."""
    if len(text) > CUE_MAX_CHARS:
        return None
    for sentence in _SENTENCE.split(text):
        if sentence.rstrip().endswith("?") and (m := _DECISION.search(sentence)):
            return m.group(0).lower()
    return None


@dataclass
class Context:
    store: EventStore
    content: ContentStore
    settings: RuntimeSettings


def normalize(body: dict[str, Any], ctx: Context, channel: Channel = Channel.LIVE) -> list[Event]:
    obs = UUID(str(body["observation_id"]))
    received = parse_instant(str(body["received_at"]))
    p: dict[str, Any] = body["payload"]
    name = p.get("hook_event_name")
    sid = p.get("session_id")
    if name not in HOOK_EVENTS or not sid:
        return []
    harness = HARNESSES.get(str(body.get("harness") or "claude-code"), HARNESS)
    ws = workspace.resolve(str(p.get("cwd") or ""))
    common: dict[str, Any] = {
        "id": derived_id("hook", obs, 0),
        "occurred_at": received,
        "day": workday(received, ctx.settings.tz, ctx.settings.day_boundary_hour),
        "source": Source(component=f"{harness}.hook", version=VERSION, channel=channel),
        "thread_id": thread_id(ws.root, ws.branch),
        "session_id": sid,
    }
    config_dir = body.get("config_dir")

    if name == "SessionStart":
        payload = SessionStarted(
            harness=harness,
            start_source=str(p.get("source") or "startup"),
            workspace=ws,
            config_dir=config_dir,
            transcript_path=p.get("transcript_path"),
            model=p.get("model") if isinstance(p.get("model"), str) else None,
        )
        return [Event.of(payload, source_key=observation_key(harness, name, obs), **common)]

    if name == "UserPromptSubmit":
        text = str(p.get("prompt") or "")
        pid = p.get("prompt_id") or p.get("turn_id")
        payload = PromptSubmitted(
            harness=harness,
            prompt_id=pid,
            workspace=ws,
            text_hash=ctx.content.put(text.encode()) if text else None,
            text_chars=len(text),
            permission_mode=p.get("permission_mode"),
            config_dir=config_dir,
            marker=marker(text),
            decision_cue=decision_cue(text),
        )
        key = prompt_key(pid, harness) if pid else observation_key(harness, name, obs)
        return [Event.of(payload, source_key=key, **common)]

    if name == "Stop":
        pid = p.get("prompt_id") or p.get("turn_id")
        message = str(p.get("last_assistant_message") or "")
        retried = ctx.store.find(id=common["id"])
        if retried is not None and isinstance(retried.payload, TurnEnded):
            # A retry of an observation already logged keeps the number it got.
            index, key = retried.payload.stop_index, retried.event.source_key
        elif pid:
            existing = existing_turns(ctx.store, pid, harness)
            imported = [(i, t) for i, t, ch in existing if ch is Channel.IMPORT]
            index = turns.match_live(received, imported)
            if index is None:
                index = turns.next_index([(i, t) for i, t, _ in existing])
            key = turn_key(pid, index, harness)
        else:
            index, key = 0, observation_key(harness, name, obs)
        payload = TurnEnded(
            harness=harness,
            prompt_id=pid,
            stop_index=index,
            workspace=ws,
            message_hash=ctx.content.put(message.encode()) if message else None,
            message_chars=len(message),
            background_tasks=len(p.get("background_tasks") or ()),
        )
        return [Event.of(payload, source_key=key, **common)]

    payload = SessionEnded(harness=harness, reason=p.get("reason"))
    return [Event.of(payload, source_key=observation_key(harness, name, obs), **common)]


def existing_turns(store: EventStore, prompt_id: str, harness: str = HARNESS) -> list[tuple[int, Any, Channel]]:
    out = []
    for s in store.with_key_prefix(turn_key_prefix(prompt_id, harness)):
        if isinstance(s.payload, TurnEnded):
            out.append((s.payload.stop_index, s.occurred_at, s.event.source.channel))
    return out
