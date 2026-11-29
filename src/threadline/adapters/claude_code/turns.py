"""Turn identity: which stop of a prompt an observation is.

A prompt can stop more than once (a stop hook can make the agent continue).
The live hook numbers stops in arrival order. The importer has to agree with
those numbers, including when the live path missed a stop during an outage.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

TOLERANCE = timedelta(seconds=30)


def next_index(existing: Sequence[tuple[int, datetime]]) -> int:
    return max((i for i, _ in existing), default=-1) + 1


def match_live(
    at: datetime, existing_imported: Sequence[tuple[int, datetime]], tolerance: timedelta = TOLERANCE
) -> int | None:
    """A live stop that an import already recorded keeps the imported index."""
    best: tuple[timedelta, int] | None = None
    for index, t in existing_imported:
        dt = abs(t - at)
        if dt <= tolerance and (best is None or dt < best[0]):
            best = (dt, index)
    return None if best is None else best[1]


def align(
    stops: Sequence[datetime],
    existing: Sequence[tuple[int, datetime]],
    tolerance: timedelta = TOLERANCE,
) -> list[int]:
    """Assign an index to each transcript stop, in the given order.

    Equal counts match by order, which is exact. Otherwise each stop is matched
    to the nearest unmatched existing stop within ``tolerance``, keeping order,
    and unmatched stops get fresh indices.
    """
    known = sorted(existing, key=lambda e: e[1])
    order = sorted(range(len(stops)), key=lambda i: stops[i])
    result = [0] * len(stops)
    if len(known) == len(stops):
        for rank, i in enumerate(order):
            result[i] = known[rank][0]
        return result
    fresh = next_index(existing)
    j = 0
    for i in order:
        t = stops[i]
        best: tuple[timedelta, int] | None = None
        for k in range(j, len(known)):
            dt = abs(known[k][1] - t)
            if dt <= tolerance and (best is None or dt < best[0]):
                best = (dt, k)
            if known[k][1] - t > tolerance:
                break
        if best is None:
            result[i] = fresh
            fresh += 1
        else:
            result[i] = known[best[1]][0]
            j = best[1] + 1
    return result
