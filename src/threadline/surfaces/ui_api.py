"""The browser API, on loopback TCP.

Any web page can send requests to localhost, so this side checks the Host
header (against DNS rebinding), the Origin of every write, and a token. The
token reaches the browser once, through ``threadline open``, and is kept in an
HttpOnly, SameSite=Strict cookie.

The phone reaches the same server through ``tailscale serve`` (``threadline
phone on``). Those requests arrive under this Mac's tailnet name, and Tailscale
adds the signed-in tailnet user, replacing any such header a client sent. Only
the users ``threadline phone on`` recorded are let in under that name, so the
page stays closed if the port is ever opened to the internet with Funnel, whose
requests carry no tailnet user.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from threadline.adapters.user import BadAction
from threadline.contracts.views import ReviewView, TodayView

log = logging.getLogger(__name__)
COOKIE = "threadline_token"
DIST = Path(__file__).resolve().parents[3] / "ui" / "dist"


@dataclass(frozen=True)
class Remote:
    """Access from your other devices over Tailscale."""

    host: str  # as the browser sends it, e.g. mac.tailnet.ts.net:8443
    logins: frozenset[str]  # tailnet users let in


def remote_from(path: Path) -> Callable[[], Remote | None]:
    """Reads ``phone.json`` again whenever it changes, so turning the phone on
    or off needs no restart."""
    cache: dict[str, Any] = {"key": None, "value": None}

    def load() -> Remote | None:
        try:
            st = path.stat()
        except FileNotFoundError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        if cache["key"] != key:
            try:
                data = json.loads(path.read_text())
                cache["value"] = Remote(host=data["host"], logins=frozenset(data["logins"]))
            except OSError, ValueError, KeyError, TypeError:
                log.warning("ignoring unreadable %s", path)
                cache["value"] = None
            cache["key"] = key
        return cache["value"]

    return load


class UIService(Protocol):
    listeners: list

    def today(self) -> TodayView: ...

    def act(self, action: dict[str, Any], via: str = "ui") -> Any: ...

    def review(self, days: int = 7) -> ReviewView: ...


def create_ui_app(
    service: UIService,
    *,
    token: str,
    port: int,
    dist: Path = DIST,
    remote: Callable[[], Remote | None] = lambda: None,
) -> FastAPI:
    app = FastAPI(title="threadline-ui", docs_url=None, redoc_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"threadline.localhost:{port}"}
    dev = ("127.0.0.1:5173", "localhost:5173", "threadline.localhost:5173")
    origins = {f"http://{h}" for h in (*hosts, *dev)}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Loopback only, and only under names that mean this machine: a page
        # elsewhere can't reach this through DNS rebinding.
        host = request.headers.get("host", "")
        allowed = origins
        r = remote()
        if r is not None and host == r.host:
            if request.headers.get("tailscale-user-login") not in r.logins:
                return JSONResponse({"error": "only your own tailnet devices can open this"}, status_code=403)
            allowed = {f"https://{r.host}"}
        elif host not in hosts and host not in dev:
            return JSONResponse({"error": "bad host"}, status_code=421)
        if request.url.path.startswith("/api/"):
            supplied = request.cookies.get(COOKIE) or request.headers.get("x-threadline-token") or ""
            if not hmac.compare_digest(supplied, token):
                # No token needed from this machine's own browser tabs. Other
                # websites are refused: browsers mark their requests cross-site,
                # and writes from another origin are rejected.
                site = request.headers.get("sec-fetch-site")
                origin = request.headers.get("origin")
                if site is not None and site not in ("same-origin", "none"):
                    return JSONResponse({"error": "cross-site request refused"}, status_code=403)
                if request.method != "GET" and (origin is None or origin not in allowed):
                    return JSONResponse({"error": "bad origin"}, status_code=403)
        return await call_next(request)

    @app.get("/api/build")
    async def build() -> dict[str, str]:
        """Which UI build is on disk; open pages reload when it changes."""
        index = dist / "index.html"
        return {"ui": str(index.stat().st_mtime_ns) if index.exists() else "none"}

    @app.get("/api/today", response_model=TodayView)
    async def today() -> TodayView:
        return service.today()

    @app.get("/api/review", response_model=ReviewView)
    async def review(days: int = 7) -> ReviewView:
        return service.review(days)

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
