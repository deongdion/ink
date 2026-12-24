"""세션 — 저장소 · 블로그 아이디 메타 캐시 · 공개 세션 API · 수신기 페어링."""

from __future__ import annotations

import json
import os
import stat
import sys
import time

import pytest

from components import config, session
from components.session import meta as meta_mod
from components.session import store as store_mod
from components.session.check import check_session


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
    store = session.SessionStore(tmp_path / "state.json")
    with pytest.raises(session.SessionError) as missing:
        store.save(_state(store_mod._cookie("NID_AUT", "a")))
    assert missing.value.code == "SESSION_MISSING"
    saved = store.save(
        _state(
            store_mod._cookie("NID_AUT", "a"),
            store_mod._cookie("NID_SES", "b"),
            {"name": "OTHER", "value": "x", "domain": ".naver.com"},
        )
    )
    assert [c["name"] for c in json.loads(saved.read_text(encoding="utf-8"))["cookies"]] == ["NID_AUT", "NID_SES"]
    expired = store_mod._cookie("NID_SES", "b", expires=time.time() - 10)
    with pytest.raises(session.SessionError):
        store.save(_state(store_mod._cookie("NID_AUT", "a"), expired))


def test_load_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "missing.json"))
    assert session.SessionStore().load() is None


def test_default_session_path_platform(monkeypatch) -> None:
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    path = config.default_session_path()
    assert path.name == "storage_state.json"
    assert path == config.local_data_dir() / "storage_state.json"
    if sys.platform != "win32":
        assert "nbcomponents" in str(path)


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
        return ")]}',\n" + json.dumps(
            {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        )

    result = check_session(state, fetcher=fake_fetch)
    assert result["logged_in"] is True
    assert result["blog_id"] == "myblog"
    assert result["nick_name"] == "나"
    assert calls[0]["url"].endswith("BlogUserInfo.naver")
    assert "NID_AUT=a" in calls[0]["cookie"]


def test_check_session_logged_out_reports_reason() -> None:
    state = _state(store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b"))
    result = check_session(state, fetcher=lambda url, **kw: json.dumps({"result": {"isLoggedIn": False}}))
    assert result["logged_in"] is False
    assert "reason" in result


def test_check_session_missing_state_raises(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "none.json"))
    with pytest.raises(session.SessionError) as error:
        check_session(fetcher=lambda url, **kw: "{}")
    assert error.value.code == "SESSION_MISSING"


# ---------------------------------------------------------------------------
# 공개 API — save · status · check · clear · pair
# ---------------------------------------------------------------------------


def test_session_save_accepts_header_mapping_and_list(tmp_path) -> None:
    path = tmp_path / "state.json"
    assert session.save("NID_AUT=a; NID_SES=b", path) == path
    assert session.status(path)["has_login"] is True

    session.save(_state(store_mod._cookie("NID_AUT", "c"), store_mod._cookie("NID_SES", "d")), path)
    assert session.SessionStore(path).load()["cookies"][0]["value"] == "c"

    session.save([store_mod._cookie("NID_AUT", "e"), store_mod._cookie("NID_SES", "f")], path)
    assert session.SessionStore(path).load()["cookies"][1]["value"] == "f"

    with pytest.raises(session.SessionError):
        session.save({"nope": 1}, path)

    with pytest.raises(session.SessionError):
        session.save("NID_AUT=only", path)


def test_session_status_shape_and_check(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    payload = session.status(path)
    assert payload["found"] is True and payload["has_login"] is True
    assert payload["names"] == ["NID_AUT", "NID_SES"]
    assert payload["path"] == str(path)
    assert payload["expires_at"] is None
    text = json.dumps(payload)
    assert "NID_AUT=a" not in text and "NID_SES=b" not in text

    monkeypatch.setattr(
        session,
        "check_session",
        lambda *a, **kw: {"logged_in": True, "blog_id": "myblog", "nick_name": "나", "http_status": 200},
    )
    checked = session.status(path, check=True)
    assert checked["checked"]["blog_id"] == "myblog"
    cached = meta_mod.read_meta(path)
    assert cached and cached["blog_id"] == "myblog"

    monkeypatch.setattr(
        session,
        "check_session",
        lambda *a, **kw: {"logged_in": False, "blog_id": None, "nick_name": None, "reason": "만료"},
    )
    with pytest.raises(session.SessionError) as error:
        session.status(path, check=True)
    assert error.value.code == "SESSION_EXPIRED"

    with pytest.raises(session.SessionError) as missing:
        session.status(tmp_path / "none.json", check=True)
    assert missing.value.code == "SESSION_MISSING"


def test_session_check_writes_meta_and_require_login(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    result = session.check(
        path,
        fetcher=lambda url, **kw: json.dumps(
            {"result": {"isLoggedIn": True, "domainIdOrUserId": "myblog", "nickName": "나"}}
        ),
    )
    assert result["logged_in"] is True and result["blog_id"] == "myblog"
    meta = meta_mod.read_meta(path)
    assert meta and meta["blog_id"] == "myblog" and meta["nick_name"] == "나"
    assert "NID_AUT" not in (tmp_path / "state.meta.json").read_text(encoding="utf-8")

    def logged_out(url, **kw):
        return json.dumps({"result": {"isLoggedIn": False}})

    result = session.check(path, fetcher=logged_out)
    assert result["logged_in"] is False
    with pytest.raises(session.SessionError) as error:
        session.check(path, fetcher=logged_out, require_login=True)
    assert error.value.code == "SESSION_EXPIRED"


def test_session_clear_removes_file_and_meta(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=a; NID_SES=b", path)
    meta_mod.write_meta(path, session.SessionStore(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is True
    assert not path.exists()
    assert not (tmp_path / "state.meta.json").exists()
    assert session.clear(path) is False


def test_session_pair_token_file_and_rotate(tmp_path) -> None:
    token_file = tmp_path / "receiver-token"
    first = session.pair(token_file)
    assert first["token_file"] == str(token_file)
    assert first["created"] is True and first["rotated"] is False
    assert "token" not in first  # 원문은 기본으로 내보내지 않는다
    raw = token_file.read_text(encoding="utf-8").strip()
    assert len(raw) >= 32

    again = session.pair(token_file)
    assert again["created"] is False
    assert token_file.read_text(encoding="utf-8").strip() == raw

    rotated = session.pair(token_file, rotate=True, reveal=True)
    assert rotated["rotated"] is True
    assert rotated["token"] == token_file.read_text(encoding="utf-8").strip()
    assert rotated["token"] != raw


# ---------------------------------------------------------------------------
# blog_id 메타 캐시
# ---------------------------------------------------------------------------


def test_meta_path_is_sibling() -> None:
    assert meta_mod.meta_path("/x/storage_state.json").name == "storage_state.meta.json"
    assert meta_mod.meta_path("/x/session").name == "session.meta.json"


def test_meta_cache_roundtrip_and_no_cookie_values(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=secret-a; NID_SES=secret-b", path)
    state = session.SessionStore(path).load()
    written = meta_mod.write_meta(path, state["cookies"], "myblog", "나")
    assert written["fingerprint"] == meta_mod.session_fingerprint(state["cookies"])
    text = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secret-a" not in text and "secret-b" not in text
    assert json.loads(text)["blog_id"] == "myblog"
    hit = meta_mod.read_meta(path, state["cookies"])
    assert hit and hit["blog_id"] == "myblog" and hit["nick_name"] == "나"


def test_meta_cache_misses_when_session_changes_or_clears(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    state = session.SessionStore(path).load()
    meta_mod.write_meta(path, state["cookies"], "myblog")
    assert meta_mod.read_meta(path, state["cookies"]) is not None

    other = store_mod.storage_state_from_cookies(
        [store_mod._cookie("NID_AUT", "other"), store_mod._cookie("NID_SES", "two")]
    )["cookies"]
    assert meta_mod.read_meta(path, other) is None

    # 세션 저장 · 삭제가 캐시를 무효화한다
    session.save("NID_AUT=one; NID_SES=two", path)
    assert meta_mod.read_meta(path) is None
    session.save("NID_AUT=one; NID_SES=two", path)
    meta_mod.write_meta(path, session.SessionStore(path).load()["cookies"], "myblog")
    session.clear(path)
    assert meta_mod.read_meta(path) is None


def test_store_save_clears_stale_meta(tmp_path) -> None:
    path = tmp_path / "state.json"
    session.save("NID_AUT=one; NID_SES=two", path)
    meta_mod.write_meta(path, session.SessionStore(path).load()["cookies"], "myblog")
    assert (tmp_path / "state.meta.json").exists()
    session.save("NID_AUT=three; NID_SES=four", path)
    assert not (tmp_path / "state.meta.json").exists()
