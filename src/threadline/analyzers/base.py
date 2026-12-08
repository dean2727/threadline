"""The Analyzer protocol. Analyzers are pure: they turn a logged request's input
into an LLM request, and parse nothing themselves (the SDK validates the
structured output). Only the runner in ``threadline.llm`` does I/O."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

ContentReader = Callable[[str], bytes | None]


@dataclass(frozen=True)
class LLMRequest:
    role: str  # a model role from config: "analyzer" or "grader"
    effort: str
    max_tokens: int
    system: str
    user: str
    # Read-only tools the model may use on this machine, and the folders they
    # are limited to. Only a request that reads code sets these.
    tools: tuple[str, ...] = ()
    dirs: tuple[str, ...] = ()
    timeout_s: int = 180


class Analyzer(Protocol):
    name: str
    prompt: str  # file under prompts/analyzers/<name>/, e.g. "v1"
    output: type[BaseModel]
    needs_llm: bool  # False: a rule-based fallback exists when no credentials are set

    def render(self, data: dict[str, Any], template: str, content: ContentReader) -> LLMRequest: ...

    def fallback(self, data: dict[str, Any]) -> BaseModel | None: ...

    def to_payload(self, request_id: str, subject: str, output: BaseModel) -> Any: ...


_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)"
)


def redact(text: str) -> str:
    """Scrub obvious secrets before anything leaves the machine."""
    return _SECRET.sub("[redacted]", text)


def excerpts(hashes: list[str], content: ContentReader, *, each: int = 700, total: int = 9000) -> list[str]:
    """Deterministic excerpts of stored text, newest last, within a budget."""
    out: list[str] = []
    used = 0
    for h in reversed(hashes):
        raw = content(h)
        if not raw:
            continue
        text = redact(raw.decode("utf-8", "replace")).strip()
        if len(text) > each:
            text = text[: each - 1] + "…"
        if used + len(text) > total:
            break
        out.append(text)
        used += len(text)
    return list(reversed(out))
