"""Keeps the daemon running and current with the code.

Runs ``threadline daemon`` as a child process and watches the source tree:

- Python, prompt, question or lock changes restart the daemon (state is
  rebuilt from the log in well under a second).
- UI source changes rebuild ``ui/dist`` first, then restart. If the build
  fails (a type error mid-edit), the last good build keeps being served.
- If the daemon exits on its own (a syntax error mid-edit, a crash), it is
  started again with a growing delay, and immediately on the next change.

Hooks never wait for any of this: while the daemon is restarting they save
events to the spool, and the daemon picks them up when it's back.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from watchfiles import Change, watch

log = logging.getLogger("threadline.supervise")
REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "src" / "threadline"
UI = REPO / "ui"
SERVER_SUFFIXES = (".py", ".md", ".toml", ".lock")
UI_SUFFIXES = (".ts", ".tsx", ".css", ".html", ".svg")


def _kind(path: str) -> str | None:
    if "/node_modules/" in path or "/dist/" in path or "/__pycache__/" in path or "/." in path:
        return None
    if path.startswith(str(SRC)) and path.endswith(SERVER_SUFFIXES):
        return "server"
    if path.startswith(str(UI)) and path.endswith(UI_SUFFIXES):
        return "ui"
    return None


def _relevant(change: Change, path: str) -> bool:
    return _kind(path) is not None


class Supervisor:
    def __init__(self, daemon_cmd: list[str]) -> None:
        self.cmd = daemon_cmd
        self.child: subprocess.Popen[bytes] | None = None
        self.failures = 0
        self.next_start = 0.0

    def start(self) -> None:
        log.info("starting daemon")
        self.child = subprocess.Popen(self.cmd)
        self.started_at = time.monotonic()

    def stop(self) -> None:
        if self.child is None or self.child.poll() is not None:
            return
        self.child.send_signal(signal.SIGTERM)
        try:
            self.child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            log.warning("daemon did not stop in 10s; killing it")
            self.child.kill()
            self.child.wait()

    def restart(self, reason: str) -> None:
        log.info("restarting daemon: %s", reason)
        self.stop()
        self.failures = 0
        self.start()

    def check(self) -> None:
        """Bring a daemon that exited back, backing off if it keeps failing."""
        if self.child is None or self.child.poll() is None:
            return
        now = time.monotonic()
        if self.next_start == 0.0:
            ran = now - getattr(self, "started_at", now)
            self.failures = self.failures + 1 if ran < 30 else 1
            delay = min(60.0, 2.0 ** min(self.failures, 6))
            log.warning("daemon exited with %s; starting again in %.0fs", self.child.returncode, delay)
            self.next_start = now + delay
        if now >= self.next_start:
            self.next_start = 0.0
            self.start()


def build_ui() -> bool:
    log.info("building the UI")
    r = subprocess.run(["pnpm", "run", "build"], cwd=UI, capture_output=True, text=True)
    if r.returncode != 0:
        log.error("UI build failed; still serving the last good build:\n%s", (r.stdout + r.stderr)[-3000:])
        return False
    return True


def ui_is_stale() -> bool:
    built = UI / "dist" / "index.html"
    if not built.exists():
        return True
    newest = max((p.stat().st_mtime for p in (UI / "src").rglob("*") if p.is_file()), default=0)
    return newest > built.stat().st_mtime


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if ui_is_stale():
        build_ui()
    sup = Supervisor([sys.executable, "-m", "threadline.cli.main", "daemon"])
    sup.start()

    def shutdown(*_: object) -> None:
        sup.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    os.chdir(REPO)
    for changes in watch(
        SRC,
        UI / "src",
        UI / "index.html",
        watch_filter=_relevant,
        debounce=800,
        rust_timeout=2000,
        yield_on_timeout=True,
        raise_interrupt=False,
    ):
        if not changes:
            sup.check()
            continue
        kinds = {_kind(p) for _, p in changes}
        names = ", ".join(sorted({Path(p).name for _, p in changes})[:5])
        if "ui" in kinds:
            build_ui()  # served from disk: open pages see the new build and reload themselves
        if "server" in kinds:
            sup.restart(f"changed: {names}")
