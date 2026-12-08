"""Adds Threadline's hook entries to Codex's hooks.json, alongside whatever is
already there (Orca and plugins register theirs in the same file).

Codex sends the same events as Claude Code, with nearly the same fields, so
the same shim serves both; it is told which agent it runs under. Codex asks
you to trust a new hook before it runs one, so after installing, approve
Threadline's three entries in Codex once.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import Any

from threadline.adapters.claude_code.install import MARKER, SHIM, Plan, _load, _ours, _write

HOOKS: dict[str, int] = {"SessionStart": 10, "UserPromptSubmit": 3, "Stop": 10}


def hooks_file() -> Path:
    return Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser() / "hooks.json"


def command(python: str | None = None) -> str:
    py = python or sys.executable
    return f"{shlex.quote(py)} -I -S {shlex.quote(str(SHIM))} codex"


def present(path: Path | None = None) -> dict[str, bool]:
    hooks = _load(path or hooks_file()).get("hooks") or {}
    return {ev: any(_ours(e) for e in hooks.get(ev, [])) for ev in HOOKS}


def install(path: Path | None = None, *, apply: bool, python: str | None = None) -> Plan:
    path = path or hooks_file()
    data: dict[str, Any] = _load(path)
    hooks = data.setdefault("hooks", {})
    plan = Plan(settings_path=path)
    cmd = command(python)
    for event, timeout in HOOKS.items():
        entries = hooks.setdefault(event, [])
        if any(_ours(e) for e in entries):
            continue
        entries.append(
            {"hooks": [{"type": "command", "command": cmd, "timeout": timeout, "statusMessage": "Threadline"}]}
        )
        plan.add.append(event)
    if apply and plan.add:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, data)
    return plan


def uninstall(path: Path | None = None, *, apply: bool) -> Plan:
    path = path or hooks_file()
    data: dict[str, Any] = _load(path)
    hooks = data.get("hooks") or {}
    plan = Plan(settings_path=path)
    for event in list(hooks):
        kept = [e for e in hooks[event] if not _ours(e)]
        if len(kept) != len(hooks[event]):
            plan.remove.append(event)
            hooks[event] = kept
    if apply and plan.remove:
        _write(path, data)
    return plan


__all__ = ["HOOKS", "MARKER", "command", "hooks_file", "install", "present", "uninstall"]
