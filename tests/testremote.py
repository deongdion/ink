"""원격 세션 조회 — ``session.fetch(url, token, blog=None)`` (stdlib urllib, 네트워크 없이 스텁)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from components import session
from components.errors import DENIED, MISSING, UNREACHABLE
from components.session import remote

BASE = "https://ink.bloub.app"


def answer(**overrides: object) -> dict:
    body: dict = {
        "ok": True,
        "valid": True,
        "names": ["NID_AUT", "NID_SES"],
        "blog": "default",
        "updated": "2026-12-25T00:00:00.000Z",
        "state": {
            "cookies": [
                {"name": "NID_AUT", "value": "secretaut", "domain": ".naver.com", "path": "/",
                 "expires": -1, "httpOnly": True, "secure": True},
                {"name": "NID_SES", "value": "secretses", "domain": ".naver.com", "path": "/",
                 "expires": -1, "httpOnly": True, "secure": True},
                {"name": "OTHER", "value": "dropme", "domain": ".naver.com", "path": "/"},
            ],
            "origins": [],
        },
    }
    body.update(overrides)
    return body


class Fake:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self.body = body
        self.status = status

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def stub(monkeypatch, body=None, status: int = 200, error: Exception | None = None) -> dict:
    seen: dict = {}

    def fake(request, timeout=None):
        seen["url"] = request.full_url
        seen["headers"] = {key.lower(): value for key, value in request.header_items()}
        seen["method"] = request.get_method()
        if error is not None:
            raise error
        return Fake(json.dumps(body if body is not None else answer()).encode("utf-8"), status)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return seen


def testinformation(monkeypatch, tmp_path) -> None:
    seen = stub(monkeypatch)
    state = session.fetch(BASE, "devicetoken")
    assert seen["url"] == BASE + "/session"
    assert seen["method"] == "GET"
    assert seen["headers"]["authorization"] == "Bearer devicetoken"
    assert seen["headers"]["user-agent"].startswith("Mozilla/5.0")

    # Store 포맷 호환 — 저장·조회·판정이 그대로 된다
    assert session.live(state) is True
    saved = session.Store(tmp_path / "state.json").save(state)
    assert [c["name"] for c in json.loads(saved.read_text(encoding="utf-8"))["cookies"]] == ["NID_AUT", "NID_SES"]
    assert "dropme" not in json.dumps(state)


def testcontact(monkeypatch) -> None:
    seen = stub(monkeypatch)
    session.fetch(BASE + "/", "devicetoken", "myblog")
    assert seen["url"] == BASE + "/session?blog=myblog"


def testbusiness(monkeypatch) -> None:
    stub(monkeypatch)
    with pytest.raises(session.Error) as wrong:
        session.fetch("http://example.com", "devicetoken")
    assert wrong.value.exitcode == 2

    with pytest.raises(session.Error) as none:
        session.fetch(BASE, "")
    assert none.value.code == DENIED and none.value.exitcode == 2


def testonline(monkeypatch) -> None:
    stub(monkeypatch, error=urllib.error.HTTPError(BASE + "/session", 401, "denied", {}, None))
    with pytest.raises(session.Error) as denied:
        session.fetch(BASE, "devicetoken")
    assert denied.value.code == DENIED

    stub(monkeypatch, error=urllib.error.HTTPError(BASE + "/session", 404, "missing", {}, None))
    with pytest.raises(session.Error) as missing:
        session.fetch(BASE, "devicetoken")
    assert missing.value.code == MISSING

    stub(monkeypatch, error=urllib.error.HTTPError(BASE + "/session", 500, "boom", {}, None))
    with pytest.raises(session.Error) as crashed:
        session.fetch(BASE, "devicetoken")
    assert crashed.value.code == "corrupt"


def testservices(monkeypatch) -> None:
    stub(monkeypatch, error=urllib.error.URLError("offline"))
    with pytest.raises(session.Error) as offline:
        session.fetch(BASE, "devicetoken")
    assert offline.value.code == UNREACHABLE


def testsome(monkeypatch) -> None:
    body = answer()
    body["state"]["cookies"] = [body["state"]["cookies"][0]]  # NID_SES 빠짐
    stub(monkeypatch, body=body)
    with pytest.raises(session.Error) as missing:
        session.fetch(BASE, "devicetoken")
    assert missing.value.code == MISSING

    stub(monkeypatch, body={"ok": True})
    with pytest.raises(session.Error) as corrupt:
        session.fetch(BASE, "devicetoken")
    assert corrupt.value.code == "corrupt"


def testvalue(monkeypatch) -> None:
    stub(monkeypatch, error=urllib.error.HTTPError(BASE + "/session", 401, "denied", {}, None))
    with pytest.raises(session.Error) as denied:
        session.fetch(BASE, "topsecretdevicetoken")
    text = str(denied.value)
    assert "topsecretdevicetoken" not in text
    assert "secretaut" not in text and "secretses" not in text
    assert remote.BASE == BASE
