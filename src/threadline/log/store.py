"""Store interfaces. Everything outside ``threadline.log`` depends on these only."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from threadline.contracts.envelope import Arrival, Event, Stored


class DuplicateConflict(Exception):
    """An event's ID is in the log under a different source identity, or the
    reverse. That is a producer bug, never a retry."""


class Tx(Protocol):
    def append(self, event: Event, recorded_at: datetime, arrival: Arrival) -> tuple[Stored, bool]:
        """Append ``event``. If its ID or source identity is already in the log,
        return the stored event and ``False`` instead."""
        ...

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None: ...


class EventStore(Protocol):
    def transaction(self) -> AbstractContextManager[Tx]:
        """Commits on a clean exit, rolls back on any exception."""
        ...

    def read(self, after_seq: int = 0) -> Iterator[Stored]: ...

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None: ...

    def with_key_prefix(self, prefix: str) -> list[Stored]: ...

    def last_seq(self) -> int: ...


class ContentStore(Protocol):
    def put(self, data: bytes) -> str:
        """Store ``data`` by content hash and return the hash. Idempotent."""
        ...

    def get(self, digest: str) -> bytes | None: ...
