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


# ---------------------------------------------------------------------------
# v0.4.0 — 구간 코드 클레임(session.claim) · refresh=True
# ---------------------------------------------------------------------------

def claimed(**overrides: object) -> dict:
    body: dict = {
        "ok": True,
        "id": "9f2c4d5e6a7b8c9d",
        "token": "agent-token-value-0123456789abcdefghijklmnopqrstuvwxyz",
        "user": "myblog",
        "device": "agent",
        "role": "agent",
        "blog": "myblog",
        "nick": "지원",
        "created": "2026-12-25T00:00:00.000Z",
    }
    body.update(overrides)
    return body


def post(monkeypatch, body=None, status: int = 200, error: Exception | None = None) -> dict:
    seen: dict = {}

    def fake(request, timeout=None):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["headers"] = {key.lower(): value for key, value in request.header_items()}
        seen["data"] = json.loads((request.data or b"{}").decode("utf-8"))
        seen["timeout"] = timeout
        if error is not None:
            raise error
        return Fake(json.dumps(body if body is not None else claimed()).encode("utf-8"), status)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return seen


def testclaim(monkeypatch) -> None:
    seen = post(monkeypatch)
    result = session.claim("482913")
    assert seen["url"] == BASE + "/pair/claim"
    assert seen["method"] == "POST"
    assert seen["data"] == {"code": "482913", "device": "agent"}
    assert "authorization" not in seen["headers"]
    assert seen["headers"]["user-agent"].startswith("Mozilla/5.0")
    assert seen["headers"]["content-type"] == "application/json"
    assert result["token"] == claimed()["token"]
    assert result["blog"] == "myblog" and result["user"] == "myblog" and result["nick"] == "지원"
    assert result["role"] == "agent" and result["device"] == "agent"

    seen2 = post(monkeypatch)
    other = session.claim(" 123456 ", BASE + "/", device="laptop")
    assert seen2["data"] == {"code": "123456", "device": "laptop"}
    assert other["token"]
    assert other["device"] == "agent"  # 응답의 device 를 쓴다


def testclaiminput(monkeypatch) -> None:
    seen = post(monkeypatch)
    with pytest.raises(session.Error) as short:
        session.claim("12345")
    assert short.value.exitcode == 2
    with pytest.raises(session.Error):
        session.claim("abcdef")
    with pytest.raises(session.Error):
        session.claim("")
    assert "url" not in seen  # 잘못된 코드는 서버에 묻지 않는다
    with pytest.raises(session.Error) as wrong:
        session.claim("482913", "http://example.com")
    assert wrong.value.exitcode == 2


def testclaimonline(monkeypatch) -> None:
    import io

    detail = json.dumps({"ok": False, "code": "pair", "error": "코드가 맞지 않거나 만료됐어요 — 새 코드를 받아 주세요"}).encode("utf-8")
    post(monkeypatch, error=urllib.error.HTTPError(BASE + "/pair/claim", 400, "bad", {}, io.BytesIO(detail)))
    with pytest.raises(session.Error) as pair:
        session.claim("482913")
    assert "만료" in str(pair.value)
    assert pair.value.code == DENIED

    post(monkeypatch, error=urllib.error.HTTPError(BASE + "/pair/claim", 429, "limit", {}, io.BytesIO(b"{}")))
    with pytest.raises(session.Error) as limit:
        session.claim("482913")
    assert limit.value.code == "limit"

    post(monkeypatch, error=urllib.error.HTTPError(BASE + "/pair/claim", 500, "boom", {}, None))
    with pytest.raises(session.Error) as crashed:
        session.claim("482913")
    assert crashed.value.code == "corrupt"

    post(monkeypatch, error=urllib.error.URLError("offline"))
    with pytest.raises(session.Error) as offline:
        session.claim("482913")
    assert offline.value.code == UNREACHABLE

    post(monkeypatch, body={"ok": True, "blog": "myblog"})  # 토큰 없음
    with pytest.raises(session.Error) as missing:
        session.claim("482913")
    assert missing.value.code == "corrupt"

    post(monkeypatch, body={"ok": True, "token": "short"})
    with pytest.raises(session.Error):
        session.claim("482913")


def testclaimvalue(monkeypatch) -> None:
    import io

    secret = "agent-token-topsecret-0123456789abcdefghijklmnopqrstuvwxyz"
    post(monkeypatch, error=urllib.error.HTTPError(BASE + "/pair/claim", 400, "bad", {},
                                                   io.BytesIO(b'{"ok":false,"error":"no"}')))
    with pytest.raises(session.Error) as denied:
        session.claim("482913")
    assert secret not in str(denied.value)
    assert secret not in repr(denied.value)


def testrefresh(monkeypatch) -> None:
    seen = stub(monkeypatch)
    session.fetch(BASE, "devicetoken", refresh=True)
    assert seen["url"] == BASE + "/session?refresh=1"

    seen = stub(monkeypatch)
    session.fetch(BASE, "devicetoken", "myblog", refresh=True)
    assert seen["url"] == BASE + "/session?blog=myblog&refresh=1"

    seen = stub(monkeypatch)
    session.fetch(BASE, "devicetoken", "myblog", refresh=False)
    assert seen["url"] == BASE + "/session?blog=myblog"

    seen = stub(monkeypatch)
    session.fetch(BASE, "devicetoken")
    assert seen["url"] == BASE + "/session"


def testrefreshsource(monkeypatch) -> None:
    body = answer(source="live")
    stub(monkeypatch, body=body)
    state = session.fetch(BASE, "devicetoken", refresh=True)
    assert session.live(state) is True

    cached = answer(source="cache")
    stub(monkeypatch, body=cached)
    state = session.fetch(BASE, "devicetoken", refresh=True)
    assert session.live(state) is True


def testpeek(monkeypatch) -> None:
    seen = stub(monkeypatch, body=answer(source="live", blog="myblog", nick="지원"))
    info = session.peek(token="devicetoken", refresh=True)
    assert seen["url"] == BASE + "/session?meta=1&refresh=1"
    assert info["source"] == "live" and info["blog"] == "myblog" and info["valid"] is True
    assert "secretaut" not in json.dumps(info)

    stub(monkeypatch)  # 서버의 "default" 는 블로그 아이디가 아니라 "모름"이다
    assert session.peek(token="devicetoken")["blog"] == ""


def testexports() -> None:
    import components

    for module in (session, components):
        assert [name for name in module.__all__ if not hasattr(module, name)] == []
