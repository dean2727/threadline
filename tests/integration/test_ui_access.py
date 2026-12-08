"""The day view opens at a plain URL from this machine's browser, without a
token, while other websites and other host names are refused."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tests.conftest import World
from threadline.runtime.supervise import SRC, UI, _kind
from threadline.surfaces.ui_api import create_ui_app, remote_from

PORT = 47821
URL = f"http://threadline.localhost:{PORT}"


@pytest.fixture
def client(tmp_path):
    w = World(tmp_path, full=True)
    w.service.listeners = []
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    return TestClient(create_ui_app(w.service, token="secret", port=PORT, dist=dist), base_url=URL)


def test_same_origin_reads_and_writes_need_no_token(client):
    assert client.get("/api/today", headers={"sec-fetch-site": "same-origin"}).status_code == 200
    assert client.get("/api/today", headers={"sec-fetch-site": "none"}).status_code == 200  # typed in the address bar
    r = client.post(
        "/api/act",
        json={"action_id": "a1", "type": "intake.started"},
        headers={"origin": URL, "sec-fetch-site": "same-origin"},
    )
    assert r.status_code == 200


def test_other_websites_are_refused(client):
    assert client.get("/api/today", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    r = client.post(
        "/api/act",
        json={"action_id": "a2", "type": "intake.started"},
        headers={"origin": "https://evil.example", "sec-fetch-site": "cross-site"},
    )
    assert r.status_code == 403
    r = client.post("/api/act", json={"action_id": "a3", "type": "intake.started"})  # no origin at all
    assert r.status_code == 403


def test_other_host_names_are_refused(client):
    assert client.get("/api/today", headers={"host": f"evil.example:{PORT}"}).status_code == 421


def test_the_token_still_works_for_scripts(client):
    r = client.post(
        "/api/act", json={"action_id": "a4", "type": "intake.started"}, headers={"x-threadline-token": "secret"}
    )
    assert r.status_code == 200


def test_build_id_changes_when_the_ui_is_rebuilt(client, tmp_path):
    import os
    import time

    first = client.get("/api/build").json()["ui"]
    later = time.time() + 5
    os.utime(tmp_path / "dist" / "index.html", (later, later))
    assert client.get("/api/build").json()["ui"] != first


def test_supervisor_watches_code_and_ui_sources_only():
    assert _kind(str(SRC / "deciders" / "forecaster.py")) == "server"
    assert _kind(str(SRC / "prompts" / "analyzers" / "intent_parser" / "v2.md")) == "server"
    assert _kind(str(UI / "src" / "features" / "Graph.tsx")) == "ui"
    assert _kind(str(UI / "dist" / "index.html")) is None
    assert _kind(str(UI / "node_modules" / "x" / "index.ts")) is None
    assert _kind(str(SRC / "__pycache__" / "x.py")) is None


# --- the phone, over Tailscale --------------------------------------------------------
PHONE = "mac.tail0000.ts.net:8443"
ME = "me@example.com"


@pytest.fixture
def phone(tmp_path):
    w = World(tmp_path, full=True)
    w.service.listeners = []
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    (dist / "manifest.webmanifest").write_text("{}")
    cfg = tmp_path / "phone.json"
    app = create_ui_app(w.service, token="secret", port=PORT, dist=dist, remote=remote_from(cfg))
    return TestClient(app, base_url=f"https://{PHONE}"), cfg


def _on(cfg):
    cfg.write_text(json.dumps({"host": PHONE, "logins": [ME]}))


def test_your_phone_opens_the_page_and_acts_on_it(phone):
    client, cfg = phone
    _on(cfg)
    me = {"tailscale-user-login": ME, "sec-fetch-site": "same-origin"}
    assert client.get("/", headers=me).status_code == 200
    assert client.get("/manifest.webmanifest", headers=me).status_code == 200
    assert client.get("/api/today", headers=me).status_code == 200
    r = client.post(
        "/api/act", json={"action_id": "p1", "type": "intake.started"}, headers={**me, "origin": f"https://{PHONE}"}
    )
    assert r.status_code == 200


def test_the_tailnet_name_is_refused_until_the_phone_is_on(phone):
    client, cfg = phone
    assert client.get("/", headers={"tailscale-user-login": ME}).status_code == 421
    _on(cfg)
    assert client.get("/", headers={"tailscale-user-login": ME}).status_code == 200
    cfg.unlink()  # threadline phone off
    assert client.get("/", headers={"tailscale-user-login": ME}).status_code == 421


def test_requests_without_your_tailnet_login_are_refused(phone):
    """Funnel requests (from the internet) carry no tailnet user; other people's devices carry theirs."""
    client, cfg = phone
    _on(cfg)
    assert client.get("/").status_code == 403
    assert client.get("/api/today", headers={"tailscale-user-login": "someone@else.com"}).status_code == 403


def test_other_sites_still_cant_write_through_the_phone_address(phone):
    client, cfg = phone
    _on(cfg)
    r = client.post(
        "/api/act",
        json={"action_id": "p2", "type": "intake.started"},
        headers={"tailscale-user-login": ME, "origin": "https://evil.example", "sec-fetch-site": "cross-site"},
    )
    assert r.status_code == 403
    r = client.post(
        "/api/act",
        json={"action_id": "p3", "type": "intake.started"},
        headers={"tailscale-user-login": ME, "origin": URL},  # the Mac's own origin isn't the phone's
    )
    assert r.status_code == 403
