"""Startup: rebuild state from the log.

Draining the spool happens in ``app.serve`` after the rebuild, so spooled
events go through the same step as live ones. From slice 1, startup also
resumes every ``analysis.requested`` decision that has no result yet.
"""

from __future__ import annotations

from threadline.log.store import EventStore
from threadline.projections.state import State, fold_all


def rebuild(store: EventStore) -> State:
    return fold_all(store.read())
