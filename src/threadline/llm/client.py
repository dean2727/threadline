"""Claude, with structured output, through one of two backends.

The Anthropic SDK, when API credentials exist: ``ANTHROPIC_API_KEY`` or
``ANTHROPIC_AUTH_TOKEN`` in the environment, then a key in
``~/.threadline/secrets/anthropic_api_key`` (the daemon runs under launchd,
which doesn't see your shell's environment), then a profile from
``ant auth login``.

Otherwise Claude Code, signed in as you (``threadline.llm.claude_code``). A
request that reads code always goes through Claude Code, because its read-only
tools run on this machine. Set ``THREADLINE_CLAUDE_CODE=off`` to never use it.

Models are roles in config.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from threadline.analyzers.base import LLMRequest
from threadline.llm.claude_code import ClaudeCode, CodeFailed, CodeRetryable, CodeUnavailable

# "triage" reads every agent turn, so it is the high-volume role: a smaller, faster model.
DEFAULT_MODELS = {"analyzer": "claude-opus-5-5", "grader": "claude-opus-5-5", "triage": "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class NotConfigured(Exception):
    """No credentials. Analyses with a fallback use it; the rest wait."""


class Retryable(Exception):
    pass


class Fatal(Exception):
    pass


@dataclass(frozen=True)
class Completion:
    output: BaseModel
    raw: str
    model_used: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


def _key_file(home: Path) -> Path:
    return home / "secrets" / "anthropic_api_key"


def credentials_source(home: Path) -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "ANTHROPIC_API_KEY"
    if os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "ANTHROPIC_AUTH_TOKEN"
    if _key_file(home).is_file():
        return str(_key_file(home))
    profiles = Path(os.environ.get("ANTHROPIC_CONFIG_DIR") or "~/.config/anthropic").expanduser() / "credentials"
    if profiles.is_dir() and any(profiles.glob("*.json")):
        return "ant profile"
    return None


def code_enabled() -> bool:
    return os.environ.get("THREADLINE_CLAUDE_CODE", "on").lower() not in ("off", "0", "false", "no")


class ClaudeClient:
    def __init__(self, home: Path, models: dict[str, str] | None = None, code: ClaudeCode | None = None) -> None:
        self.home = home
        self.models = {**DEFAULT_MODELS, **(models or {})}
        self.code = code or ClaudeCode(home)
        self._client: Any = None

    def model_for(self, role: str) -> str:
        return self.models[role]

    def _code(self) -> bool:
        return code_enabled() and self.code.available()

    def available(self) -> bool:
        return credentials_source(self.home) is not None or self._code()

    def source(self) -> str | None:
        """Where analyses run, for ``threadline doctor``."""
        api = credentials_source(self.home)
        if api and self._code():
            return f"{api}; Claude Code for reading your code"
        return api or ("Claude Code, signed in as you" if self._code() else None)

    def _sdk(self) -> Any:
        if self._client is None:
            import anthropic

            source = credentials_source(self.home)
            if source is None:
                raise NotConfigured("no Anthropic credentials")
            if source == str(_key_file(self.home)):
                self._client = anthropic.Anthropic(api_key=_key_file(self.home).read_text().strip(), max_retries=2)
            else:
                self._client = anthropic.Anthropic(max_retries=2)
        return self._client

    def _via_code(self, req: LLMRequest, output: type[BaseModel]) -> Completion:
        model = self.model_for(req.role)
        start = time.perf_counter()
        try:
            parsed, data = self.code.complete(req, output, model)
        except CodeUnavailable as exc:
            raise NotConfigured(str(exc)) from exc
        except CodeRetryable as exc:
            raise Retryable(str(exc)) from exc
        except CodeFailed as exc:
            raise Fatal(str(exc)) from exc
        usage = data.get("usage") or {}
        used = list(data.get("modelUsage") or {})
        return Completion(
            output=parsed,
            raw=parsed.model_dump_json(),
            model_used=model if model in used or not used else used[0],
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            latency_ms=int((time.perf_counter() - start) * 1000),
        )

    def complete(self, req: LLMRequest, output: type[BaseModel]) -> Completion:
        api = credentials_source(self.home) is not None
        if self._code() and (req.tools or not api):
            return self._via_code(req, output)
        # No Claude Code: a request that wanted to read code runs without its
        # tools, and its prompt tells the model to say it is guessing.
        import anthropic

        client = self._sdk()
        start = time.perf_counter()
        try:
            r = client.messages.parse(
                model=self.model_for(req.role),
                max_tokens=req.max_tokens,
                system=req.system,
                messages=[{"role": "user", "content": req.user}],
                output_format=output,
                output_config={"effort": req.effort},
                # On a policy decline the API reruns the request on a fallback model.
                extra_headers={"anthropic-beta": FALLBACK_BETA},
                extra_body={"fallbacks": "default"},
            )
        except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as exc:
            raise Retryable(repr(exc)) from exc
        except anthropic.AuthenticationError as exc:
            raise NotConfigured(repr(exc)) from exc
        except anthropic.APIStatusError as exc:
            raise (Retryable if exc.status_code >= 500 else Fatal)(repr(exc)) from exc
        latency = int((time.perf_counter() - start) * 1000)
        if r.stop_reason == "refusal":
            raise Fatal(f"refused: {getattr(r.stop_details, 'category', None)}")
        if r.stop_reason == "max_tokens" or r.parsed_output is None:
            raise Fatal(f"no usable output (stop_reason={r.stop_reason})")
        raw = r.parsed_output.model_dump_json()
        return Completion(
            output=r.parsed_output,
            raw=raw,
            model_used=r.model,
            input_tokens=r.usage.input_tokens,
            output_tokens=r.usage.output_tokens,
            latency_ms=latency,
        )
