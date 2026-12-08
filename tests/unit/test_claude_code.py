"""Claude through the Claude Code command line. A stand-in ``claude`` script
records how it was called and answers as scripted; nothing here reaches the
real one."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from threadline.adapters.claude_code.install import SHIM
from threadline.analyzers.base import LLMRequest
from threadline.contracts.interpretations import IntentOutput, PlannerOutput
from threadline.llm.claude_code import ClaudeCode, CodeFailed, CodeRetryable, CodeUnavailable, _inline_refs
from threadline.llm.client import ClaudeClient, Fatal, NotConfigured, Retryable
from threadline.llm.projects import discover

ANSWER = {"intentions": [{"op": "add", "ref": "n1", "title": "Ship it"}]}
STAND_IN = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
script = json.load(open(os.path.join(here, "script.json")))
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": script["logged_in"]}}))
    sys.exit(0)
json.dump({{"argv": sys.argv[1:], "stdin": sys.stdin.read(), "env": dict(os.environ), "cwd": os.getcwd()}},
          open(os.path.join(here, "call.json"), "w"))
sys.stdout.write(script["stdout"])
sys.exit(script.get("exit", 0))
"""


class StandIn:
    def __init__(self, tmp: Path) -> None:
        self.dir = tmp / "bin"
        self.dir.mkdir()
        self.binary = self.dir / "claude"
        self.binary.write_text(STAND_IN.format(python=sys.executable))
        self.binary.chmod(self.binary.stat().st_mode | stat.S_IXUSR)
        self.answer(ANSWER)

    def script(self, stdout: str, *, logged_in: bool = True, exit: int = 0) -> None:
        (self.dir / "script.json").write_text(json.dumps({"stdout": stdout, "logged_in": logged_in, "exit": exit}))

    def answer(self, structured: dict | None, **extra) -> None:
        result = {"is_error": False, "structured_output": structured, "usage": {"input_tokens": 7, "output_tokens": 3}}
        self.script(json.dumps({**result, "modelUsage": {"claude-opus-5-5": {}}, **extra}))

    def call(self) -> dict:
        return json.loads((self.dir / "call.json").read_text())

    def flag(self, name: str) -> str:
        argv = self.call()["argv"]
        return argv[argv.index(name) + 1]


@pytest.fixture
def stand_in(tmp_path: Path) -> StandIn:
    return StandIn(tmp_path)


def _req(**kw) -> LLMRequest:
    return LLMRequest(role="analyzer", effort="medium", max_tokens=100, system="be brief", user="the input", **kw)


def test_one_isolated_headless_turn(stand_in, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-for-the-child")
    monkeypatch.setenv("CLAUDECODE", "1")
    code = ClaudeCode(tmp_path / "home", binary=str(stand_in.binary))
    out, _ = code.complete(_req(), IntentOutput, "claude-opus-5-5")
    assert out.intentions[0].title == "Ship it"
    call = stand_in.call()
    assert call["stdin"] == "the input" and call["argv"][0] == "-p"
    assert stand_in.flag("--system-prompt") == "be brief" and stand_in.flag("--model") == "claude-opus-5-5"
    assert stand_in.flag("--setting-sources") == "", "no user settings: no hooks, no plugins"
    assert stand_in.flag("--tools") == "", "an analysis that reads nothing gets no tools"
    assert {"--strict-mcp-config", "--no-session-persistence", "--max-budget-usd"} <= set(call["argv"])
    assert "--add-dir" not in call["argv"] and "--allowedTools" not in call["argv"]
    schema = json.loads(stand_in.flag("--json-schema"))
    assert "$defs" not in schema and "$ref" not in json.dumps(schema)
    env = call["env"]
    assert env["THREADLINE_INTERNAL"] == "1" and env["USER"]
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDECODE" not in env, "your shell's keys stay out"
    assert Path(call["cwd"]).resolve() == (tmp_path / "home" / "run" / "planner").resolve()


def test_reading_is_limited_to_the_named_folders(stand_in, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    code = ClaudeCode(tmp_path / "home", binary=str(stand_in.binary))
    code.complete(
        _req(tools=("Read", "Grep", "Glob", "Bash"), dirs=(str(repo), str(tmp_path / "gone"), str(repo))),
        IntentOutput,
        "m",
    )
    argv = stand_in.call()["argv"]
    assert stand_in.flag("--tools") == "Read,Grep,Glob", "only read-only tools, whatever was asked"
    at = argv.index("--add-dir")
    assert argv[at + 1 :] == [str(repo)], "folders that exist, once"
    assert "--allowedTools" not in argv, "without an allow list, reads outside the added folders are refused"
    deny = json.loads(stand_in.flag("--settings"))["permissions"]["deny"]
    assert "Read(**/.env)" in deny and "Read(**/*.pem)" in deny


@pytest.mark.parametrize(
    ("stdout", "error"),
    [
        (json.dumps({"is_error": True, "api_error_status": 429, "result": "rate limited"}), CodeRetryable),
        (json.dumps({"is_error": True, "api_error_status": 529, "result": "overloaded"}), CodeRetryable),
        (json.dumps({"is_error": True, "api_error_status": 401, "result": "Please run /login"}), CodeUnavailable),
        (json.dumps({"is_error": True, "subtype": "error_max_budget_usd"}), CodeFailed),
        (json.dumps({"is_error": False, "structured_output": None, "stop_reason": "refusal"}), CodeFailed),
        (json.dumps({"is_error": False, "structured_output": {"intentions": "not a list"}}), CodeFailed),
        ("not json at all", CodeFailed),
    ],
)
def test_failures_are_told_apart(stand_in, tmp_path, stdout, error):
    stand_in.script(stdout)
    with pytest.raises(error):
        ClaudeCode(tmp_path / "home", binary=str(stand_in.binary)).complete(_req(), IntentOutput, "m")


def test_signed_out_or_missing_is_not_available(stand_in, tmp_path):
    stand_in.script("", logged_in=False)
    assert not ClaudeCode(tmp_path / "home", binary=str(stand_in.binary)).available()
    assert not ClaudeCode(tmp_path / "home", binary=str(tmp_path / "nowhere" / "claude")).available()
    stand_in.script("", logged_in=True)
    assert ClaudeCode(tmp_path / "home", binary=str(stand_in.binary)).available()


def test_the_planner_schema_is_self_contained():
    schema = _inline_refs(PlannerOutput.model_json_schema())
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text
    assert schema["properties"]["intentions"]["items"]["properties"]["minutes"]["type"] == "integer"


# --- which backend answers ------------------------------------------------------------
@pytest.fixture
def no_api_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "no-profiles"))


