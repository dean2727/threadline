"""Imports transcripts as historical facts.

Historical facts fold into history only: they wake no decider and request no
analysis. Each file is one transaction. Prompts share their source identity
with the live hook, so a prompt seen both ways is one event.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from threadline.adapters import workspace
from threadline.adapters.claude_code import transcripts, turns
from threadline.adapters.claude_code.normalize import HARNESS, existing_turns
from threadline.config import VERSION, RuntimeSettings
from threadline.contracts.envelope import Channel, Event, Source
from threadline.contracts.facts.agent import PromptSubmitted, TurnEnded, Workspace
from threadline.contracts.identity import derived_id, prompt_key, turn_key
from threadline.domain.threads import thread_id
from threadline.domain.time import workday
from threadline.log.store import ContentStore, EventStore
from threadline.runtime.reactor import Reactor

SOURCE = Source(component="claude_code.importer", version=VERSION, channel=Channel.IMPORT)


@dataclass
class FileResult:
    path: Path
    new: int
    known: int
    skipped_lines: int


def events_for(
    t: transcripts.Transcript, store: EventStore, content: ContentStore, settings: RuntimeSettings
) -> list[Event]:
    events: list[Event] = []

    def common(sid: str, at: datetime, cwd: str, branch: str | None) -> tuple[dict[str, Any], Workspace]:
        ws = workspace.resolve(cwd, branch_hint=branch)
        return {
            "occurred_at": at,
            "day": workday(at, settings.tz, settings.day_boundary_hour),
            "source": SOURCE,
            "thread_id": thread_id(ws.root, ws.branch),
            "session_id": sid,
        }, ws

    for pr in t.prompts:
        c, ws = common(pr.session_id, pr.at, pr.cwd, pr.branch)
        key = prompt_key(pr.prompt_id)
        payload = PromptSubmitted(
            harness=HARNESS,
            prompt_id=pr.prompt_id,
            workspace=ws,
            text_hash=content.put(pr.text.encode()),
            text_chars=len(pr.text),
            prompt_source=pr.prompt_source,
        )
        events.append(Event.of(payload, id=derived_id("import", key), source_key=key, **c))

    by_prompt: dict[str, list[transcripts.TranscriptStop]] = defaultdict(list)
    for st in t.stops:
        by_prompt[st.prompt_id].append(st)
    for pid, stops in by_prompt.items():
        existing = [(i, at) for i, at, _ in existing_turns(store, pid)]
        indices = turns.align([s.at for s in stops], existing)
        for st, index in zip(stops, indices, strict=True):
            c, ws = common(st.session_id, st.at, st.cwd, st.branch)
            key = turn_key(pid, index)
            payload = TurnEnded(harness=HARNESS, prompt_id=pid, stop_index=index, workspace=ws)
            events.append(Event.of(payload, id=derived_id("import", key), source_key=key, **c))

    events.sort(key=lambda e: e.occurred_at)
    return events


def import_files(files: list[Path], reactor: Reactor, store: EventStore, content: ContentStore) -> Iterator[FileResult]:
    for path in files:
        t = transcripts.parse(path)
        events = events_for(t, store, content, reactor.settings)
        new = len(reactor.ingest(events)) if events else 0
        yield FileResult(path=path, new=new, known=len(events) - new, skipped_lines=t.skipped_lines)
