"""확장 세션 loopback 수신기 — 토큰·Origin·Host·크기·허용 쿠키·원자적 0600 저장."""

from __future__ import annotations

import http.client
import json
import os
import stat
import threading
import time
from pathlib import Path

import pytest

from components.session import receiver

EXT_ORIGIN = "chrome-extension://" + "a" * 32


def payload(now: float | None = None, **overrides: object) -> dict:
    expiry = int((now if now is not None else time.time()) + 3600)
    body: dict = {
        "schema": 1,
        "capturedAt": "2026-12-24T22:30:00+09:00",
        "cookies": [
            {"name": "NID_AUT", "value": "secret-aut", "domain": ".naver.com", "path": "/",
             "secure": True, "httpOnly": True, "session": False, "expirationDate": expiry},
            {"name": "NID_SES", "value": "secret-ses", "domain": ".naver.com", "path": "/",
             "secure": True, "httpOnly": True, "session": True},
        ],
    }
    body.update(overrides)
    return body


@pytest.fixture()
def server(tmp_path: Path):
    token_file = tmp_path / "receiver-token"
    session_file = tmp_path / "session" / "storage_state.json"
    token = receiver.rotate_token(token_file)
    srv = receiver.make_server(0, session_path=session_file, token_file=token_file)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield {"server": srv, "port": srv.port, "token": token, "token_file": token_file, "session_file": session_file}
    finally:
        srv.shutdown()
        srv.server_close()


def request(info: dict, method: str, path: str, *, body: bytes | None = None, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", info["port"], timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        raw = response.read()
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            data = {"raw": raw.decode("utf-8", "replace")}
        return response.status, data, dict(response.getheaders())
    finally:
        conn.close()


def auth_headers(info: dict, *, origin: str = EXT_ORIGIN, token: str | None = None) -> dict:
    return {
        "Content-Type": "application/json",
        "Origin": origin,
        "Authorization": "Bearer " + (token if token is not None else info["token"]),
    }


def post_session(info: dict, body: dict, **kwargs):
    raw = json.dumps(body).encode("utf-8")
    return request(info, "POST", "/v1/session", body=raw, headers=auth_headers(info, **kwargs))


def test_health_needs_no_token(server) -> None:
    status, data, _ = request(server, "GET", "/v1/health")
    assert status == 200
    assert data == {"ok": True, "service": "nbcomponents-session-receiver"}


def test_valid_delivery_saves_atomic_0600_and_never_echoes_values(server) -> None:
    status, data, _ = post_session(server, payload())
    assert status == 200, data
    assert data["ok"] is True and data["hasLogin"] is True
    assert data["names"] == ["NID_AUT", "NID_SES"]
    assert data["expiresAt"]
    body_text = json.dumps(data)
    assert "secret-aut" not in body_text and "secret-ses" not in body_text

    session_file: Path = server["session_file"]
    assert session_file.exists()
    if os.name != "nt":
        assert stat.S_IMODE(session_file.stat().st_mode) == 0o600
    stored = json.loads(session_file.read_text(encoding="utf-8"))
    assert [c["name"] for c in stored["cookies"]] == ["NID_AUT", "NID_SES"]
    assert all(c["domain"] == ".naver.com" and c["path"] == "/" for c in stored["cookies"])
    assert not [p for p in session_file.parent.iterdir() if p.name.endswith(".tmp")]


def test_wrong_or_missing_token_is_401(server) -> None:
    status, data, _ = post_session(server, payload(), token="wrong-token")
    assert status == 401 and data["code"] == "RECEIVER_AUTH_FAILED"
    raw = json.dumps(payload()).encode()
    headers = auth_headers(server)
    headers.pop("Authorization")
    status, data, _ = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 401 and data["code"] == "RECEIVER_AUTH_FAILED"
    assert not server["session_file"].exists()


def test_web_page_origin_is_rejected(server) -> None:
    for origin in ("https://evil.example", "http://127.0.0.1:8766", "", "chrome-extension://short", "null"):
        status, data, _ = post_session(server, payload(), origin=origin)
        assert status == 403, (origin, data)
        assert data["code"] == "RECEIVER_AUTH_FAILED"
    assert not server["session_file"].exists()


def test_bad_host_header_is_rejected(server) -> None:
    raw = json.dumps(payload()).encode()
    headers = auth_headers(server)
    headers["Host"] = f"evil.example:{server['port']}"
    status, data, _ = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 403 and data["code"] == "RECEIVER_AUTH_FAILED"


def test_oversized_body_is_413_and_wrong_content_type_400(server) -> None:
    big = payload()
    big["cookies"][0]["value"] = "x" * (receiver.MAX_BODY_BYTES + 10)
    status, data, _ = post_session(server, big)
    assert status == 413 and data["code"] == "RECEIVER_BAD_PAYLOAD"
    raw = json.dumps(payload()).encode()
    headers = auth_headers(server)
    headers["Content-Type"] = "text/plain"
    status, data, _ = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 400 and data["code"] == "RECEIVER_BAD_PAYLOAD"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update({"schema": 2}),
        lambda b: b["cookies"].pop(),  # NID_SES 빠짐
        lambda b: b["cookies"].append({"name": "NID_JST", "value": "x", "domain": ".naver.com", "path": "/"}),
        lambda b: b["cookies"][0].update({"name": "NID_JST"}),
        lambda b: b["cookies"][0].update({"domain": "evil.com"}),
        lambda b: b["cookies"][0].update({"path": "/foo"}),
        lambda b: b["cookies"][0].update({"value": ""}),
        lambda b: b["cookies"][0].update({"expirationDate": time.time() - 10}),
        lambda b: b["cookies"].append(dict(b["cookies"][0])),  # 중복
        lambda b: b.update({"cookies": "nope"}),
    ],
)
def test_bad_payloads_are_400(server, mutate) -> None:
    body = payload()
    mutate(body)
    status, data, _ = post_session(server, body)
    assert status == 400, (body, data)
    assert data["code"] == "RECEIVER_BAD_PAYLOAD"
    assert "secret-aut" not in json.dumps(data)
    assert not server["session_file"].exists()


