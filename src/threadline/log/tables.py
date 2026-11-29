"""Table definitions for the event log and the content store."""

from __future__ import annotations

from sqlalchemy import Column, Integer, LargeBinary, MetaData, String, Table, Text

SCHEMA_VERSION = 1

metadata = MetaData()

events = Table(
    "events",
    metadata,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), nullable=False, unique=True),
    Column("source_key", Text, nullable=False, unique=True),
    Column("kind", String(16), nullable=False),
    Column("type", Text, nullable=False, index=True),
    Column("occurred_at", Text, nullable=False),
    Column("recorded_at", Text, nullable=False),
    Column("arrival", String(16), nullable=False),
    Column("day", String(10), nullable=False, index=True),
    Column("thread_id", Text),
    Column("session_id", Text),
    Column("body", Text, nullable=False),  # the whole Event as JSON
    sqlite_autoincrement=True,
)

content = Table(
    "content",
    metadata,
    Column("hash", String(64), primary_key=True),
    Column("size", Integer, nullable=False),
    Column("codec", String(8), nullable=False),
    Column("data", LargeBinary, nullable=False),
    Column("stored_at", Text, nullable=False),
)

# Request hash -> stored raw output, written before the interpretation is appended.
llm_outputs = Table(
    "llm_outputs",
    metadata,
    Column("request_hash", String(64), primary_key=True),
    Column("output_hash", String(64), nullable=False),
    Column("model_used", Text, nullable=False),
    Column("stored_at", Text, nullable=False),
)

meta = Table(
    "meta",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False),
)

# SQLite itself enforces append-only.
TRIGGERS = (
    """CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
       BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
       BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS content_no_update BEFORE UPDATE ON content
       BEGIN SELECT RAISE(ABORT, 'the content store is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS content_no_delete BEFORE DELETE ON content
       BEGIN SELECT RAISE(ABORT, 'the content store is append-only'); END""",
)
