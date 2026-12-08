"""Source identities and event IDs.

A source identity names the real-world occurrence, so it has to be computable
from every source that can observe it. Appending an event whose identity is
already in the log adds nothing. Event IDs are deterministic too, so a retried
observation is recognised by its ID.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid5

NAMESPACE = UUID("6f1c2f63-7a5e-4b8e-9d1a-3c2b7e0f5a11")


def derived_id(*parts: object) -> UUID:
    """A stable UUID for an event derived from something else."""
    return uuid5(NAMESPACE, "\x1f".join(str(p) for p in parts))


# Claude Code. A prompt is identified by Claude Code's prompt ID alone, not by
# session, because a forked session copies its parent's prompts.
def prompt_key(prompt_id: str, harness: str = "claude_code") -> str:
    return f"{harness}:prompt:{prompt_id}"


def turn_key_prefix(prompt_id: str, harness: str = "claude_code") -> str:
    return f"{harness}:turn:{prompt_id}:"


def turn_key(prompt_id: str, stop_index: int, harness: str = "claude_code") -> str:
    return f"{turn_key_prefix(prompt_id, harness)}{stop_index}"


def observation_key(harness: str, hook_event: str, observation_id: UUID) -> str:
    """For events only a live hook observes, the shim's ID covers retries."""
    return f"{harness}:{hook_event}:{observation_id}"


def tick_key(minute: datetime) -> str:
    return f"clock:tick:{minute.isoformat()}"


def decision_key(decider: str, trigger_id: UUID, position: int) -> str:
    return f"decision:{decider}:{trigger_id}:{position}"


def runtime_key(name: str, discriminator: object) -> str:
    return f"runtime:{name}:{discriminator}"
