"""Wires store, state, deciders, analyses and surfaces, and runs the daemon."""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from threadline import versioned
from threadline.adapters import user
from threadline.adapters.claude_code import importer, transcripts
from threadline.adapters.claude_code.normalize import Context, normalize
from threadline.config import VERSION, Paths, RuntimeSettings
from threadline.contracts.envelope import Channel, Event, Source, Stored
from threadline.contracts.facts.system import ClockTicked, DaemonStarted, ImportCompleted
from threadline.contracts.identity import derived_id, runtime_key, tick_key
from threadline.contracts.views import TodayView
from threadline.deciders.analysis_requests import AnalysisRequests
from threadline.deciders.block_planner import BlockPlanner
from threadline.deciders.captures import CaptureReconciler, CaptureRequests
from threadline.deciders.day_condition import DayCondition
from threadline.deciders.day_rules import Bank, BlockClock, Carryover, ReflectionScheduler
from threadline.deciders.engagement import EngagementReconciler
from threadline.deciders.forecaster import Forecaster
from threadline.deciders.gate import InterruptGate
from threadline.deciders.opportunity import OpportunityReconciler, OpportunityRequests
from threadline.deciders.personal import ProfileProposer, QuestionRequests
from threadline.deciders.prompt_policy import PromptPolicy, SessionTexts
from threadline.deciders.reconciler import Reconciler
from threadline.deciders.replanner import Replanner
from threadline.deciders.rules import DayRules
from threadline.deciders.turns import TurnReconciler, TurnRequests
from threadline.domain.time import minute_floor, workday
from threadline.llm.client import ClaudeClient
from threadline.llm.projects import discover
from threadline.llm.runner import Runner
from threadline.log import spool
from threadline.log.sqlite import SqliteContentStore, SqliteEventStore, SqliteOutputCache
from threadline.log.store import ContentStore, EventStore
from threadline.runtime.jobs import InlineJobs, Jobs
from threadline.runtime.reactor import Reactor
from threadline.runtime.recovery import rebuild
from threadline.runtime.registry import Registry
from threadline.surfaces import session, views

log = logging.getLogger(__name__)
RUNTIME = Source(component="runtime", version=VERSION, channel=Channel.INTERNAL)
UI_PORT = 47821


def session_texts() -> SessionTexts:
    s = versioned.session_sections("growth_mode", "v1")
    return SessionTexts(
        growth_on=s["on"],
        growth_continue=s["continue"],
        growth_reveal=s["reveal"],
        growth_off=s["off"],
        version="growth_mode@v1",
    )


def build_registry(settings: RuntimeSettings) -> Registry:
    rules = DayRules(tz=getattr(settings.tz, "key", "UTC"), boundary_hour=settings.day_boundary_hour)
    bank = Bank(
        block=versioned.ids("block"),
        batch=("block.resume.v1",),
        daily=versioned.ids("daily"),
    )
    return Registry(
        [
            DayCondition(rules),
            AnalysisRequests(),
            Reconciler(),
            TurnRequests(),
            TurnReconciler(),
            OpportunityRequests(),
            OpportunityReconciler(),
            CaptureRequests(rules),
            CaptureReconciler(rules),
            Forecaster(rules),
            BlockPlanner(rules),
            InterruptGate(rules),  # before the replanner: its own decision folds before the forecast it triggers
            Replanner(rules),
            EngagementReconciler(rules),
            PromptPolicy(session_texts()),
            BlockClock(rules),
            ReflectionScheduler(bank),
            Carryover(),
            QuestionRequests(),
            ProfileProposer(),
        ]
    )


