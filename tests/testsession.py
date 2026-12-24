"""세션 — 저장소 · 블로그 아이디 메타 캐시 · 공개 세션 API · 수신기 페어링."""

from __future__ import annotations

import json
import os
import stat
import sys
import time

import pytest

from components import config, session
from components.session import meta as meta
from components.session import store as store
from components.session.check import verify


def seed(*cookies: dict) -> dict:
    return {"cookies": list(cookies), "origins": []}


def testinformation() -> None:
    cookies = session.parse("NID_AUT=abc; NID_SES=def=ghi")
    assert [cookie["name"] for cookie in cookies] == ["NID_AUT", "NID_SES"]
    assert cookies[1]["value"] == "def=ghi"
    assert cookies[0]["domain"] == ".naver.com"


def testcontact() -> None:
    state = {"cookies": [{"name": "NID_AUT", "value": "x"}]}
    assert session.parse(json.dumps(state))[0]["name"] == "NID_AUT"


def testbusiness() -> None:
    with pytest.raises(session.Error):
        session.parse("   ")


def testonline(tmp_path) -> None:
    path = tmp_path / "state.json"
    saved = session.ingest("NID_AUT=a; NID_SES=b; EXTRA=drop", path)
    assert saved == path
    if os.name != "nt":  # Windows 는 POSIX 권한 비트 대신 ACL(restrict)을 쓴다
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    state = session.readstate(path)
    assert session.live(state) is True
    # 허용 쿠키 두 개만 저장한다 — 전체 쿠키 복사 금지
    assert [c["name"] for c in state["cookies"]] == ["NID_AUT", "NID_SES"]
    # 원자적 쓰기 — 임시 파일이 남지 않는다
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def testservices(tmp_path) -> None:
    vault = session.Store(tmp_path / "state.json")
    with pytest.raises(session.Error) as missing:
        vault.save(seed(store.cookie("NID_AUT", "a")))
    assert missing.value.code == "missing"
    saved = vault.save(
        seed(
            store.cookie("NID_AUT", "a"),
            store.cookie("NID_SES", "b"),
            {"name": "OTHER", "value": "x", "domain": ".naver.com"},
        )
    )
    assert [c["name"] for c in json.loads(saved.read_text(encoding="utf-8"))["cookies"]] == ["NID_AUT", "NID_SES"]
    expired = store.cookie("NID_SES", "b", expires=time.time() - 10)
    with pytest.raises(session.Error):
        vault.save(seed(store.cookie("NID_AUT", "a"), expired))


def testmissing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "missing.json"))
    assert session.Store().load() is None


def testplatform(monkeypatch) -> None:
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    path = config.path()
    assert path.name == "state.json"
    assert path == config.home() / "state.json"
    if sys.platform != "win32":
        assert "nbcomponents" in str(path)


def testvalue() -> None:
    state = session.wrap(
        [session.cookie("NID_AUT", "secret"), session.cookie("NID_SES", "secret2")]
    )
    summary = session.summary(state)
    assert summary["valid"] is True
    assert "secret" not in json.dumps(summary)


def testunknown() -> None:
    state = seed(
        store.cookie("NID_AUT", "a"),
        store.cookie("NID_SES", "b", expires=time.time() - 5),
        {"name": "NID_JST", "value": "x", "domain": ".naver.com"},
    )
    cookies = session.Store().usable(state)
    assert [c["name"] for c in cookies] == ["NID_AUT"]


def testfile(tmp_path) -> None:
    path = tmp_path / "cookies.txt"
    path.write_text("NID_AUT=x; NID_SES=y", encoding="utf-8")
    state = session.filecookies(path)
    assert session.live(state)


def testsome() -> None:
    assert session.names("NID_AUT=1; NID_SES=2") == ["NID_AUT", "NID_SES"]


def testclick() -> None:
    state = seed(store.cookie("NID_AUT", "a"), store.cookie("NID_SES", "b"))
    calls: list[dict] = []

    def stub(url: str, **kwargs):
        calls.append({"url": url, **kwargs})
        return ")]}',\n" + json.dumps(
            {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        )

    result = verify(state, fetcher=stub)
    assert result["signed"] is True
    assert result["id"] == "myblog"
    assert result["nick"] == "나"
    assert calls[0]["url"].endswith("BlogUserInfo.naver")
    assert "NID_AUT=a" in calls[0]["cookie"]


def testreason() -> None:
    state = seed(store.cookie("NID_AUT", "a"), store.cookie("NID_SES", "b"))
    result = verify(state, fetcher=lambda url, **kw: json.dumps({"result": {"isLoggedIn": False}}))
    assert result["signed"] is False
    assert "reason" in result


def testraise(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "none.json"))
    with pytest.raises(session.Error) as error:
        verify(fetcher=lambda url, **kw: "{}")
    assert error.value.code == "missing"


# ---------------------------------------------------------------------------
# 공개 API — save · status · check · clear · pair
# ---------------------------------------------------------------------------


