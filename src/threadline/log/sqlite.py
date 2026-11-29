"""The only module that touches SQLite.

One writer per database, enforced by the runtime's lock. Readers open their own
read-only engine, so they never block the writer (WAL mode).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from compression import zstd
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, func, insert, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from threadline.contracts.envelope import Arrival, Event, Stored
from threadline.log import tables
from threadline.log.store import DuplicateConflict

_COLUMNS = (tables.events.c.seq, tables.events.c.recorded_at, tables.events.c.arrival, tables.events.c.body)


def _engine(path: Path, *, readonly: bool) -> Engine:
    if readonly:
        url = f"sqlite:///file:{path}?mode=ro&uri=true"
    else:
        url = f"sqlite:///{path}"
    engine = create_engine(url, connect_args={"timeout": 5})

    @event.listens_for(engine, "connect")
    def _connect(dbapi_conn: Any, _record: Any) -> None:
        dbapi_conn.isolation_level = None  # SQLAlchemy emits BEGIN itself, below
        cur = dbapi_conn.cursor()
        if not readonly:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=FULL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    @event.listens_for(engine, "begin")
    def _begin(conn: Connection) -> None:
        conn.exec_driver_sql("BEGIN" if readonly else "BEGIN IMMEDIATE")

    return engine


def _to_stored(row: Any) -> Stored:
    return Stored(
        seq=row.seq,
        recorded_at=datetime.fromisoformat(row.recorded_at),
        arrival=Arrival(row.arrival),
        event=Event.model_validate_json(row.body),
    )


class _SqliteTx:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def append(self, event: Event, recorded_at: datetime, arrival: Arrival) -> tuple[Stored, bool]:
        # Look up first: an ignored INSERT would still consume a sequence number.
        # Safe because there is one writer, and this runs inside its transaction.
        by_id = _find(self._conn, id=event.id)
        by_key = _find(self._conn, source_key=event.source_key)
        if by_id is not None or by_key is not None:
            if by_id is not None and by_key is not None and by_id.seq != by_key.seq:
                raise DuplicateConflict(f"event {event.id} and source key {event.source_key} name different events")
            if by_id is not None and by_id.event.source_key != event.source_key:
                raise DuplicateConflict(f"event {event.id} is logged under source key {by_id.event.source_key}")
            existing = by_id or by_key
            assert existing is not None
            return existing, False
        result = self._conn.execute(
            insert(tables.events).values(
                id=str(event.id),
                source_key=event.source_key,
                kind=event.kind.value,
                type=event.type,
                occurred_at=event.occurred_at.astimezone(UTC).isoformat(),
                recorded_at=recorded_at.astimezone(UTC).isoformat(),
                arrival=arrival.value,
                day=event.day.isoformat(),
                thread_id=event.thread_id,
                session_id=event.session_id,
                body=event.model_dump_json(),
            )
        )
        seq = result.inserted_primary_key[0] if result.inserted_primary_key else None
        if seq is None:
            seq = self._conn.execute(select(func.last_insert_rowid())).scalar_one()
        return Stored(seq=seq, recorded_at=recorded_at, arrival=arrival, event=event), True

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None:
        return _find(self._conn, id=id, source_key=source_key)


def _find(conn: Connection, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None:
    t = tables.events
    if id is not None:
        row = conn.execute(select(*_COLUMNS).where(t.c.id == str(id))).first()
        if row is not None:
            return _to_stored(row)
    if source_key is not None:
        row = conn.execute(select(*_COLUMNS).where(t.c.source_key == source_key)).first()
        if row is not None:
            return _to_stored(row)
    return None


class SqliteEventStore:
    def __init__(self, path: Path, *, readonly: bool = False) -> None:
        self.path = path
        self.readonly = readonly
        if not readonly:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = _engine(path, readonly=readonly)
        if not readonly:
            self._create()

    def _create(self) -> None:
        with self.engine.begin() as conn:
            tables.metadata.create_all(conn)
            for ddl in tables.TRIGGERS:
                conn.exec_driver_sql(ddl)
            version = conn.execute(select(tables.meta.c.value).where(tables.meta.c.key == "schema_version")).scalar()
            if version is None:
                conn.execute(insert(tables.meta).values(key="schema_version", value=str(tables.SCHEMA_VERSION)))
            elif int(version) != tables.SCHEMA_VERSION:
                raise RuntimeError(f"database schema v{version}, this build expects v{tables.SCHEMA_VERSION}")

    @contextmanager
    def transaction(self) -> Iterator[_SqliteTx]:
        if self.readonly:
            raise RuntimeError("read-only store")
        with self.engine.begin() as conn:
            yield _SqliteTx(conn)

    def read(self, after_seq: int = 0) -> Iterator[Stored]:
        t = tables.events
        with self.engine.connect() as conn:
            rows = conn.execute(select(*_COLUMNS).where(t.c.seq > after_seq).order_by(t.c.seq))
            for row in rows:
                yield _to_stored(row)

    def find(self, *, id: UUID | None = None, source_key: str | None = None) -> Stored | None:
        with self.engine.connect() as conn:
            return _find(conn, id=id, source_key=source_key)

    def with_key_prefix(self, prefix: str) -> list[Stored]:
        t = tables.events
        upper = prefix[:-1] + chr(ord(prefix[-1]) + 1)
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(*_COLUMNS).where(t.c.source_key >= prefix, t.c.source_key < upper).order_by(t.c.seq)
            )
            return [_to_stored(r) for r in rows]

    def last_seq(self) -> int:
        with self.engine.connect() as conn:
            return conn.execute(select(func.coalesce(func.max(tables.events.c.seq), 0))).scalar_one()

    def count(self) -> int:
        with self.engine.connect() as conn:
            return conn.execute(select(func.count()).select_from(tables.events)).scalar_one()


class SqliteContentStore:
    """Content by SHA-256 of the raw bytes, compressed with zstd."""

    def __init__(self, events: SqliteEventStore) -> None:
        self.engine = events.engine
        self.readonly = events.readonly

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        stmt = (
            sqlite_insert(tables.content)
            .values(
                hash=digest,
                size=len(data),
                codec="zstd",
                data=zstd.compress(data),
                stored_at=datetime.now(UTC).isoformat(),
            )
            .on_conflict_do_nothing()
        )
        with self.engine.begin() as conn:
            conn.execute(stmt)
        return digest

    def get(self, digest: str) -> bytes | None:
        t = tables.content
        with self.engine.connect() as conn:
            row = conn.execute(select(t.c.codec, t.c.data).where(t.c.hash == digest)).first()
        if row is None:
            return None
        return zstd.decompress(row.data) if row.codec == "zstd" else bytes(row.data)


class SqliteOutputCache:
    def __init__(self, events: SqliteEventStore) -> None:
        self.engine = events.engine

    def get(self, request_hash: str) -> tuple[str, str] | None:
        t = tables.llm_outputs
        with self.engine.connect() as conn:
            row = conn.execute(select(t.c.output_hash, t.c.model_used).where(t.c.request_hash == request_hash)).first()
        return (row.output_hash, row.model_used) if row else None

    def put(self, request_hash: str, output_hash: str, model_used: str) -> None:
        stmt = (
            sqlite_insert(tables.llm_outputs)
            .values(
                request_hash=request_hash,
                output_hash=output_hash,
                model_used=model_used,
                stored_at=datetime.now(UTC).isoformat(),
            )
            .on_conflict_do_nothing()
        )
        with self.engine.begin() as conn:
            conn.execute(stmt)
