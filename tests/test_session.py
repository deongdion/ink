from __future__ import annotations

import json
import stat

import pytest

from nb_components import session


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


def test_env_cookies(monkeypatch) -> None:
    monkeypatch.setenv("NAVER_NID_AUT", "a")
    monkeypatch.setenv("NAVER_NID_SES", "b")
    cookies = session.cookies_from_env()
    assert [cookie["name"] for cookie in cookies] == ["NID_AUT", "NID_SES"]


def test_env_header_wins(monkeypatch) -> None:
    monkeypatch.setenv("NAVER_COOKIE", "NID_AUT=1; NID_SES=2")
    assert len(session.cookies_from_env()) == 2


def test_save_and_load(tmp_path) -> None:
    path = tmp_path / "state.json"
    saved = session.import_cookie_header("NID_AUT=a; NID_SES=b", path)
    assert saved == path
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600
    state = session.load_storage_state(path)
    assert session.has_login_cookies(state) is True


def test_load_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("NB_STORAGE_STATE", raising=False)
    monkeypatch.delenv("NAVER_COOKIE", raising=False)
    monkeypatch.delenv("NAVER_NID_AUT", raising=False)
    monkeypatch.delenv("NAVER_NID_SES", raising=False)
    monkeypatch.setattr(session, "DEFAULT_STATE", str(tmp_path / "none.json"))
    assert session.load_storage_state(tmp_path / "none.json") is None


def test_cookie_summary_hides_values() -> None:
    state = session.storage_state_from_cookies(
        [session._cookie("NID_AUT", "secret"), session._cookie("NID_SES", "secret2")]
    )
    summary = session.cookie_summary(state)
    assert summary["has_login"] is True
    assert "secret" not in json.dumps(summary)


def test_state_from_cookies_file(tmp_path) -> None:
    path = tmp_path / "cookies.txt"
    path.write_text("NID_AUT=x; NID_SES=y", encoding="utf-8")
    state = session.state_from_cookies_file(path)
    assert session.has_login_cookies(state)


def test_summarize_cookie_header() -> None:
    assert session.summarize_cookie_header("NID_AUT=1; NID_SES=2") == ["NID_AUT", "NID_SES"]
