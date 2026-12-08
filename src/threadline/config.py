"""Paths and settings. ``THREADLINE_HOME`` overrides the data folder (tests use it)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "0.0.1"


@dataclass(frozen=True)
class Paths:
    home: Path

    @classmethod
    def default(cls) -> Paths:
        return cls(Path(os.environ.get("THREADLINE_HOME") or "~/.threadline").expanduser())

    @property
    def db(self) -> Path:
        return self.home / "threadline.db"

    @property
    def run(self) -> Path:
        return self.home / "run"

    @property
    def socket(self) -> Path:
        return self.run / "daemon.sock"

    @property
    def lock(self) -> Path:
        return self.run / "writer.lock"

    @property
    def status(self) -> Path:
        return self.run / "status"

    @property
    def phone(self) -> Path:
        """Set by ``threadline phone on``: the tailnet name and who may use it."""
        return self.home / "phone.json"

    @property
    def spool(self) -> Path:
        return self.home / "spool"

    @property
    def baseline(self) -> Path:
        return self.home / "baseline"

    def ensure(self) -> None:
        for d in (self.home, self.run, self.spool):
            d.mkdir(parents=True, exist_ok=True)
            d.chmod(0o700)


def local_zone() -> tzinfo:
    name = os.environ.get("TZ")
    if not name:
        try:
            target = os.path.realpath("/etc/localtime")
            name = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else None
        except OSError:
            name = None
    try:
        return ZoneInfo(name) if name else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


@dataclass(frozen=True)
class RuntimeSettings:
    tz: tzinfo = field(default_factory=local_zone)
    day_boundary_hour: int = 4  # work before 4 am counts toward the previous day
    late_after: timedelta = timedelta(seconds=60)  # recorded this long after it happened: late
    prompt_reply_deadline_s: float = 0.15
