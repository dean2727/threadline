"""The hook shim never slows or breaks the agent."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from threadline.adapters.claude_code.install import SHIM


def run_shim(home: Path, payload: dict, args: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
    env = {**os.environ, "THREADLINE_HOME": str(home)}
    return subprocess.run(
        [sys.executable, "-I", "-S", str(SHIM), "claude-code", *args],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
        timeout=10,
    )


def test_daemon_down_exits_zero_silently_and_spools(tmp_path):
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt_id": "p", "prompt": "hi", "cwd": "/"}
    r = run_shim(tmp_path, payload)
    assert r.returncode == 0
    assert r.stdout == b""  # plain stdout would be added to the agent's context
    [f] = list((tmp_path / "spool").glob("*.json"))
    body = json.loads(f.read_text())
    assert body["payload"] == payload and body["harness"] == "claude-code"
    assert oct(f.stat().st_mode & 0o777) == "0o600"


def test_garbage_input_exits_zero(tmp_path):
    env = {**os.environ, "THREADLINE_HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, "-I", "-S", str(SHIM)], input=b"\x00not json", capture_output=True, env=env)
    assert r.returncode == 0 and r.stdout == b""


def test_shim_imports_only_the_standard_library():
    src = SHIM.read_text()
    assert "threadline" not in "".join(line for line in src.splitlines() if line.startswith(("import", "from")))


def test_startup_cost_stays_small(tmp_path):
    payload = {"hook_event_name": "Stop", "session_id": "s", "cwd": "/"}
    times = []
    for _ in range(7):
        t = time.perf_counter()
        run_shim(tmp_path, payload)
        times.append(time.perf_counter() - t)
    assert statistics.median(times) < 0.25  # the budget with the daemon up is 50 ms; this is a loose CI guard
