"""Slice 4: pushes, and only through the gate.

A push leaves the machine's quiet only for a gate decision to interrupt now,
made live. Each one is logged with the gate decision behind it, so every push
traces to one. Wrap-up suggestions and everything else wait in the status
line and the page, where you look at your next breakpoint.

On macOS the push is a system notification. Pages open on other devices (the
phone, over Tailscale) raise their own from the same decision.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from threadline.contracts.decisions import GateDecided
from threadline.contracts.envelope import Arrival, Stored

log = logging.getLogger(__name__)

Send = Callable[[str, str], None]


def notify_macos(title: str, body: str) -> None:
    if sys.platform != "darwin" or not shutil.which("osascript"):
        return
    script = f"display notification {json.dumps(body)} with title {json.dumps(title)}"
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Pusher:
    def __init__(self, record: Path, send: Send = notify_macos) -> None:
        self.record = record
        self.send = send
        self.sent: set[str] = set()
        if record.exists():
            for line in record.read_text().splitlines():
                try:
                    self.sent.add(json.loads(line)["gate_id"])
                except ValueError, KeyError:
                    continue

    def __call__(self, out: Sequence[Stored]) -> None:
        for s in out:
            p = s.payload
            if not isinstance(p, GateDecided) or p.step != "interrupt" or s.arrival is not Arrival.LIVE:
                continue
            if p.gate_id in self.sent:
                continue  # one push per decision, ever
            self.sent.add(p.gate_id)
            try:
                self.send(f"Threadline: {p.title}", p.reason)
            except Exception:
                log.exception("push failed")
                continue
            line = {"at": datetime.now(UTC).isoformat(), "gate_id": p.gate_id, "event_id": str(s.id), "title": p.title}
            with self.record.open("a") as f:
                f.write(json.dumps(line) + "\n")
