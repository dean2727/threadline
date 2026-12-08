"""The daemon end to end: shim -> Unix socket -> log, spool recovery, restart."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

import httpx
import pytest

from tests.conftest import make_repo
from tests.shim.test_shim import run_shim
from threadline.config import Paths
from threadline.log.sqlite import SqliteEventStore
from threadline.runtime.app import serve


class Daemon:
    def __init__(self, home: Path) -> None:
        self.paths = Paths(home)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.task: asyncio.Task | None = None

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.task = self.loop.create_task(serve(self.paths, ui_port=None))
        try:
            self.loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass

    def __enter__(self) -> Daemon:
        self.thread.start()
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.paths.socket.exists() and self.health():
                return self
            time.sleep(0.05)
        raise RuntimeError("daemon did not start")

    def health(self) -> dict | None:
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=str(self.paths.socket)), base_url="http://t") as c:
                return c.get("/v1/health").json()
        except httpx.HTTPError:
            return None

    def __exit__(self, *exc) -> None:
        self.loop.call_soon_threadsafe(self.task.cancel)
        self.thread.join(timeout=10)


@pytest.fixture
def home():
    # pytest's temp folders exceed the Unix socket path limit on macOS.
    import shutil
    import tempfile

    d = Path(tempfile.mkdtemp(prefix="tl-", dir="/tmp"))
    yield d / "h"
    shutil.rmtree(d, ignore_errors=True)


def _types(home: Path) -> list[str]:
    return [s.type for s in SqliteEventStore(home / "threadline.db", readonly=True).read()]


def test_prompt_through_the_shim_lands_in_the_log(home, tmp_path):
    repo = make_repo(tmp_path, "a")
    with Daemon(home):
        payload = {
            "hook_event_name": "UserPromptSubmit",
            "session_id": "s",
            "prompt_id": "p1",
            "prompt": "hi",
            "cwd": str(repo),
        }
        t = time.perf_counter()
        r = run_shim(home, payload)
        elapsed = time.perf_counter() - t
        assert r.returncode == 0 and r.stdout == b""
        assert not list((home / "spool").glob("*.json"))
    assert "agent.prompt_submitted" in _types(home)
    assert elapsed < 1.0


def test_events_spooled_while_down_arrive_once_after_restart(home, tmp_path):
    repo = make_repo(tmp_path, "a")
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "s",
        "prompt_id": "p1",
        "prompt": "hi",
        "cwd": str(repo),
    }
    run_shim(home, payload)
    run_shim(home, payload)  # the same prompt observed twice
    assert len(list((home / "spool").glob("*.json"))) == 2
    with Daemon(home) as d:
        assert d.health()["spooled"] == 0
    with Daemon(home):
        pass  # a restart replays the log and adds nothing
    types = _types(home)
    assert types.count("agent.prompt_submitted") == 1
    assert types.count("daemon.started") == 2


def test_a_second_writer_is_refused(home):
    from threadline.runtime.app import open_writer
    from threadline.runtime.locking import WriterBusy

    with Daemon(home), pytest.raises(WriterBusy), open_writer(Paths(home)):
        pass
