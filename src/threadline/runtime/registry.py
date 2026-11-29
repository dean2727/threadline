"""Which deciders an event wakes, by type and arrival class.

Historical events wake nothing. Late events wake only deciders that reason
about the present, never those that act in the moment.
"""

from __future__ import annotations

from collections.abc import Sequence

from threadline.contracts.envelope import Arrival, Stored
from threadline.deciders.base import Decider


class Registry:
    def __init__(self, deciders: Sequence[Decider] = ()) -> None:
        names = [d.name for d in deciders]
        if len(names) != len(set(names)):
            raise ValueError("decider names must be unique")
        self.deciders = tuple(deciders)

    def deciders_for(self, stored: Stored) -> tuple[Decider, ...]:
        if stored.arrival is Arrival.HISTORICAL:
            return ()
        return tuple(
            d
            for d in self.deciders
            if stored.type in d.triggers and (stored.arrival is Arrival.LIVE or d.reacts_to_late)
        )
