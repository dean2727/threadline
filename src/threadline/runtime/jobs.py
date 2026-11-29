"""Runs requested analyses. A request is a decision in the log, committed with
its trigger; this module only starts work the log has already asked for.

After each commit, new requests are started. At startup, and periodically,
every request without a result is started again (it may have been waiting for
credentials, or the daemon died mid-call).
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Sequence

from threadline.contracts.envelope import Stored
from threadline.llm.client import Retryable
from threadline.llm.runner import Runner
from threadline.runtime.reactor import Reactor

log = logging.getLogger(__name__)
REQUESTED = "analysis.requested"


class Jobs:
    """Async mode for the daemon: each analysis runs in a worker thread and its
    result comes back through the reactor on the event loop."""

    def __init__(self, reactor: Reactor, runner: Runner) -> None:
        self.reactor, self.runner = reactor, runner
        self.running: set[str] = set()
        self.waiting: set[str] = set()  # no credentials yet
        self.tasks: set[asyncio.Task] = set()

    def on_commit(self, out: Sequence[Stored]) -> None:
        for s in out:
            if s.type == REQUESTED:
                self.start(str(s.id))

    def resume(self) -> None:
        self.waiting.clear()
        for r in self.reactor.state.evidence.pending():
            self.start(r.request_id)

    def start(self, request_id: str) -> None:
        if request_id in self.running or request_id in self.waiting:
            return
        self.running.add(request_id)
        task = asyncio.get_running_loop().create_task(self._run(request_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _run(self, request_id: str) -> None:
        delay = 2.0
        try:
            for _attempt in range(5):
                req = self.reactor.state.evidence.requests.get(request_id)
                if req is None or req.status != "pending":
                    return
                try:
                    event = await asyncio.to_thread(self.runner.execute, req)
                except Retryable:
                    log.warning("analysis %s: retryable error, retrying in %ss", req.analyzer, delay)
                    await asyncio.sleep(delay)
                    delay *= 3
                    continue
                if event is None:
                    self.waiting.add(request_id)
                    return
                self.reactor.ingest([event])
                return
            log.error("analysis %s gave up after retries; it stays pending until the next resume", request_id)
        except Exception:
            log.exception("analysis %s failed", request_id)
        finally:
            self.running.discard(request_id)


class InlineJobs:
    """Synchronous mode for tests and the CLI: results are ingested right after
    the commit that requested them, in order."""

    def __init__(self, reactor: Reactor, runner: Runner) -> None:
        self.reactor, self.runner = reactor, runner
        self.queue: deque[str] = deque()
        self.draining = False
        self.paused = False

    def on_commit(self, out: Sequence[Stored]) -> None:
        self.queue.extend(str(s.id) for s in out if s.type == REQUESTED)
        if not self.paused:
            self.drain()

    def resume(self) -> None:
        self.queue.extend(r.request_id for r in self.reactor.state.evidence.pending())
        self.drain()

    def drain(self) -> None:
        if self.draining:
            return
        self.draining = True
        try:
            while self.queue:
                req = self.reactor.state.evidence.requests.get(self.queue.popleft())
                if req is None or req.status != "pending":
                    continue
                event = self.runner.execute(req)
                if event is not None:
                    self.reactor.ingest([event])
        finally:
            self.draining = False
