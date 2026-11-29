"""Adds Threadline's hook entries to every Claude config folder, alongside
whatever is already there (Orca registers its own hooks in all of them).

Entries are recognised by the shim's path, so installing twice changes
nothing. Every write is preceded by a backup and is atomic.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

SHIM = Path(__file__).resolve().parents[2] / "hookshim" / "hook.py"
STATUS_SHIM = Path(__file__).resolve().parents[2] / "hookshim" / "statusline.py"
MARKER = "hookshim/hook.py"
STATUS_MARKER = "hookshim/statusline.py"
STATUS_REFRESH_S = 15

# event: (async, timeout seconds). Only UserPromptSubmit runs synchronously,
# because only its reply can change what the agent receives.
HOOKS: dict[str, tuple[bool, int]] = {
    "SessionStart": (True, 10),
    "UserPromptSubmit": (False, 2),
    "Stop": (True, 10),
    "SessionEnd": (True, 5),
}


def config_dirs() -> list[Path]:
    home = Path.home()
    found = [home / ".claude"]
    found += sorted((home / "Library/Application Support/orca/claude-profiles").glob("*/home"))
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        found.append(Path(env).expanduser())
    unique: list[Path] = []
    for d in found:
        if d.is_dir() and d.resolve() not in {u.resolve() for u in unique}:
            unique.append(d)
    return unique


def command(python: str | None = None) -> str:
    py = python or sys.executable
    return f"{shlex.quote(py)} -I -S {shlex.quote(str(SHIM))} claude-code"


@dataclass
class Plan:
    settings_path: Path
    add: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    retention: tuple[Any, int] | None = None  # (current, new)
    status_line: str | None = None  # "wrap" or "restore"

    @property
    def changes(self) -> bool:
        return bool(self.add or self.remove or self.retention or self.status_line)


def _ours(entry: dict[str, Any]) -> bool:
    return any(MARKER in str(h.get("command", "")) for h in entry.get("hooks", []))


def present(settings: dict[str, Any]) -> dict[str, bool]:
    hooks = settings.get("hooks") or {}
    found = {ev: any(_ours(e) for e in hooks.get(ev, [])) for ev in HOOKS}
    found["statusLine"] = STATUS_MARKER in str((settings.get("statusLine") or {}).get("command", ""))
    return found


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text()) if path.exists() else {}


def _write(path: Path, data: dict[str, Any]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.threadline-backup-{stamp}")
    if path.exists():
        backup.write_bytes(path.read_bytes())
    tmp = path.with_name(f".{path.name}.threadline-tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)
    return backup


def _original_file(threadline_home: Path, config_dir: Path) -> Path:
    import hashlib

    key = hashlib.sha256(os.path.realpath(config_dir).encode()).hexdigest()[:16]
    return threadline_home / "statusline" / f"{key}.cmd"


def status_command(python: str | None = None) -> str:
    return f"{shlex.quote(python or sys.executable)} -I -S {shlex.quote(str(STATUS_SHIM))}"


def install(
    config_dir: Path,
    *,
    apply: bool,
    retention_days: int | None = None,
    python: str | None = None,
    threadline_home: Path | None = None,
) -> Plan:
    path = config_dir / "settings.json"
    data = _load(path)
    plan = Plan(settings_path=path)
    hooks = data.setdefault("hooks", {})
    cmd = command(python)
    for event, (is_async, timeout) in HOOKS.items():
        entries = hooks.setdefault(event, [])
        if any(_ours(e) for e in entries):
            continue
        handler: dict[str, Any] = {"type": "command", "command": cmd, "timeout": timeout}
        if is_async:
            handler["async"] = True
        entries.append({"matcher": "", "hooks": [handler]})
        plan.add.append(event)
    if retention_days is not None and data.get("cleanupPeriodDays") != retention_days:
        plan.retention = (data.get("cleanupPeriodDays"), retention_days)
        data["cleanupPeriodDays"] = retention_days
    # Wrap the existing status line: ours runs it, then adds Threadline's line.
    current = data.get("statusLine") or {}
    if STATUS_MARKER not in str(current.get("command", "")):
        plan.status_line = "wrap"
        original = current.get("command") if current.get("type") == "command" else None
        if apply and threadline_home is not None:
            f = _original_file(threadline_home, config_dir)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(original or "")
        data["statusLine"] = {
            **current,
            "type": "command",
            "command": status_command(python),
            "refreshInterval": STATUS_REFRESH_S,
        }
    if apply and plan.changes:
        _write(path, data)
    return plan


def uninstall(config_dir: Path, *, apply: bool, threadline_home: Path | None = None) -> Plan:
    path = config_dir / "settings.json"
    data = _load(path)
    plan = Plan(settings_path=path)
    hooks = data.get("hooks") or {}
    for event in list(hooks):
        kept = [e for e in hooks[event] if not _ours(e)]
        if len(kept) != len(hooks[event]):
            plan.remove.append(event)
            hooks[event] = kept
            if not kept:
                del hooks[event]
    current = data.get("statusLine") or {}
    if STATUS_MARKER in str(current.get("command", "")):
        plan.status_line = "restore"
        f = _original_file(threadline_home, config_dir) if threadline_home else None
        original = f.read_text().strip() if f and f.exists() else ""
        if original:
            restored = {k: v for k, v in current.items() if k != "refreshInterval"}
            data["statusLine"] = {**restored, "command": original}
        else:
            data.pop("statusLine", None)
    if apply and plan.changes:
        _write(path, data)
    return plan
