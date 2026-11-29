"""The browser API, on loopback TCP.

Any web page can send requests to localhost, so this side checks the Host
header (against DNS rebinding), the Origin of every write, and a token. The
token reaches the browser once, through ``threadline open``, and is kept in an
HttpOnly, SameSite=Strict cookie.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from threadline.adapters.user import BadAction
from threadline.contracts.views import TodayView

log = logging.getLogger(__name__)
COOKIE = "threadline_token"
DIST = Path(__file__).resolve().parents[3] / "ui" / "dist"


class UIService(Protocol):
    listeners: list

    def today(self) -> TodayView: ...

    def act(self, action: dict[str, Any], via: str = "ui") -> Any: ...


def create_ui_app(service: UIService, *, token: str, port: int, dist: Path = DIST) -> FastAPI:
    app = FastAPI(title="threadline-ui", docs_url=None, redoc_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts} | {"http://127.0.0.1:5173", "http://localhost:5173"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in hosts and not host.startswith(("127.0.0.1:5173", "localhost:5173")):
            return JSONResponse({"error": "bad host"}, status_code=421)
        path = request.url.path
        if path.startswith("/api/"):
            supplied = request.cookies.get(COOKIE) or request.headers.get("x-threadline-token") or ""
            if not hmac.compare_digest(supplied, token):
                return JSONResponse({"error": "open Threadline with `threadline open`"}, status_code=401)
            origin = request.headers.get("origin")
            if request.method != "GET" and origin is not None and origin not in origins:
                return JSONResponse({"error": "bad origin"}, status_code=403)
        return await call_next(request)

    @app.get("/api/today", response_model=TodayView)
    async def today() -> TodayView:
        return service.today()

    @app.post("/api/act", response_model=TodayView)
    async def act(request: Request) -> Any:
        body = await request.json()
        try:
            service.act(body)
        except BadAction as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return service.today()

    @app.get("/api/events")
    async def events() -> StreamingResponse:
        queue: asyncio.Queue[int] = asyncio.Queue()

        def notify(seq: int) -> None:
            queue.put_nowait(seq)

        service.listeners.append(notify)

        async def stream():
            try:
                yield "retry: 2000\n\n"
                while True:
                    try:
                        seq = await asyncio.wait_for(queue.get(), timeout=20)
                        while not queue.empty():
                            seq = queue.get_nowait()
                        yield f"data: {json.dumps({'seq': seq})}\n\n"
                    except TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                service.listeners.remove(notify)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/login")
    async def login(t: str = "") -> Response:
        if not hmac.compare_digest(t, token):
            return JSONResponse({"error": "bad token"}, status_code=401)
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=60 * 60 * 24 * 365)
        return r

    @app.get("/{path:path}")
    async def static(path: str) -> Response:
        if not dist.is_dir():
            return JSONResponse({"error": "UI not built: run `make ui`"}, status_code=503)
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(dist / "index.html")

    return app
