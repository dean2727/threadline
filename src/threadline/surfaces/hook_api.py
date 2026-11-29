"""The daemon's Unix-socket API: hook ingest, health, and import.

Handlers read the request body, then call the service synchronously. Because
nothing is awaited between normalizing an observation and committing its step,
each step is atomic with respect to every other request.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)


class HookService(Protocol):
    def handle_hook(self, harness: str, body: dict[str, Any]) -> dict[str, Any] | None: ...

    def health(self) -> dict[str, Any]: ...

    def import_claude_code(self, source_dir: str) -> Any: ...

    def act(self, action: dict[str, Any], via: str = "ui") -> Any: ...


def create_app(service: HookService) -> FastAPI:
    app = FastAPI(title="threadline", docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/v1/hooks/{harness}")
    async def hook(harness: str, request: Request) -> JSONResponse:
        try:
            body = await request.json()
            reply = service.handle_hook(harness, body)
        except Exception:
            log.exception("hook ingest failed")
            return JSONResponse({"error": "ingest failed"}, status_code=503)  # the shim spools it
        return JSONResponse({"hook_output": reply})

    @app.post("/v1/act")
    async def act(request: Request) -> JSONResponse:
        from threadline.adapters.user import BadAction

        body = await request.json()
        try:
            service.act(body, via="cli")
        except BadAction as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"ok": True})

    @app.get("/v1/health")
    async def health() -> dict[str, Any]:
        return service.health()

    @app.post("/v1/import/claude-code")
    async def import_claude_code(request: Request) -> dict[str, Any]:
        body = await request.json()
        totals = {"files": 0, "events_new": 0, "events_known": 0, "skipped_lines": 0}
        for result in service.import_claude_code(str(body["source_dir"])):
            totals["files"] += 1
            totals["events_new"] += result.new
            totals["events_known"] += result.known
            totals["skipped_lines"] += result.skipped_lines
            await asyncio.sleep(0)  # let hooks through between files
        return totals

    return app