def testlist(tmp_path) -> None:
    path = tmp_path / "state.json"
    assert session.save("NID_AUT=a; NID_SES=b", path) == path
    assert session.status(path)["valid"] is True

    session.save(seed(store.cookie("NID_AUT", "c"), store.cookie("NID_SES", "d")), path)
    assert session.Store(path).load()["cookies"][0]["value"] == "c"

    session.save([store.cookie("NID_AUT", "e"), store.cookie("NID_SES", "f")], path)
    assert session.Store(path).load()["cookies"][1]["value"] == "f"

    with pytest.raises(session.Error):
        session.save({"nope": 1}, path)

    with pytest.raises(session.Error):
        session.save("NID_AUT=only", path)


def testcheck(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    payload = session.status(path)
    assert payload["found"] is True and payload["valid"] is True
    assert payload["names"] == ["NID_AUT", "NID_SES"]
    assert payload["path"] == str(path)
    assert payload["expires"] is None
    text = json.dumps(payload)
    assert "NID_AUT=a" not in text and "NID_SES=b" not in text

    monkeypatch.setattr(
        session,
        'verify',
        lambda *a, **kw: {"signed": True, "id": "myblog", "nick": "나", "status": 200},
    )
    checked = session.status(path, check=True)
    assert checked["checked"]["id"] == "myblog"
    cached = meta.read(path)
    assert cached and cached["id"] == "myblog"

    monkeypatch.setattr(
        session,
        'verify',
        lambda *a, **kw: {"signed": False, "id": None, "nick": None, "reason": "만료"},
    )
    with pytest.raises(session.Error) as error:
        session.status(path, check=True)
    assert error.value.code == "expired"

    with pytest.raises(session.Error) as missing:
        session.status(tmp_path / "none.json", check=True)
    assert missing.value.code == "missing"


def testlogin(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    result = session.check(
        path,
        fetcher=lambda url, **kw: json.dumps(
            {"result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        ),
    )
    assert result["signed"] is True and result["id"] == "myblog"
    saved = meta.read(path)
    assert saved and saved["id"] == "myblog" and saved["nick"] == "나"
    assert "NID_AUT" not in (tmp_path / "state.meta.json").read_text(encoding="utf-8")

    def denied(url, **kw):
        return json.dumps({"result": {"isLoggedIn": False}})

    result = session.check(path, fetcher=denied)
    assert result["signed"] is False
    with pytest.raises(session.Error) as error:
        session.check(path, fetcher=denied, strict=True)
    assert error.value.code == "expired"


def testmeta(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    meta.write(path, session.Store(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is True
    assert not path.exists()
    assert not (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is False


def testservice(tmp_path) -> None:
    token = tmp_path / "receivertoken"
    first = session.pair(token)
    assert first["path"] == str(token)
    assert first["created"] is True and first["rotated"] is False
    assert "token" not in first  # 원문은 기본으로 내보내지 않는다
    raw = token.read_text(encoding="utf-8").strip()
    assert len(raw) >= 32

    again = session.pair(token)
    assert again["created"] is False
    assert token.read_text(encoding="utf-8").strip() == raw

    rotated = session.pair(token, rotate=True, reveal=True)
    assert rotated["rotated"] is True
    assert rotated["token"] == token.read_text(encoding="utf-8").strip()
    assert rotated["token"] != raw


# ---------------------------------------------------------------------------
# blogid 메타 캐시
# ---------------------------------------------------------------------------


def testfind() -> None:
    assert meta.sibling("/x/state.json").name == "state.meta.json"
    assert meta.sibling("/x/session").name == "session.meta.json"


def testprice(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=secreta; NID_SES=secretb", path)
    state = session.Store(path).load()
    written = meta.write(path, state["cookies"], "myblog", "나")
    assert written["fingerprint"] == meta.fingerprint(state["cookies"])
    text = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secreta" not in text and "secretb" not in text
    assert json.loads(text)["id"] == "myblog"
    hit = meta.read(path, state["cookies"])
    assert hit and hit["id"] == "myblog" and hit["nick"] == "나"


def testback(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    state = session.Store(path).load()
    meta.write(path, state["cookies"], "myblog")
    assert meta.read(path, state["cookies"]) is not None

    other = store.wrap(
        [store.cookie("NID_AUT", "other"), store.cookie("NID_SES", "two")]
    )["cookies"]
    assert meta.read(path, other) is None

    # 세션 저장 · 삭제가 캐시를 무효화한다
    session.save("NID_AUT=one; NID_SES=two", path)
    assert meta.read(path) is None
    session.save("NID_AUT=one; NID_SES=two", path)
    meta.write(path, session.Store(path).load()["cookies"], "myblog")
    session.clear(path)
    assert meta.read(path) is None


def testpeople(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    meta.write(path, session.Store(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    session.save("NID_AUT=three; NID_SES=four", path)
    assert not (tmp_path / "state.meta.json").exists()
