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

EXTORIGIN = "chrome-extension://" + "a" * 32


def payload(now: float | None = None, **overrides: object) -> dict:
    expiry = int((now if now is not None else time.time()) + 3600)
    body: dict = {
        "schema": 1,
        "captured": "2026-12-24T22:30:00+09:00",
        "cookies": [
            {"name": "NID_AUT", "value": "secretaut", "domain": ".naver.com", "path": "/",
             "secure": True, "httpOnly": True, "session": False, "expirationDate": expiry},
            {"name": "NID_SES", "value": "secretses", "domain": ".naver.com", "path": "/",
             "secure": True, "httpOnly": True, "session": True},
        ],
    }
    body.update(overrides)
    return body


@pytest.fixture()
def server(tmp_path: Path):
    path = tmp_path / "token"
    session = tmp_path / "session" / "state.json"
    token = receiver.rotate(path)
    srv = receiver.make(0, session=session, token=path)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield {"server": srv, "port": srv.port, "token": token, "path": path, "session": session}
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


def auth(info: dict, *, origin: str = EXTORIGIN, token: str | None = None) -> dict:
    return {
        "Content-Type": "application/json",
        "Origin": origin,
        "Authorization": "Bearer " + (token if token is not None else info["token"]),
    }


def postsession(info: dict, body: dict, **kwargs):
    raw = json.dumps(body).encode("utf-8")
    return request(info, "POST", "/v1/session", body=raw, headers=auth(info, **kwargs))


def testinformation(server) -> None:
    status, data, unused = request(server, "GET", "/v1/health")
    assert status == 200
    assert data == {"ok": True, "service": "receiver"}


def testcontact(server) -> None:
    status, data, unused = postsession(server, payload())
    assert status == 200, data
    assert data["ok"] is True and data["valid"] is True
    assert data["names"] == ["NID_AUT", "NID_SES"]
    assert data["expires"]
    bodytext = json.dumps(data)
    assert "secretaut" not in bodytext and "secretses" not in bodytext

    session: Path = server["session"]
    assert session.exists()
    if os.name != "nt":
        assert stat.S_IMODE(session.stat().st_mode) == 0o600
    stored = json.loads(session.read_text(encoding="utf-8"))
    assert [c["name"] for c in stored["cookies"]] == ["NID_AUT", "NID_SES"]
    assert all(c["domain"] == ".naver.com" and c["path"] == "/" for c in stored["cookies"])
    assert not [p for p in session.parent.iterdir() if p.name.endswith(".tmp")]


def testbusiness(server) -> None:
    status, data, unused = postsession(server, payload(), token="wrongtoken")
    assert status == 401 and data["code"] == "denied"
    raw = json.dumps(payload()).encode()
    headers = auth(server)
    headers.pop("Authorization")
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 401 and data["code"] == "denied"
    assert not server["session"].exists()


def testonline(server) -> None:
    for origin in ("https://evil.example", "http://127.0.0.1:8766", "", "chrome-extension://short", "null"):
        status, data, unused = postsession(server, payload(), origin=origin)
        assert status == 403, (origin, data)
        assert data["code"] == "denied"
    assert not server["session"].exists()


def testservices(server) -> None:
    raw = json.dumps(payload()).encode()
    headers = auth(server)
    headers["Host"] = f"evil.example:{server['port']}"
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 403 and data["code"] == "denied"


def testsome(server) -> None:
    big = payload()
    big["cookies"][0]["value"] = "x" * (receiver.BODY + 10)
    status, data, unused = postsession(server, big)
    assert status == 413 and data["code"] == "corrupt"
    raw = json.dumps(payload()).encode()
    headers = auth(server)
    headers["Content-Type"] = "text/plain"
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 400 and data["code"] == "corrupt"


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
def testclick(server, mutate) -> None:
    body = payload()
    mutate(body)
    status, data, unused = postsession(server, body)
    assert status == 400, (body, data)
    assert data["code"] == "corrupt"
    assert "secretaut" not in json.dumps(data)
    assert not server["session"].exists()


def testorigin(server) -> None:
    headers = {"Origin": EXTORIGIN, "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "authorization, content-type"}
    status, unused, replies = request(server, "OPTIONS", "/v1/session", headers=headers)
    assert status == 204
    assert replies.get("Access-Control-Allow-Origin") == EXTORIGIN
    assert "authorization" in replies.get("Access-Control-Allow-Headers", "").lower()
    status, unused, unused = request(server, "OPTIONS", "/v1/session", headers={"Origin": "https://evil.example"})
    assert status == 403


def testservice(server) -> None:
    status, data, unused = request(server, "GET", "/v1/nope")
    assert status == 404 and data["code"] == "unknown"
    raw = json.dumps(payload()).encode()
    status, data, unused = request(server, "POST", "/v1/other", body=raw, headers=auth(server))
    assert status == 404


def testfind(server) -> None:
    rotated = receiver.rotate(server["path"])
    assert rotated != server["token"]
    status, data, unused = postsession(server, payload(), token=server["token"])
    assert status == 401
    status, data, unused = postsession(server, payload(), token=rotated)
    assert status == 200
    if os.name != "nt":
        assert stat.S_IMODE(server["path"].stat().st_mode) == 0o600


def testcreate(tmp_path: Path) -> None:
    path = tmp_path / "tok"
    token, created = receiver.ensure(path)
    assert created is True and len(token) >= 32
    token2, created2 = receiver.ensure(path)
    assert created2 is False and token2 == token


def testalias(server) -> None:
    """새 확장은 PUT /session — 옛 POST /v1/session 도 그대로 받는다."""
    raw = json.dumps(payload()).encode("utf-8")
    status, data, unused = request(server, "PUT", "/session", body=raw, headers=auth(server))
    assert status == 200, data
    assert data["ok"] is True and data["valid"] is True
    assert data["names"] == ["NID_AUT", "NID_SES"]
    assert server["session"].exists()
    assert "secretaut" not in json.dumps(data)

    status, unused, replies = request(
        server, "OPTIONS", "/session",
        headers={"Origin": EXTORIGIN, "Access-Control-Request-Method": "PUT"},
    )
    assert status == 204
    assert replies.get("Access-Control-Allow-Origin") == EXTORIGIN
    assert "PUT" in replies.get("Access-Control-Allow-Methods", "")

    status, data, unused = postsession(server, payload(), token="wrongtoken")
    assert status == 401 and data["code"] == "denied"
