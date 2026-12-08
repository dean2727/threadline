"""Facts about agent sessions, from live hooks and from imported transcripts."""

from __future__ import annotations

from typing import Literal

from threadline.contracts.envelope import Frozen, Kind, Payload
from threadline.contracts.registry import event_type

Harness = Literal["claude_code", "codex"]


class Workspace(Frozen):
    root: str  # repository or worktree root, or the working directory outside git
    branch: str  # "" when unknown, "HEAD" when detached
    cwd: str


@event_type("agent.session_started", Kind.FACT)
class SessionStarted(Payload):
    harness: Harness
    start_source: str  # startup, resume, clear, compact, fork
    workspace: Workspace
    config_dir: str | None = None
    transcript_path: str | None = None
    model: str | None = None


@event_type("agent.prompt_submitted", Kind.FACT)
class PromptSubmitted(Payload):
    harness: Harness
    prompt_id: str | None  # Claude Code's prompt ID; absent only on very old versions
    workspace: Workspace
    text_hash: str | None  # the prompt's text, in the content store
    text_chars: int
    permission_mode: str | None = None
    prompt_source: str | None = None  # only known from transcripts: typed, sdk
    config_dir: str | None = None
    # A Threadline marker at the start of the prompt: ";;" growth mode on,
    # ";;r" reveal, ";;off" off. Detected by the adapter, which sees the text.
    marker: str | None = None
    # Slice 4, the fast check: the phrase that makes the prompt ask the agent
    # for a decision, if one does. Detected by the adapter; never slows the hook.
    decision_cue: str | None = None


@event_type("agent.turn_ended", Kind.FACT)
class TurnEnded(Payload):
    harness: Harness
    prompt_id: str | None
    stop_index: int  # position of this stop among the stops of its prompt
    workspace: Workspace
    message_hash: str | None = None  # the agent's final message, in the content store
    message_chars: int = 0
    background_tasks: int = 0


@event_type("agent.session_ended", Kind.FACT)
class SessionEnded(Payload):
    harness: Harness
    reason: str | None = None
