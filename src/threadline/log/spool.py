"""Reads the files the hook shim saved while the daemon was unreachable.

The shim writes ``<observation-uuid7>.json`` atomically, so names sort in the
order the hooks fired. A file is removed only after its events are committed.
A file that can't be processed moves to ``bad/`` instead of blocking the rest.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any


def pending(spool_dir: Path) -> list[Path]:
    if not spool_dir.is_dir():
        return []
    return sorted(p for p in spool_dir.iterdir() if p.suffix == ".json" and not p.name.startswith("."))


def drain(spool_dir: Path, handle: Callable[[dict[str, Any]], object]) -> tuple[int, int]:
    """Hand each spooled body to ``handle`` in order. Returns (done, bad)."""
    done = bad = 0
    for path in pending(spool_dir):
        try:
            body = json.loads(path.read_bytes())
            if not isinstance(body, dict):
                raise ValueError("spooled body is not an object")
        except OSError, ValueError:
            _quarantine(spool_dir, path)
            bad += 1
            continue
        try:
            handle(body)
        except Exception:
            # Keep it for the next drain unless the body itself is the problem.
            if _looks_malformed(body):
                _quarantine(spool_dir, path)
                bad += 1
            continue
        path.unlink(missing_ok=True)
        done += 1
    return done, bad


def _looks_malformed(body: dict[str, Any]) -> bool:
    return not isinstance(body.get("payload"), dict) or "observation_id" not in body


def _quarantine(spool_dir: Path, path: Path) -> None:
    bad_dir = spool_dir / "bad"
    bad_dir.mkdir(exist_ok=True)
    os.replace(path, bad_dir / path.name)
