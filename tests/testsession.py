"""세션 — 저장소 · 블로그 아이디 메타 캐시 · 공개 세션 API · 수신기 페어링."""

from __future__ import annotations

import json
import os
import stat
import sys
import time

import pytest

from components import config, session
from components.session import meta as metamod
from components.session import store as storemod
from components.session.check import checksession


def makestate(*cookies: dict) -> dict:
    return {"cookies": list(cookies), "origins": []}


def testparsecookieheader() -> None:
    cookies = session.parsecookieheader("NID_AUT=abc; NID_SES=def=ghi")
    assert [cookie["name"] for cookie in cookies] == ["NID_AUT", "NID_SES"]
    assert cookies[1]["value"] == "def=ghi"
    assert cookies[0]["domain"] == ".naver.com"


def testparsecookiejson() -> None:
    state = {"cookies": [{"name": "NID_AUT", "value": "x"}]}
    assert session.parsecookieheader(json.dumps(state))[0]["name"] == "NID_AUT"


def testparsecookieempty() -> None:
    with pytest.raises(session.SessionError):
        session.parsecookieheader("   ")


def testsaveandloadatomic0600(tmp_path) -> None:
    path = tmp_path / "state.json"
    saved = session.importcookieheader("NID_AUT=a; NID_SES=b; EXTRA=drop", path)
    assert saved == path
    if os.name != "nt":  # Windows 는 POSIX 권한 비트 대신 ACL(restrict)을 쓴다
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    state = session.loadstoragestate(path)
    assert session.haslogincookies(state) is True
    # 허용 쿠키 두 개만 저장한다 — 전체 쿠키 복사 금지
    assert [c["name"] for c in state["cookies"]] == ["NID_AUT", "NID_SES"]
    # 원자적 쓰기 — 임시 파일이 남지 않는다
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def testsaverejectsmissingorunknownorexpired(tmp_path) -> None:
    store = session.SessionStore(tmp_path / "state.json")
    with pytest.raises(session.SessionError) as missing:
        store.save(makestate(storemod.makecookie("NID_AUT", "a")))
    assert missing.value.code == "SESSIONMISSING"
    saved = store.save(
        makestate(
            storemod.makecookie("NID_AUT", "a"),
            storemod.makecookie("NID_SES", "b"),
            {"name": "OTHER", "value": "x", "domain": ".naver.com"},
        )
    )
    assert [c["name"] for c in json.loads(saved.read_text(encoding="utf-8"))["cookies"]] == ["NID_AUT", "NID_SES"]
    expired = storemod.makecookie("NID_SES", "b", expires=time.time() - 10)
    with pytest.raises(session.SessionError):
        store.save(makestate(storemod.makecookie("NID_AUT", "a"), expired))


def testloadmissing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "missing.json"))
    assert session.SessionStore().load() is None


def testdefaultsessionpathplatform(monkeypatch) -> None:
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    path = config.defaultsessionpath()
    assert path.name == "state.json"
    assert path == config.localdatadir() / "state.json"
    if sys.platform != "win32":
        assert "nbcomponents" in str(path)


def testcookiesummaryhidesvalues() -> None:
    state = session.storagestatefromcookies(
        [session.makecookie("NID_AUT", "secret"), session.makecookie("NID_SES", "secret2")]
    )
    summary = session.cookiesummary(state)
    assert summary["haslogin"] is True
    assert "secret" not in json.dumps(summary)


def testcookiesforplaywrightdropsexpiredandunknown() -> None:
    state = makestate(
        storemod.makecookie("NID_AUT", "a"),
        storemod.makecookie("NID_SES", "b", expires=time.time() - 5),
        {"name": "NID_JST", "value": "x", "domain": ".naver.com"},
    )
    cookies = session.SessionStore().cookiesforplaywright(state)
    assert [c["name"] for c in cookies] == ["NID_AUT"]


def teststatefromcookiesfile(tmp_path) -> None:
    path = tmp_path / "cookies.txt"
    path.write_text("NID_AUT=x; NID_SES=y", encoding="utf-8")
    state = session.statefromcookiesfile(path)
    assert session.haslogincookies(state)


def testsummarizecookieheader() -> None:
    assert session.summarizecookieheader("NID_AUT=1; NID_SES=2") == ["NID_AUT", "NID_SES"]


def testchecksessionloggedinuseshttponly() -> None:
    state = makestate(storemod.makecookie("NID_AUT", "a"), storemod.makecookie("NID_SES", "b"))
    calls: list[dict] = []

    def fakefetch(url: str, **kwargs):
        calls.append({"url": url, **kwargs})
        return ")]}',\n" + json.dumps(
            {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        )

    result = checksession(state, fetcher=fakefetch)
    assert result["loggedin"] is True
    assert result["blogid"] == "myblog"
    assert result["nickname"] == "나"
    assert calls[0]["url"].endswith("BlogUserInfo.naver")
    assert "NID_AUT=a" in calls[0]["cookie"]


def testchecksessionloggedoutreportsreason() -> None:
    state = makestate(storemod.makecookie("NID_AUT", "a"), storemod.makecookie("NID_SES", "b"))
    result = checksession(state, fetcher=lambda url, **kw: json.dumps({"result": {"isLoggedIn": False}}))
    assert result["loggedin"] is False
    assert "reason" in result


def testchecksessionmissingstateraises(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "none.json"))
    with pytest.raises(session.SessionError) as error:
        checksession(fetcher=lambda url, **kw: "{}")
    assert error.value.code == "SESSIONMISSING"


# ---------------------------------------------------------------------------
# 공개 API — save · status · check · clear · pair
# ---------------------------------------------------------------------------


