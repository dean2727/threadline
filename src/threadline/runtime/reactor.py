"""The single writer.

One step: append the event, fold it into a candidate state, run the deciders it
wakes against that candidate, append their decisions, all in one transaction.
The state in memory is replaced only after the transaction commits, so a failed
step changes neither the log nor memory.
"""

from __future__ import annotations

import hashlib
import logging
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime

from threadline.config import RuntimeSettings
from threadline.contracts.envelope import Arrival, Channel, Event, PolicyRef, Source, Stored
from threadline.contracts.facts.system import DeciderFailed
from threadline.contracts.identity import decision_key, derived_id, runtime_key
from threadline.deciders.base import Decider
from threadline.domain.time import workday
from threadline.log.store import EventStore
from threadline.projections.state import State, fold
from threadline.runtime.registry import Registry

log = logging.getLogger(__name__)

AfterCommit = Callable[[Sequence[Stored]], None]


def classify(ev: Event, recorded_at: datetime, settings: RuntimeSettings) -> Arrival:
    if ev.source.channel is Channel.IMPORT:
        return Arrival.HISTORICAL
    today = workday(recorded_at, settings.tz, settings.day_boundary_hour)
    if ev.day < today:
        return Arrival.HISTORICAL
    if ev.source.channel is Channel.SPOOL or recorded_at - ev.occurred_at > settings.late_after:
        return Arrival.LATE
    return Arrival.LIVE


class Reactor:
    def __init__(
        self,
        store: EventStore,
        *,
        registry: Registry | None = None,
        settings: RuntimeSettings | None = None,
        clock: Callable[[], datetime] | None = None,
        state: State | None = None,
        after_commit: Sequence[AfterCommit] = (),
    ) -> None:
        self.store = store
        self.registry = registry or Registry()
        self.settings = settings or RuntimeSettings()
        self._clock = clock or (lambda: datetime.now(UTC))
        self.state = state or State()
        self.after_commit = list(after_commit)

    def step(self, event: Event) -> list[Stored]:
        return self.ingest([event])

    def ingest(self, events: Iterable[Event]) -> list[Stored]:
        """Run each event as a root of the same transaction. All or nothing."""
        state, out = self.state, []
        with self.store.transaction() as tx:
            for root in events:
                pending = deque([root])
                while pending:
                    ev = pending.popleft()
                    recorded = self._now(state)
                    stored, is_new = tx.append(ev, recorded, classify(ev, recorded, self.settings))
                    if not is_new:
                        continue  # one occurrence, one event: a duplicate adds nothing
                    state = fold(state, stored)
                    out.append(stored)
                    for decider in self.registry.deciders_for(stored):
                        pending.extend(self._run(decider, state, stored))
        self.state = state  # reached only if the commit succeeded
        for callback in self.after_commit:
            try:
                callback(out)
            except Exception:
                log.exception("after-commit callback failed")
        return out

    def _now(self, state: State) -> datetime:
        now = self._clock()
        return now if state.now is None or now > state.now else state.now

    def _run(self, decider: Decider, state: State, trigger: Stored) -> list[Event]:
        common = {
            "occurred_at": trigger.recorded_at,
            "day": workday(trigger.recorded_at, self.settings.tz, self.settings.day_boundary_hour),
            "thread_id": trigger.event.thread_id,
            "session_id": trigger.event.session_id,
            "caused_by": (trigger.id,),
        }
        try:
            settings = decider.settings()
            payloads = list(decider.decide(state, trigger, settings))
            policy = PolicyRef(
                decider=decider.name,
                version=decider.version,
                settings_hash=hashlib.sha256(settings.model_dump_json().encode()).hexdigest()[:16],
            )
            source = Source(component=f"decider.{decider.name}", version=decider.version, channel=Channel.INTERNAL)
            return [
                Event.of(
                    p,
                    id=derived_id("decision", decider.name, trigger.id, i),
                    source_key=decision_key(decider.name, trigger.id, i),
                    source=source,
                    policy=policy,
                    **common,
                )
                for i, p in enumerate(payloads)
            ]
        except Exception as exc:  # a failing rule never blocks capture
            log.exception("decider %s failed on %s", decider.name, trigger.type)
            return [
                Event.of(
                    DeciderFailed(
                        decider=decider.name, version=decider.version, trigger_id=trigger.id, error=repr(exc)
                    ),
                    id=derived_id("decider.failed", decider.name, trigger.id),
                    source_key=runtime_key("decider_failed", f"{decider.name}:{trigger.id}"),
                    source=Source(component="runtime.reactor", version="1", channel=Channel.INTERNAL),
                    **common,
                )
            ]
