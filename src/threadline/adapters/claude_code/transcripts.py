"""Reads prompts and turn ends from Claude Code transcript files.

A prompt is a user entry with a ``promptId`` that you wrote: not tool output,
not a meta entry, not system-injected, and not a copy made by a fork. A turn
end is a ``stop_hook_summary`` system entry, which Claude Code writes each time
the Stop hooks run, so it corresponds one to one with the live Stop hook.
Subagent transcripts (side chains) are skipped.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from threadline.domain.time import parse_instant


@dataclass(frozen=True)
class TranscriptPrompt:
    session_id: str
    prompt_id: str
    at: datetime
    cwd: str
    branch: str | None
    text: str
    prompt_source: str | None


@dataclass(frozen=True)
class TranscriptStop:
    session_id: str
    prompt_id: str
    at: datetime
    cwd: str
    branch: str | None


@dataclass
class Transcript:
    path: Path
    prompts: list[TranscriptPrompt] = field(default_factory=list)
    stops: list[TranscriptStop] = field(default_factory=list)
    skipped_lines: int = 0


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _is_prompt(e: dict[str, Any]) -> bool:
    return (
        bool(e.get("promptId"))
        and not e.get("isMeta")
        and not e.get("toolUseResult")
        and e.get("promptSource") != "system"
        and bool(_text((e.get("message") or {}).get("content")).strip())
    )


def parse(path: Path) -> Transcript:
    out = Transcript(path=path)
    last_prompt_id: str | None = None
    with path.open("rb") as fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                out.skipped_lines += 1
                continue
            if not isinstance(e, dict) or e.get("isSidechain") or e.get("forkedFrom"):
                continue
            kind, sid, ts = e.get("type"), e.get("sessionId"), e.get("timestamp")
            if not sid or not isinstance(ts, str):
                continue
            try:
                at = parse_instant(ts)
            except ValueError:
                out.skipped_lines += 1
                continue
            if kind == "user" and e.get("promptId"):
                last_prompt_id = e["promptId"]
                if _is_prompt(e):
                    out.prompts.append(
                        TranscriptPrompt(
                            session_id=sid,
                            prompt_id=e["promptId"],
                            at=at,
                            cwd=e.get("cwd") or "",
                            branch=e.get("gitBranch"),
                            text=_text(e["message"]["content"]),
                            prompt_source=e.get("promptSource"),
                        )
                    )
            elif kind == "system" and e.get("subtype") == "stop_hook_summary" and last_prompt_id:
                out.stops.append(
                    TranscriptStop(
                        session_id=sid,
                        prompt_id=last_prompt_id,
                        at=at,
                        cwd=e.get("cwd") or "",
                        branch=e.get("gitBranch"),
                    )
                )
    return out


def session_files(projects_dir: Path) -> list[Path]:
    """Top-level session transcripts only; deeper files belong to subagents."""
    return sorted(projects_dir.glob("*/*.jsonl"))
