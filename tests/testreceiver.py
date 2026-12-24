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
        "capturedAt": "2026-12-24T22:30:00+09:00",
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
    tokenfile = tmp_path / "receivertoken"
    sessionfile = tmp_path / "session" / "state.json"
    token = receiver.rotatetoken(tokenfile)
    srv = receiver.makeserver(0, sessionpath=sessionfile, tokenfile=tokenfile)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield {"server": srv, "port": srv.port, "token": token, "tokenfile": tokenfile, "sessionfile": sessionfile}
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


def authheaders(info: dict, *, origin: str = EXTORIGIN, token: str | None = None) -> dict:
    return {
        "Content-Type": "application/json",
        "Origin": origin,
        "Authorization": "Bearer " + (token if token is not None else info["token"]),
    }


def postsession(info: dict, body: dict, **kwargs):
    raw = json.dumps(body).encode("utf-8")
    return request(info, "POST", "/v1/session", body=raw, headers=authheaders(info, **kwargs))


def testhealthneedsnotoken(server) -> None:
    status, data, unused = request(server, "GET", "/v1/health")
    assert status == 200
    assert data == {"ok": True, "service": "nbcomponentssessionreceiver"}


def testvaliddeliverysavesatomic0600andneverechoesvalues(server) -> None:
    status, data, unused = postsession(server, payload())
    assert status == 200, data
    assert data["ok"] is True and data["hasLogin"] is True
    assert data["names"] == ["NID_AUT", "NID_SES"]
    assert data["expiresAt"]
    bodytext = json.dumps(data)
    assert "secretaut" not in bodytext and "secretses" not in bodytext

    sessionfile: Path = server["sessionfile"]
    assert sessionfile.exists()
    if os.name != "nt":
        assert stat.S_IMODE(sessionfile.stat().st_mode) == 0o600
    stored = json.loads(sessionfile.read_text(encoding="utf-8"))
    assert [c["name"] for c in stored["cookies"]] == ["NID_AUT", "NID_SES"]
    assert all(c["domain"] == ".naver.com" and c["path"] == "/" for c in stored["cookies"])
    assert not [p for p in sessionfile.parent.iterdir() if p.name.endswith(".tmp")]


def testwrongormissingtokenis401(server) -> None:
    status, data, unused = postsession(server, payload(), token="wrongtoken")
    assert status == 401 and data["code"] == "RECEIVERAUTHFAILED"
    raw = json.dumps(payload()).encode()
    headers = authheaders(server)
    headers.pop("Authorization")
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 401 and data["code"] == "RECEIVERAUTHFAILED"
    assert not server["sessionfile"].exists()


def testwebpageoriginisrejected(server) -> None:
    for origin in ("https://evil.example", "http://127.0.0.1:8766", "", "chrome-extension://short", "null"):
        status, data, unused = postsession(server, payload(), origin=origin)
        assert status == 403, (origin, data)
        assert data["code"] == "RECEIVERAUTHFAILED"
    assert not server["sessionfile"].exists()


def testbadhostheaderisrejected(server) -> None:
    raw = json.dumps(payload()).encode()
    headers = authheaders(server)
    headers["Host"] = f"evil.example:{server['port']}"
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 403 and data["code"] == "RECEIVERAUTHFAILED"


def testoversizedbodyis413andwrongcontenttype400(server) -> None:
    big = payload()
    big["cookies"][0]["value"] = "x" * (receiver.MAXBODYBYTES + 10)
    status, data, unused = postsession(server, big)
    assert status == 413 and data["code"] == "RECEIVERBADPAYLOAD"
    raw = json.dumps(payload()).encode()
    headers = authheaders(server)
    headers["Content-Type"] = "text/plain"
    status, data, unused = request(server, "POST", "/v1/session", body=raw, headers=headers)
    assert status == 400 and data["code"] == "RECEIVERBADPAYLOAD"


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
def testbadpayloadsare400(server, mutate) -> None:
    body = payload()
    mutate(body)
    status, data, unused = postsession(server, body)
    assert status == 400, (body, data)
    assert data["code"] == "RECEIVERBADPAYLOAD"
    assert "secretaut" not in json.dumps(data)
    assert not server["sessionfile"].exists()


def testoptionspreflightonlyforextensionorigin(server) -> None:
    headers = {"Origin": EXTORIGIN, "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "authorization, content-type"}
    status, unused, responseheaders = request(server, "OPTIONS", "/v1/session", headers=headers)
    assert status == 204
    assert responseheaders.get("Access-Control-Allow-Origin") == EXTORIGIN
    assert "authorization" in responseheaders.get("Access-Control-Allow-Headers", "").lower()
    status, unused, unused = request(server, "OPTIONS", "/v1/session", headers={"Origin": "https://evil.example"})
    assert status == 403


def testunknownpathsare404(server) -> None:
    status, data, unused = request(server, "GET", "/v1/nope")
    assert status == 404 and data["code"] == "NOTFOUND"
    raw = json.dumps(payload()).encode()
    status, data, unused = request(server, "POST", "/v1/other", body=raw, headers=authheaders(server))
    assert status == 404


def testrotatetokeninvalidatesoldone(server) -> None:
    newtoken = receiver.rotatetoken(server["tokenfile"])
    assert newtoken != server["token"]
    status, data, unused = postsession(server, payload(), token=server["token"])
    assert status == 401
    status, data, unused = postsession(server, payload(), token=newtoken)
    assert status == 200
    if os.name != "nt":
        assert stat.S_IMODE(server["tokenfile"].stat().st_mode) == 0o600


def testensuretokencreatesonce(tmp_path: Path) -> None:
    tokenfile = tmp_path / "tok"
    token, created = receiver.ensuretoken(tokenfile)
    assert created is True and len(token) >= 32
    token2, created2 = receiver.ensuretoken(tokenfile)
    assert created2 is False and token2 == token