class Service:
    """Everything the surfaces may ask of the daemon."""

    def __init__(
        self,
        paths: Paths,
        reactor: Reactor,
        store: EventStore,
        content: ContentStore,
        client: ClaudeClient | None = None,
    ) -> None:
        self.paths = paths
        self.reactor = reactor
        self.store = store
        self.content = content
        self.client = client or ClaudeClient(paths.home)
        self.ctx = Context(store=store, content=content, settings=reactor.settings)
        self.listeners: list[Callable[[int], None]] = []
        reactor.after_commit.append(self._after_commit)

    def _clock(self) -> datetime:
        return self.reactor._clock()

    def workday(self) -> Any:
        s = self.reactor.settings
        return workday(self._clock(), s.tz, s.day_boundary_hour)

    def _after_commit(self, out: Sequence[Stored]) -> None:
        self.write_status()
        for fn in list(self.listeners):
            fn(self.reactor.state.last_seq)

    def write_status(self) -> None:
        text = session.status_line(self.reactor.state, self.workday(), self._clock())
        try:
            session.write_status(self.paths.status / "line.txt", text)
        except OSError:
            log.warning("could not write the status file")

    # --- hooks ---------------------------------------------------------------
    def handle_hook(self, harness: str, body: dict[str, Any], channel: Channel = Channel.LIVE) -> dict[str, Any] | None:
        if harness not in ("claude-code", "codex"):
            return None
        events = normalize(body, self.ctx, channel)
        out = self.reactor.ingest(events)
        if not out and events:
            # A retry of an observation already logged gets the reply already decided.
            out = self._decided_for(events)
        return session.hook_reply(out)

    def _decided_for(self, events: list[Event]) -> list[Stored]:
        found = self.store.find(id=events[0].id) or self.store.find(source_key=events[0].source_key)
        if found is None:
            return []
        key = f"decision:prompt_policy:{found.id}:0"
        decision = self.store.find(source_key=key)
        return [decision] if decision else []

    def drain_spool(self) -> tuple[int, int]:
        return spool.drain(
            self.paths.spool,
            lambda body: self.handle_hook(str(body.get("harness") or "claude-code"), body, Channel.SPOOL),
        )

    # --- your inputs -------------------------------------------------------------
    def act(self, action: dict[str, Any], via: str = "ui") -> list[Stored]:
        return self.reactor.ingest([user.to_event(action, self.reactor.settings, via=via, now=self._clock())])

    def today(self) -> TodayView:
        state = self.reactor.state
        wd = self.workday()
        return views.today(
            state,
            wd,
            self._clock(),
            llm_configured=self.client.available(),
            status_line=session.status_line(state, wd, self._clock()),
        )

    def review(self, days: int = 7) -> Any:
        return views.review(self.reactor.state, self.workday(), max(1, min(92, days)))

    # --- system facts ----------------------------------------------------------
    def _fact(self, payload: Any, key: str, at: datetime | None = None) -> Event:
        at = at or self._clock()
        s = self.reactor.settings
        return Event.of(
            payload,
            id=derived_id(key),
            source_key=key,
            occurred_at=at,
            day=workday(at, s.tz, s.day_boundary_hour),
            source=RUNTIME,
        )

    def tick(self, now: datetime | None = None) -> None:
        minute = minute_floor(now or self._clock())
        self.reactor.step(self._fact(ClockTicked(minute=minute), tick_key(minute), minute))

    def started(self, replayed: int, spooled: int) -> None:
        payload = DaemonStarted(version=VERSION, pid=os.getpid(), replayed_events=replayed, spooled_files=spooled)
        self.reactor.step(self._fact(payload, runtime_key("daemon_started", uuid.uuid7())))

    # --- import ----------------------------------------------------------------
    def import_claude_code(self, source_dir: str) -> Iterator[importer.FileResult]:
        root = Path(source_dir).expanduser()
        files = transcripts.session_files(root)
        new = known = skipped = 0
        for result in importer.import_files(files, self.reactor, self.store, self.content):
            new, known, skipped = new + result.new, known + result.known, skipped + result.skipped_lines
            yield result
        payload = ImportCompleted(
            importer="claude_code.importer",
            source_dir=str(root),
            files=len(files),
            events_new=new,
            events_known=known,
            skipped_lines=skipped,
        )
        self.reactor.step(self._fact(payload, runtime_key("import_completed", uuid.uuid7())))

    def health(self) -> dict[str, Any]:
        st = self.reactor.state
        return {
            "ok": True,
            "pid": os.getpid(),
            "version": VERSION,
            "last_seq": st.last_seq,
            "now": st.now.isoformat() if st.now else None,
            "sessions": len(st.sessions),
            "threads": len(st.threads),
            "spooled": len(spool.pending(self.paths.spool)),
            "pending_analyses": len(st.evidence.pending()),
            "llm": self.client.available(),
        }