def test_options_preflight_only_for_extension_origin(server) -> None:
    headers = {"Origin": EXT_ORIGIN, "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "authorization, content-type"}
    status, _, response_headers = request(server, "OPTIONS", "/v1/session", headers=headers)
    assert status == 204
    assert response_headers.get("Access-Control-Allow-Origin") == EXT_ORIGIN
    assert "authorization" in response_headers.get("Access-Control-Allow-Headers", "").lower()
    status, _, _ = request(server, "OPTIONS", "/v1/session", headers={"Origin": "https://evil.example"})
    assert status == 403


def test_unknown_paths_are_404(server) -> None:
    status, data, _ = request(server, "GET", "/v1/nope")
    assert status == 404 and data["code"] == "NOT_FOUND"
    raw = json.dumps(payload()).encode()
    status, data, _ = request(server, "POST", "/v1/other", body=raw, headers=auth_headers(server))
    assert status == 404


def test_rotate_token_invalidates_old_one(server) -> None:
    new_token = receiver.rotate_token(server["token_file"])
    assert new_token != server["token"]
    status, data, _ = post_session(server, payload(), token=server["token"])
    assert status == 401
    status, data, _ = post_session(server, payload(), token=new_token)
    assert status == 200
    if os.name != "nt":
        assert stat.S_IMODE(server["token_file"].stat().st_mode) == 0o600


def test_ensure_token_creates_once(tmp_path: Path) -> None:
    token_file = tmp_path / "tok"
    token, created = receiver.ensure_token(token_file)
    assert created is True and len(token) >= 32
    token2, created2 = receiver.ensure_token(token_file)
    assert created2 is False and token2 == token
