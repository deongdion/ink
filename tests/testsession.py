from __future__ import annotations

import json
import os
import stat
import time

import pytest

from components import config, session
from components.session import check as check_mod
from components.session import store as store_mod


def _state(*cookies: dict) -> dict:
    return {"cookies": list(cookies), "origins": []}


def test_parse_cookie_header() -> None:
    cookies = session.parse_cookie_header("NID_AUT=abc; NID_SES=def=ghi")
    assert [cookie["name"] for cookie in cookies] == ["NID_AUT", "NID_SES"]
    assert cookies[1]["value"] == "def=ghi"
    assert cookies[0]["domain"] == ".naver.com"


def test_parse_cookie_json() -> None:
    state = {"cookies": [{"name": "NID_AUT", "value": "x"}]}
    assert session.parse_cookie_header(json.dumps(state))[0]["name"] == "NID_AUT"


def test_parse_cookie_empty() -> None:
    with pytest.raises(session.SessionError):
        session.parse_cookie_header("   ")


def test_save_and_load_atomic_0600(tmp_path) -> None:
    path = tmp_path / "state.json"
    saved = session.import_cookie_header("NID_AUT=a; NID_SES=b; EXTRA=drop", path)
    assert saved == path
    if os.name != "nt":  # Windows 는 POSIX 권한 비트 대신 ACL(_restrict)을 쓴다
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    state = session.load_storage_state(path)
    assert session.has_login_cookies(state) is True
    # 허용 쿠키 두 개만 저장한다 — 전체 쿠키 복사 금지
    assert [c["name"] for c in state["cookies"]] == ["NID_AUT", "NID_SES"]
    # 원자적 쓰기 — 임시 파일이 남지 않는다
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_save_rejects_missing_or_unknown_or_expired(tmp_path) -> None:
    store = session.SessionStore(tmp_path / "state.json", allow_legacy=False)
    with pytest.raises(session.SessionError) as missing:
        store.save(_state(store_mod._cookie("NID_AUT", "a")))
    assert missing.value.code == "SESSION_MISSING"
    saved = store.save(_state(store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b"), {"name": "OTHER", "value": "x", "domain": ".naver.com"}))
    assert [c["name"] for c in json.loads(saved.read_text(encoding="utf-8"))["cookies"]] == ["NID_AUT", "NID_SES"]
    expired = store_mod._cookie("NID_SES", "b", expires=time.time() - 10)
    with pytest.raises(session.SessionError):
        store.save(_state(store_mod._cookie("NID_AUT", "a"), expired))


def test_load_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "missing.json"))
    monkeypatch.delenv("NB_STORAGE_STATE", raising=False)
    monkeypatch.setattr(config, "legacy_session_paths", lambda: [tmp_path / "also-missing.json"])
    assert session.SessionStore().load() is None


def test_legacy_fallback_reads_old_file(tmp_path, monkeypatch) -> None:
    legacy = tmp_path / "old.json"
    legacy.write_text(json.dumps(_state(store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b"))), encoding="utf-8")
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "new.json"))
    monkeypatch.setattr(config, "legacy_session_paths", lambda: [legacy])
    state = session.SessionStore().load()
    assert state is not None and session.has_login_cookies(state)


def test_cookie_summary_hides_values() -> None:
    state = session.storage_state_from_cookies(
        [session._cookie("NID_AUT", "secret"), session._cookie("NID_SES", "secret2")]
    )
    summary = session.cookie_summary(state)
    assert summary["has_login"] is True
    assert "secret" not in json.dumps(summary)


def test_cookies_for_playwright_drops_expired_and_unknown() -> None:
    state = _state(
        store_mod._cookie("NID_AUT", "a"),
        store_mod._cookie("NID_SES", "b", expires=time.time() - 5),
        {"name": "NID_JST", "value": "x", "domain": ".naver.com"},
    )
    cookies = session.SessionStore().cookies_for_playwright(state)
    assert [c["name"] for c in cookies] == ["NID_AUT"]


def test_state_from_cookies_file(tmp_path) -> None:
    path = tmp_path / "cookies.txt"
    path.write_text("NID_AUT=x; NID_SES=y", encoding="utf-8")
    state = session.state_from_cookies_file(path)
    assert session.has_login_cookies(state)


def test_summarize_cookie_header() -> None:
    assert session.summarize_cookie_header("NID_AUT=1; NID_SES=2") == ["NID_AUT", "NID_SES"]


def test_check_session_logged_in_uses_http_only() -> None:
    state = _state(store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b"))
    calls: list[dict] = []

    def fake_fetch(url: str, **kwargs):
        calls.append({"url": url, **kwargs})
        return ")]}',\n" + json.dumps({"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}})

    result = check_mod.check_session(state, fetcher=fake_fetch)
    assert result["logged_in"] is True
    assert result["blog_id"] == "myblog"
    assert result["nick_name"] == "나"
    assert calls[0]["url"].endswith("BlogUserInfo.naver")
    assert "NID_AUT=a" in calls[0]["cookie"]


def test_check_session_logged_out_reports_reason() -> None:
    state = _state(store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b"))
    result = check_mod.check_session(state, fetcher=lambda url, **kw: json.dumps({"result": {"isLoggedIn": False}}))
    assert result["logged_in"] is False
    assert "reason" in result


def test_check_session_missing_state_raises(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "none.json"))
    monkeypatch.setattr(config, "legacy_session_paths", lambda: [])
    with pytest.raises(session.SessionError) as error:
        check_mod.check_session(fetcher=lambda url, **kw: "{}")
    assert error.value.code == "SESSION_MISSING"