@contextmanager
def open_writer(
    paths: Paths, settings: RuntimeSettings | None = None, registry: Registry | None = None, *, inline_jobs: bool = True
) -> Iterator[Service]:
    """Open the log as its single writer. Raises WriterBusy if the daemon has it."""
    from threadline.runtime.locking import writer_lock

    paths.ensure()
    settings = settings or RuntimeSettings()
    with writer_lock(paths.lock):
        store = SqliteEventStore(paths.db)
        content = SqliteContentStore(store)
        for f in paths.db.parent.glob(paths.db.name + "*"):
            f.chmod(0o600)
        reactor = Reactor(store, registry=registry or build_registry(settings), settings=settings, state=rebuild(store))
        service = Service(paths, reactor, store, content)
        runner = Runner(service.client, content, SqliteOutputCache(store), settings, projects=discover)
        service.jobs = (InlineJobs if inline_jobs else Jobs)(reactor, runner)  # type: ignore[attr-defined]
        reactor.after_commit.insert(0, service.jobs.on_commit)  # type: ignore[attr-defined]
        yield service


async def _every(seconds: float, fn: Any, *, align_to_minute: bool = False) -> None:
    while True:
        if align_to_minute:
            now = datetime.now(UTC)
            await asyncio.sleep(60 - now.second - now.microsecond / 1e6 + 0.05)
        else:
            await asyncio.sleep(seconds)
        try:
            fn()
        except Exception:
            log.exception("periodic task failed")


def ui_token(paths: Paths) -> str:
    path = paths.run / "ui-token"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, secrets.token_urlsafe(32).encode())
        os.close(fd)
    return path.read_text().strip()


async def serve(paths: Paths, settings: RuntimeSettings | None = None, *, ui_port: int | None = UI_PORT) -> None:
    import uvicorn

    from threadline.surfaces.hook_api import create_app
    from threadline.surfaces.ui_api import create_ui_app, remote_from

    if len(str(paths.socket).encode()) > 100:  # macOS limits Unix socket paths to 104 bytes
        raise RuntimeError(f"socket path too long for a Unix socket: {paths.socket}; set a shorter THREADLINE_HOME")
    with open_writer(paths, settings, inline_jobs=False) as service:
        replayed = service.reactor.state.last_seq
        done, _bad = service.drain_spool()
        service.started(replayed, done)
        service.jobs.resume()  # type: ignore[attr-defined]
        service.write_status()
        if os.environ.get("THREADLINE_PUSH", "on") != "off":
            from threadline.surfaces.push import Pusher

            service.reactor.after_commit.append(Pusher(paths.run / "push.log"))
        paths.socket.unlink(missing_ok=True)
        servers = [
            uvicorn.Server(
                uvicorn.Config(create_app(service), uds=str(paths.socket), log_level="warning", lifespan="off")
            )
        ]
        if ui_port:
            ui = create_ui_app(service, token=ui_token(paths), port=ui_port, remote=remote_from(paths.phone))
            servers.append(
                uvicorn.Server(uvicorn.Config(ui, host="127.0.0.1", port=ui_port, log_level="warning", lifespan="off"))
            )
        tasks = [
            asyncio.create_task(_every(60, service.tick, align_to_minute=True)),
            asyncio.create_task(_every(30, service.drain_spool)),
            asyncio.create_task(_every(600, service.jobs.resume)),  # type: ignore[attr-defined]
        ]
        runs = [asyncio.create_task(s.serve()) for s in servers]
        try:
            await asyncio.wait(runs, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for s in servers:
                s.should_exit = True
            await asyncio.gather(*runs, return_exceptions=True)
            for t in tasks:
                t.cancel()
            paths.socket.unlink(missing_ok=True)
