"""Runs one logged analysis request and returns the event to append.

Render from the versioned prompt, hash the request, reuse a stored output for
that hash if there is one, otherwise call Claude and store the raw output
under the request hash before anything is appended, so a crash between the
two never pays for the call twice. Without credentials, an analyzer with a
fallback uses it (and says so in its provenance); one without waits.

An analyzer marked ``research`` reads code on this machine. The runner finds
the folders it may read (the one piece of I/O an analyzer can't do itself) and
adds them to its input as "projects".
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from threadline import versioned
from threadline.analyzers.day import ANALYZERS
from threadline.config import RuntimeSettings
from threadline.contracts.envelope import Channel, Event, LLMProvenance, Source
from threadline.contracts.facts.system import AnalysisFailed
from threadline.contracts.identity import derived_id, runtime_key
from threadline.domain.time import workday
from threadline.llm.client import ClaudeClient, Fatal, NotConfigured
from threadline.log.store import ContentStore
from threadline.projections.day import Request

FALLBACK_MODEL = "fallback:rules-v1"


class OutputCache(Protocol):
    def get(self, request_hash: str) -> tuple[str, str] | None: ...  # (output hash, model used)

    def put(self, request_hash: str, output_hash: str, model_used: str) -> None: ...


class Runner:
    def __init__(
        self,
        client: ClaudeClient,
        content: ContentStore,
        cache: OutputCache,
        settings: RuntimeSettings,
        clock: Callable[[], datetime] | None = None,
        projects: Callable[[list[str]], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.client, self.content, self.cache, self.settings = client, content, cache, settings
        self.clock = clock or (lambda: datetime.now(UTC))
        # Finds the folders a planning run may read. None: it reads nothing.
        self.projects = projects or (lambda roots: [])

    def execute(self, req: Request) -> Event | None:
        analyzer: Any = ANALYZERS.get(req.analyzer)
        if analyzer is None:
            return self._failed(req, f"unknown analyzer {req.analyzer}")
        data: dict[str, Any] = json.loads(req.input_json)
        research = bool(getattr(analyzer, "research", False))
        # Each request is its own run, never served from another request's output.
        own_run = research or bool(getattr(analyzer, "per_request", False))
        if research:
            data = {**data, "projects": self.projects(list(data.get("roots", [])))}
        template, prompt_hash = versioned.prompt(analyzer.name, analyzer.prompt)
        llm_req = analyzer.render(data, template, self.content.get)
        model = self.client.model_for(llm_req.role)
        request_hash = hashlib.sha256(
            json.dumps(
                [model, llm_req.effort, llm_req.max_tokens, llm_req.system, llm_req.user, analyzer.output.__name__]
                # What a reading run finds depends on the code as it is now, not only on the
                # prompt, so each logged request is its own run. Retrying the same request
                # after a crash still reuses its stored output.
                + ([list(llm_req.tools), list(llm_req.dirs), req.request_id] if own_run else [])
            ).encode()
        ).hexdigest()

        tokens: tuple[int | None, int | None, int | None] = (None, None, None)
        cached = self.cache.get(request_hash)
        if cached is not None and (raw := self.content.get(cached[0])) is not None:
            output, model_used = analyzer.output.model_validate_json(raw), cached[1]
        else:
            try:
                if not self.client.available():
                    raise NotConfigured("no credentials")
                done = self.client.complete(llm_req, analyzer.output)
                output, model_used = done.output, done.model_used
                tokens = (done.input_tokens, done.output_tokens, done.latency_ms)
                self.cache.put(request_hash, self.content.put(done.raw.encode()), model_used)
            except NotConfigured:
                fb = analyzer.fallback(data)
                if fb is None:
                    return None  # waits for credentials; resumed later
                output, model_used = fb, FALLBACK_MODEL
                self.cache.put(request_hash, self.content.put(fb.model_dump_json().encode()), model_used)
            except Fatal as exc:
                return self._failed(req, str(exc))

        payload = analyzer.to_payload(req.request_id, req.subject, output)
        if model_used == FALLBACK_MODEL and "basic" in type(payload).model_fields:
            payload = payload.model_copy(update={"basic": True})
        prov = LLMProvenance(
            analyzer=analyzer.name,
            prompt_id=f"analyzers/{analyzer.name}",
            prompt_version=analyzer.prompt,
            prompt_hash=prompt_hash,
            model_requested=model,
            model_used=model_used,
            params=(("effort", llm_req.effort), ("max_tokens", str(llm_req.max_tokens))),
            request_hash=request_hash,
            output_hash=hashlib.sha256(output.model_dump_json().encode()).hexdigest(),
            read_revisions=req.read_revisions,
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            latency_ms=tokens[2],
        )
        now = self.clock()
        return Event.of(
            payload,
            id=derived_id("interpretation", req.request_id),
            source_key=f"interpretation:{req.request_id}",
            occurred_at=now,
            day=req.workday,
            source=Source(component=f"analyzer.{analyzer.name}", version=analyzer.prompt, channel=Channel.INTERNAL),
            caused_by=(UUID(req.request_id),),
            llm=prov,
        )

    def _failed(self, req: Request, error: str) -> Event:
        now = self.clock()
        return Event.of(
            AnalysisFailed(request_id=req.request_id, analyzer=req.analyzer, error=error[:500]),
            id=derived_id("analysis.failed", req.request_id),
            source_key=runtime_key("analysis_failed", req.request_id),
            occurred_at=now,
            day=workday(now, self.settings.tz, self.settings.day_boundary_hour),
            source=Source(component="llm.runner", version="1", channel=Channel.INTERNAL),
            caused_by=(UUID(req.request_id),),
        )
