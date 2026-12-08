"""Shared fixtures: temp git repos, hook bodies, transcripts, a settable clock."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from threadline.adapters.claude_code.normalize import Context, normalize
from threadline.config import RuntimeSettings
from threadline.contracts.envelope import Channel, Kind, Payload
from threadline.contracts.registry import event_type
from threadline.log.memory import MemoryContentStore, MemoryEventStore
from threadline.runtime.app import Service
from threadline.runtime.reactor import Reactor
from threadline.runtime.registry import Registry

# Tests never reach the real Claude Code on this machine (daemons they start inherit this).
os.environ["THREADLINE_CLAUDE_CODE"] = "off"

TZ = ZoneInfo("America/Chicago")
SETTINGS = RuntimeSettings(tz=TZ)
# 10:00 local on a Wednesday
T0 = datetime(2026, 11, 25, 16, 0, tzinfo=UTC)


@event_type("test.noted", Kind.DECISION)
class Noted(Payload):
    n: int


class Clock:
    def __init__(self, at: datetime = T0) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def advance(self, **kw: float) -> datetime:
        self.at += timedelta(**kw)
        return self.at


class NotingDecider:
    """Emits ``count`` decisions for every prompt it sees."""

    name = "noting"
    version = "1"
    triggers = frozenset({"agent.prompt_submitted"})

    def __init__(self, count: int = 2, reacts_to_late: bool = True) -> None:
        self.count = count
        self.reacts_to_late = reacts_to_late
        self.calls = 0

    def settings(self):
        return Noted(n=self.count)

    def decide(self, state, trigger, settings):
        self.calls += 1
        return [Noted(n=i) for i in range(self.count)]


def make_repo(root: Path, name: str, branch: str = "main") -> Path:
    repo = root / name
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text(f"ref: refs/heads/{branch}\n")
    return repo


def hook_body(
    event: str, *, at: datetime, cwd: Path, session: str = "s1", obs: uuid.UUID | None = None, **payload: Any
) -> dict[str, Any]:
    return {
        "observation_id": str(obs or uuid.uuid7()),
        "received_at": at.isoformat(),
        "harness": "claude-code",
        "config_dir": "/tmp/claude",
        "payload": {
            "hook_event_name": event,
            "session_id": session,
            "cwd": str(cwd),
            "transcript_path": "/tmp/t.jsonl",
            **payload,
        },
    }


def t_prompt(
    pid: str,
    at: datetime,
    cwd: Path,
    *,
    session: str = "s1",
    branch: str = "main",
    text: str = "hello",
    source: str = "typed",
) -> dict[str, Any]:
    return {
        "type": "user",
        "promptId": pid,
        "sessionId": session,
        "timestamp": at.isoformat().replace("+00:00", "Z"),
        "cwd": str(cwd),
        "gitBranch": branch,
        "promptSource": source,
        "isSidechain": False,
        "uuid": str(uuid.uuid4()),
        "message": {"role": "user", "content": text},
    }


def t_tool_result(pid: str, at: datetime, cwd: Path, *, session: str = "s1") -> dict[str, Any]:
    return {
        "type": "user",
        "promptId": pid,
        "sessionId": session,
        "timestamp": at.isoformat(),
        "cwd": str(cwd),
        "toolUseResult": {"ok": True},
        "isSidechain": False,
        "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]},
    }


def t_stop(at: datetime, cwd: Path, *, session: str = "s1", branch: str = "main") -> dict[str, Any]:
    return {
        "type": "system",
        "subtype": "stop_hook_summary",
        "sessionId": session,
        "timestamp": at.isoformat(),
        "cwd": str(cwd),
        "gitBranch": branch,
        "isSidechain": False,
        "hookCount": 1,
    }


def write_transcript(projects: Path, project: str, session: str, entries: list[dict[str, Any]]) -> Path:
    d = projects / project
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{session}.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries))
    return path


class FakeClient:
    """Stands in for Claude. ``responses`` maps an output model to a function of the request."""

    def __init__(self, responses: dict | None = None, available: bool = True) -> None:
        self.responses = responses or {}
        self._available = available
        self.calls: list = []

    def model_for(self, role: str) -> str:
        return "fake-model"

    def available(self) -> bool:
        return self._available

    def complete(self, req, output):
        from threadline.contracts.interpretations import PlannerOutput, TurnOutput
        from threadline.llm.client import Completion

        self.calls.append((output.__name__, req))
        if output is PlannerOutput and output not in self.responses:
            out = PlannerOutput(intentions=())  # a test that doesn't script the planner: it found nothing
        elif output is TurnOutput and output not in self.responses:
            # A test that doesn't script turn readings: nothing needed.
            out = TurnOutput(
                needs="nothing",
                ask="",
                minutes=0,
                effort="low",
                urgency="low",
                agent_waiting=False,
                summary="",
                value="none",
            )
        elif output not in self.responses:
            from threadline.llm.client import NotConfigured

            raise NotConfigured("not scripted: the rules stand in")  # opportunity and engagement fall back
        else:
            out = self.responses[output](req)
        return Completion(
            output=out,
            raw=out.model_dump_json(),
            model_used="fake-model",
            input_tokens=1,
            output_tokens=1,
            latency_ms=1,
        )


class World:
    """An in-memory daemon: store, reactor and service, with a settable clock.

    ``full=True`` wires the slice 1 deciders and runs analyses inline."""

    def __init__(
        self, tmp: Path, deciders: tuple = (), *, full: bool = False, client: FakeClient | None = None, store=None
    ) -> None:
        from threadline.config import Paths
        from threadline.llm.runner import Runner
        from threadline.log.memory import MemoryOutputCache
        from threadline.runtime.app import build_registry
        from threadline.runtime.jobs import InlineJobs
        from threadline.runtime.recovery import rebuild

        self.clock = Clock()
        self.store = store if store is not None else MemoryEventStore()
        self.content = MemoryContentStore()
        registry = build_registry(SETTINGS) if full else Registry(deciders)
        self.reactor = Reactor(
            self.store, registry=registry, settings=SETTINGS, clock=self.clock, state=rebuild(self.store)
        )
        self.paths = Paths(tmp / "home")
        self.client = client or FakeClient(available=False)
        self.service = Service(self.paths, self.reactor, self.store, self.content, client=self.client)
        self.ctx = Context(store=self.store, content=self.content, settings=SETTINGS)
        self.jobs = InlineJobs(
            self.reactor, Runner(self.client, self.content, MemoryOutputCache(), SETTINGS, self.clock)
        )
        self.reactor.after_commit.insert(0, self.jobs.on_commit)

    def act(self, type_: str, **fields: Any) -> list:
        return self.service.act({"action_id": str(uuid.uuid7()), "type": type_, **fields})

    @property
    def state(self):
        return self.reactor.state

    def today(self):
        return self.service.today()

    def hook(self, body: dict[str, Any], channel: Channel = Channel.LIVE) -> list:
        return self.reactor.ingest(normalize(body, self.ctx, channel))

    def of_type(self, type_: str) -> list:
        return [s for s in self.store.read() if s.type == type_]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)