def test_without_an_api_key_analyses_run_through_claude_code(stand_in, tmp_path, monkeypatch, no_api_credentials):
    home = tmp_path / "home"
    client = ClaudeClient(home, code=ClaudeCode(home, binary=str(stand_in.binary)))
    monkeypatch.setenv("THREADLINE_CLAUDE_CODE", "off")
    assert not client.available() and client.source() is None, "switched off: basic mode, as before"
    monkeypatch.setenv("THREADLINE_CLAUDE_CODE", "on")
    assert client.available() and client.source() == "Claude Code, signed in as you"
    done = client.complete(_req(), IntentOutput)
    assert done.output.intentions[0].title == "Ship it"
    assert (done.model_used, done.input_tokens, done.output_tokens) == ("claude-opus-5-5", 7, 3)


def test_claude_code_errors_map_to_the_runners_own(stand_in, tmp_path, monkeypatch, no_api_credentials):
    monkeypatch.setenv("THREADLINE_CLAUDE_CODE", "on")
    home = tmp_path / "home"
    client = ClaudeClient(home, code=ClaudeCode(home, binary=str(stand_in.binary)))
    assert client.available()
    for stdout, error in (
        (json.dumps({"is_error": True, "api_error_status": 429}), Retryable),
        (json.dumps({"is_error": True, "api_error_status": 401}), NotConfigured),
        ("garbage", Fatal),
    ):
        stand_in.script(stdout)
        with pytest.raises(error):
            client.complete(_req(), IntentOutput)


# --- where your code lives --------------------------------------------------------------
def test_projects_come_from_the_registry_and_from_where_you_work(tmp_path):
    (tmp_path / "dev" / "kairos").mkdir(parents=True)
    (tmp_path / "work" / "kairos" / "main").mkdir(parents=True)
    (tmp_path / "side" / "notes").mkdir(parents=True)
    registry = tmp_path / "registry.toml"
    registry.write_text(
        f"""
[[project]]
name = "kairos"
aliases = ["kyros"]
keywords = ["calendar"]
people = ["Someone Private"]
paths = ["{tmp_path}/dev/kairos", "{tmp_path}/work/kairos", "{tmp_path}/gone"]

[[project]]
name = "ghost"
paths = ["{tmp_path}/nowhere"]
"""
    )
    roots = [str(tmp_path / "work" / "kairos" / "main"), str(tmp_path / "side" / "notes"), str(tmp_path / "missing")]
    found = discover(roots, registry)
    assert found == [
        {
            "name": "kairos",
            "aliases": ["kyros"],
            "keywords": ["calendar"],
            "paths": [str(tmp_path / "dev" / "kairos"), str(tmp_path / "work" / "kairos")],
        },
        {"name": "notes", "aliases": [], "keywords": [], "paths": [str(tmp_path / "side" / "notes")]},
    ]
    assert "Someone Private" not in json.dumps(found), "only names, aliases, keywords and paths are read"
    assert discover(roots[1:2], tmp_path / "no-registry.toml")[0]["name"] == "notes"


# --- its own runs are not your work -------------------------------------------------------
def test_the_hook_shim_ignores_threadlines_own_runs(tmp_path):
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt_id": "p", "prompt": "hi", "cwd": "/"}
    env = {**os.environ, "THREADLINE_HOME": str(tmp_path), "THREADLINE_INTERNAL": "1"}
    r = subprocess.run(
        [sys.executable, "-I", "-S", str(SHIM), "claude-code"],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
        timeout=10,
    )
    assert r.returncode == 0 and r.stdout == b""
    assert not (tmp_path / "spool").exists(), "nothing recorded, nothing spooled"
