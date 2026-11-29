"""An in-memory store with the same transaction semantics, for tests and replays."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from threadline.contracts.envelope import Arrival, Event, Stored
from threadline.log.store import DuplicateConflict


class _MemoryTx:
    def __init__(self, store: MemoryEventStore) -> None:
        self._store = store

    def append(self, event: Event, recorded_at: datetime, arrival: Arrival) -> tuple[Stored, bool]:
        s = self._store
        by_id, by_key = s._by_id.get(event.id), s._by_key.get(event.source_key)
        if by_id is not None or by_key is not None:
            if by_id is not None and by_key is not None and by_id is not by_key:
                raise DuplicateConflict(f"event {event.id} and source key {event.source_key} name different events")
            if by_id is not None and by_id.event.source_key != event.source_key:
                raise DuplicateConflict(f"event {event.id} is logged under source key {by_id.event.source_key}")
            existing = by_id or by_key
            assert existing is not None
            return existing, False
        stored = Stored(seq=len(s._events) + 1, recorded_at=recorded_at, arrival=arrival, event=event)
        s._events.append(stored)
        s._by_id[event.id] = stored
        s._by_key[event.source_key] = stored
        return stored, True

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None:
        return self._store.find(id=id, source_key=source_key)


class MemoryEventStore:
    def __init__(self) -> None:
        self._events: list[Stored] = []
        self._by_id: dict[UUID, Stored] = {}
        self._by_key: dict[str, Stored] = {}

    @contextmanager
    def transaction(self) -> Iterator[_MemoryTx]:
        mark = len(self._events)
        try:
            yield _MemoryTx(self)
        except BaseException:
            for stored in self._events[mark:]:
                del self._by_id[stored.event.id]
                del self._by_key[stored.event.source_key]
            del self._events[mark:]
            raise

    def read(self, after_seq: int = 0) -> Iterator[Stored]:
        yield from self._events[after_seq:]

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None:
        if id is not None and id in self._by_id:
            return self._by_id[id]
        if source_key is not None:
            return self._by_key.get(source_key)
        return None

    def with_key_prefix(self, prefix: str) -> list[Stored]:
        return [s for s in self._events if s.event.source_key.startswith(prefix)]

    def last_seq(self) -> int:
        return len(self._events)

    def count(self) -> int:
        return len(self._events)


class MemoryContentStore:
    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        self._data.setdefault(digest, data)
        return digest

    def get(self, digest: str) -> bytes | None:
        return self._data.get(digest)


class MemoryOutputCache:
    def __init__(self) -> None:
        self._d: dict[str, tuple[str, str]] = {}

    def get(self, request_hash: str) -> tuple[str, str] | None:
        return self._d.get(request_hash)

    def put(self, request_hash: str, output_hash: str, model_used: str) -> None:
        self._d.setdefault(request_hash, (output_hash, model_used))
