"""Claude through the Claude Code command line, signed in as you.

The daemon has no API key by default, but this Mac usually has Claude Code
signed in. ``claude -p`` runs one headless turn: the prompt goes in on stdin, a
JSON Schema constrains the answer, and the result comes back as JSON. For a
request that asks to read code, Claude Code's own read-only tools (Read, Grep,
Glob) are switched on and limited to the folders named in the request.

Every run is isolated from your interactive sessions: no user settings (so no
hooks and no plugins), no MCP servers, nothing saved to session history, a
spending cap, and a working folder that holds nothing.
"""

from __future__ import annotations

import getpass
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from threadline.analyzers.base import LLMRequest

# Never read by a planning run, wherever they sit in a repository.
SECRET_FILES = (
    "**/.env",
    "**/.env.*",
    "**/*.pem",
    "**/*.key",
    "**/*.p12",
    "**/id_rsa*",
    "**/id_ed25519*",
    "**/secrets/**",
    "**/.aws/**",
    "**/.ssh/**",
    "**/*credentials*",
)
READ_TOOLS = frozenset({"Read", "Grep", "Glob"})
STATUS_TTL_S = 300
MAX_DIRS = 40


class CodeUnavailable(Exception):
    """Claude Code isn't installed or isn't signed in."""


class CodeRetryable(Exception):
    pass


class CodeFailed(Exception):
    pass


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Pydantic puts nested models under $defs; inline them so the schema is self-contained."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                target = defs[node["$ref"].rsplit("/", 1)[-1]]
                return walk({**target, **{k: v for k, v in node.items() if k != "$ref"}})
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


class ClaudeCode:
    def __init__(self, home: Path, binary: str | None = None, budget_usd: float = 3.0) -> None:
        self.home = home
        self._binary = binary
        self.budget_usd = budget_usd
        self._status: tuple[float, bool] | None = None
        self._refreshing = False

    def binary(self) -> str | None:
        if self._binary:
            return self._binary if Path(self._binary).exists() else None
        found = shutil.which("claude")
        if found:
            return found
        for p in ("~/.local/bin/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
            if Path(p).expanduser().exists():
                return str(Path(p).expanduser())
        return None

    def _env(self) -> dict[str, str]:
        # A clean environment: your shell's keys and Claude Code's own session
        # variables stay out. USER is needed to find the login in the keychain.
        env = {
            "HOME": str(Path.home()),
            "USER": os.environ.get("USER") or getpass.getuser(),
            "PATH": os.environ.get("PATH") or "/usr/local/bin:/usr/bin:/bin",
            "LANG": os.environ.get("LANG") or "en_US.UTF-8",
            "THREADLINE_INTERNAL": "1",  # the hook shim ignores these sessions
        }
        if profile := os.environ.get("THREADLINE_CLAUDE_CONFIG_DIR"):
            env["CLAUDE_CONFIG_DIR"] = profile
        return env

    def available(self) -> bool:
        """Installed and signed in. Costs nothing: asks Claude Code for its login status.

        Only the first call waits for the answer. After that the last answer is
        returned at once and refreshed in the background when it is old, so a
        page load or a hook never waits on a subprocess.
        """
        now = time.monotonic()
        if self._status is None:
            self._status = (now, self._signed_in())
        elif now - self._status[0] > STATUS_TTL_S and not self._refreshing:
            self._refreshing = True
            threading.Thread(target=self._refresh, daemon=True).start()
        return self._status[1]

    def _refresh(self) -> None:
        try:
            self._status = (time.monotonic(), self._signed_in())
        finally:
            self._refreshing = False

    def _signed_in(self) -> bool:
        exe = self.binary()
        if not exe:
            return False
        try:
            r = subprocess.run(
                [exe, "auth", "status"], capture_output=True, text=True, timeout=20, env=self._env(), check=False
            )
            return bool(json.loads(r.stdout or "{}").get("loggedIn"))
        except OSError, ValueError, subprocess.TimeoutExpired:
            return False

    def command(self, req: LLMRequest, output: type[BaseModel], model: str) -> list[str]:
        exe = self.binary()
        if exe is None:
            raise CodeUnavailable("claude is not installed")
        tools = [t for t in req.tools if t in READ_TOOLS]
        cmd = [
            exe,
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(_inline_refs(output.model_json_schema())),
            "--system-prompt",
            req.system,
            "--model",
            model,
            "--effort",
            req.effort,
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--max-budget-usd",
            str(self.budget_usd),
            "--tools",
            ",".join(tools),
        ]
        if tools:
            # No allow list on purpose: without one, a headless run may read
            # only inside the folders added below, and anything else is refused.
            cmd += ["--settings", json.dumps({"permissions": {"deny": [f"Read({p})" for p in SECRET_FILES]}})]
            dirs = [d for d in dict.fromkeys(req.dirs) if Path(d).is_dir()][:MAX_DIRS]
            if dirs:
                cmd += ["--add-dir", *dirs]
        return cmd

    def complete(self, req: LLMRequest, output: type[BaseModel], model: str) -> tuple[BaseModel, dict[str, Any]]:
        cmd = self.command(req, output, model)
        cwd = self.home / "run" / "planner"
        cwd.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run(
                cmd,
                input=req.user,
                capture_output=True,
                text=True,
                timeout=req.timeout_s,
                env=self._env(),
                cwd=cwd,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CodeFailed(f"Claude Code took longer than {req.timeout_s}s") from exc
        except OSError as exc:
            raise CodeUnavailable(repr(exc)) from exc
        try:
            data = json.loads(r.stdout)
        except ValueError as exc:
            text = (r.stderr or r.stdout or "").strip()[:300]
            if "login" in text.lower() or "auth" in text.lower():
                self._status = None
                raise CodeUnavailable(text) from exc
            raise CodeFailed(f"no JSON from Claude Code (exit {r.returncode}): {text}") from exc
        if data.get("is_error"):
            status = data.get("api_error_status")
            text = str(data.get("result") or data.get("subtype") or "")[:300]
            if status in (401, 403) or "/login" in text:
                self._status = None
                raise CodeUnavailable(text)
            if status in (429, 500, 502, 503, 529):
                raise CodeRetryable(text)
            raise CodeFailed(text or "Claude Code reported an error")
        structured = data.get("structured_output")
        if structured is None:
            raise CodeFailed(f"no structured output (stop_reason={data.get('stop_reason')})")
        try:
            return output.model_validate(structured), data
        except ValidationError as exc:
            raise CodeFailed(f"output didn't match the schema: {exc.errors()[:2]}") from exc
