"""Facts the runtime records about itself, including what didn't happen."""

from __future__ import annotations

from uuid import UUID

from pydantic import AwareDatetime

from threadline.contracts.envelope import Kind, Payload
from threadline.contracts.registry import event_type


@event_type("clock.tick", Kind.FACT)
class ClockTicked(Payload):
    minute: AwareDatetime


@event_type("daemon.started", Kind.FACT)
class DaemonStarted(Payload):
    version: str
    pid: int
    replayed_events: int
    spooled_files: int


@event_type("decider.failed", Kind.FACT)
class DeciderFailed(Payload):
    decider: str
    version: str
    trigger_id: UUID
    error: str


@event_type("import.completed", Kind.FACT)
class ImportCompleted(Payload):
    importer: str
    source_dir: str
    files: int
    events_new: int
    events_known: int
    skipped_lines: int


@event_type("analysis.failed", Kind.FACT)
class AnalysisFailed(Payload):
    """An analysis that will not produce a result. Its request is closed."""

    request_id: str
    analyzer: str
    error: str