def testsessionsaveacceptsheadermappingandlist(tmp_path) -> None:
    path = tmp_path / "state.json"
    assert session.save("NID_AUT=a; NID_SES=b", path) == path
    assert session.status(path)["haslogin"] is True

    session.save(makestate(storemod.makecookie("NID_AUT", "c"), storemod.makecookie("NID_SES", "d")), path)
    assert session.SessionStore(path).load()["cookies"][0]["value"] == "c"

    session.save([storemod.makecookie("NID_AUT", "e"), storemod.makecookie("NID_SES", "f")], path)
    assert session.SessionStore(path).load()["cookies"][1]["value"] == "f"

    with pytest.raises(session.SessionError):
        session.save({"nope": 1}, path)

    with pytest.raises(session.SessionError):
        session.save("NID_AUT=only", path)


def testsessionstatusshapeandcheck(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    payload = session.status(path)
    assert payload["found"] is True and payload["haslogin"] is True
    assert payload["names"] == ["NID_AUT", "NID_SES"]
    assert payload["path"] == str(path)
    assert payload["expiresat"] is None
    text = json.dumps(payload)
    assert "NID_AUT=a" not in text and "NID_SES=b" not in text

    monkeypatch.setattr(
        session,
        "checksession",
        lambda *a, **kw: {"loggedin": True, "blogid": "myblog", "nickname": "나", "httpstatus": 200},
    )
    checked = session.status(path, check=True)
    assert checked["checked"]["blogid"] == "myblog"
    cached = metamod.readmeta(path)
    assert cached and cached["blogid"] == "myblog"

    monkeypatch.setattr(
        session,
        "checksession",
        lambda *a, **kw: {"loggedin": False, "blogid": None, "nickname": None, "reason": "만료"},
    )
    with pytest.raises(session.SessionError) as error:
        session.status(path, check=True)
    assert error.value.code == "SESSIONEXPIRED"

    with pytest.raises(session.SessionError) as missing:
        session.status(tmp_path / "none.json", check=True)
    assert missing.value.code == "SESSIONMISSING"


def testsessioncheckwritesmetaandrequirelogin(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    result = session.check(
        path,
        fetcher=lambda url, **kw: json.dumps(
            {"result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        ),
    )
    assert result["loggedin"] is True and result["blogid"] == "myblog"
    meta = metamod.readmeta(path)
    assert meta and meta["blogid"] == "myblog" and meta["nickname"] == "나"
    assert "NID_AUT" not in (tmp_path / "state.meta.json").read_text(encoding="utf-8")

    def loggedout(url, **kw):
        return json.dumps({"result": {"isLoggedIn": False}})

    result = session.check(path, fetcher=loggedout)
    assert result["loggedin"] is False
    with pytest.raises(session.SessionError) as error:
        session.check(path, fetcher=loggedout, requirelogin=True)
    assert error.value.code == "SESSIONEXPIRED"


def testsessionclearremovesfileandmeta(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    metamod.writemeta(path, session.SessionStore(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is True
    assert not path.exists()
    assert not (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is False


def testsessionpairtokenfileandrotate(tmp_path) -> None:
    tokenfile = tmp_path / "receivertoken"
    first = session.pair(tokenfile)
    assert first["tokenfile"] == str(tokenfile)
    assert first["created"] is True and first["rotated"] is False
    assert "token" not in first  # 원문은 기본으로 내보내지 않는다
    raw = tokenfile.read_text(encoding="utf-8").strip()
    assert len(raw) >= 32

    again = session.pair(tokenfile)
    assert again["created"] is False
    assert tokenfile.read_text(encoding="utf-8").strip() == raw

    rotated = session.pair(tokenfile, rotate=True, reveal=True)
    assert rotated["rotated"] is True
    assert rotated["token"] == tokenfile.read_text(encoding="utf-8").strip()
    assert rotated["token"] != raw


# ---------------------------------------------------------------------------
# blogid 메타 캐시
# ---------------------------------------------------------------------------


def testmetapathissibling() -> None:
    assert metamod.metapath("/x/state.json").name == "state.meta.json"
    assert metamod.metapath("/x/session").name == "session.meta.json"


def testmetacacheroundtripandnocookievalues(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=secreta; NID_SES=secretb", path)
    state = session.SessionStore(path).load()
    written = metamod.writemeta(path, state["cookies"], "myblog", "나")
    assert written["fingerprint"] == metamod.sessionfingerprint(state["cookies"])
    text = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secreta" not in text and "secretb" not in text
    assert json.loads(text)["blogid"] == "myblog"
    hit = metamod.readmeta(path, state["cookies"])
    assert hit and hit["blogid"] == "myblog" and hit["nickname"] == "나"


def testmetacachemisseswhensessionchangesorclears(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    state = session.SessionStore(path).load()
    metamod.writemeta(path, state["cookies"], "myblog")
    assert metamod.readmeta(path, state["cookies"]) is not None

    other = storemod.storagestatefromcookies(
        [storemod.makecookie("NID_AUT", "other"), storemod.makecookie("NID_SES", "two")]
    )["cookies"]
    assert metamod.readmeta(path, other) is None

    # 세션 저장 · 삭제가 캐시를 무효화한다
    session.save("NID_AUT=one; NID_SES=two", path)
    assert metamod.readmeta(path) is None
    session.save("NID_AUT=one; NID_SES=two", path)
    metamod.writemeta(path, session.SessionStore(path).load()["cookies"], "myblog")
    session.clear(path)
    assert metamod.readmeta(path) is None


def teststoresaveclearsstalemeta(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    metamod.writemeta(path, session.SessionStore(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    session.save("NID_AUT=three; NID_SES=four", path)
    assert not (tmp_path / "state.meta.json").exists()
