"""Codex sessions are captured like Claude Code's: same events, same queue."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from tests.conftest import World, make_repo
from tests.slice2.test_queue import Turns, reading, start_day
from threadline.adapters.codex import install as codex
from threadline.contracts.facts.agent import PromptSubmitted, TurnEnded


def codex_body(event: str, at, cwd: Path, **payload) -> dict:
    return {
        "observation_id": str(uuid.uuid7()),
        "received_at": at.isoformat(),
        "harness": "codex",
        "config_dir": None,
        "payload": {
            "hook_event_name": event,
            "session_id": "cx1",
            "cwd": str(cwd),
            "transcript_path": None,
            "model": "gpt-6",
            "permission_mode": "default",
            **payload,
        },
    }


def test_a_codex_turn_is_captured_read_and_queued(tmp_path: Path) -> None:
    w = World(tmp_path, full=True, client=Turns(lambda req: reading()))
    start_day(w)
    repo = make_repo(tmp_path, "api")
    w.service.handle_hook(
        "codex", codex_body("UserPromptSubmit", w.clock(), repo, turn_id="t1", prompt="add rate limits")
    )
    w.service.handle_hook(
        "codex",
        codex_body(
            "Stop",
            w.clock.advance(minutes=4),
            repo,
            turn_id="t1",
            stop_hook_active=False,
            last_assistant_message="Token bucket or sliding window?",
        ),
    )
    [p] = [s for s in w.store.read() if isinstance(s.payload, PromptSubmitted)]
    [t] = [s for s in w.store.read() if isinstance(s.payload, TurnEnded)]
    assert (p.payload.harness, p.payload.prompt_id, p.event.source_key) == ("codex", "t1", "codex:prompt:t1")
    assert (t.payload.harness, t.event.source.component) == ("codex", "codex.hook")
    [item] = w.today().queue
    assert item.thread.startswith("api") and item.needs == "judgment"


def test_installing_codex_hooks_keeps_what_is_there_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    orca = {"hooks": [{"type": "command", "command": "orca-hook.sh", "timeout": 10}]}
    path.write_text(json.dumps({"hooks": {"Stop": [orca], "PreToolUse": [orca]}}))
    plan = codex.install(path, apply=True, python="/usr/bin/python3")
    assert sorted(plan.add) == ["SessionStart", "Stop", "UserPromptSubmit"]
    data = json.loads(path.read_text())
    assert data["hooks"]["Stop"][0] == orca and len(data["hooks"]["Stop"]) == 2
    assert data["hooks"]["Stop"][1]["hooks"][0]["command"].endswith("hookshim/hook.py codex")
    assert codex.install(path, apply=True).add == []
    assert sorted(codex.uninstall(path, apply=True).remove) == ["SessionStart", "Stop", "UserPromptSubmit"]
    assert json.loads(path.read_text())["hooks"]["Stop"] == [orca]
