"""PC 실행기 — 작업 JSON 해석·세션 주입(네트워크·브라우저 없이)."""

from __future__ import annotations

import json
import time

from components.pc import runner as pc_runner
from components.session import store as store_mod


def test_module_imports() -> None:
    # 2026-12-10: docstring 과 import 가 한 줄로 붙어 SyntaxError 였던 자리 — 다시 깨지지 않게
    assert callable(pc_runner.run_job)
    assert callable(pc_runner._open_context)


def test_wrapper_document_is_unwrapped() -> None:
    inner = {"components": [{"@ctype": "text"}]}
    document = pc_runner._document({"version": "2.0.0", "theme": "default", "document": inner})
    assert document["components"] == inner["components"]


def test_plain_document_kept_as_is() -> None:
    document = pc_runner._document({"components": [{"@ctype": "oglink", "layout": "large_image"}]})
    assert document["components"][0]["layout"] == "large_image"


def test_empty_document_gets_components() -> None:
    assert pc_runner._document(None) == {"components": []}
    assert pc_runner._document({}) == {"components": []}


def _write_session(path) -> None:
    store = store_mod.SessionStore(path)
    store.save(
        store_mod.storage_state_from_cookies(
            [store_mod._cookie("NID_AUT", "secret-aut"), store_mod._cookie("NID_SES", "secret-ses")]
        )
    )


def test_session_job_reports_meta_without_values(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _write_session(path)
    monkeypatch.setattr(
        pc_runner,
        "check_session",
        lambda state, **kw: {"logged_in": True, "blog_id": "myblog", "nick_name": "나", "http_status": 200},
    )
    result = pc_runner.run_job({"mode": "session", "session_file": str(path)})
    assert result["ok"] is True
    assert result["found"] is True and result["hasLogin"] is True
    assert result["names"] == ["NID_AUT", "NID_SES"]
    assert result["expiresAt"] is None
    assert result["checked"]["loggedIn"] is True
    assert "secret-aut" not in json.dumps(result) and "secret-ses" not in json.dumps(result)


def test_session_job_caches_blog_id_and_skips_second_http_check(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _write_session(path)
    calls: list[int] = []

    def fake_check(state, **kw):
        calls.append(1)
        return {"logged_in": True, "blog_id": "myblog", "nick_name": "나", "http_status": 200}

    monkeypatch.setattr(pc_runner, "check_session", fake_check)
    first = pc_runner.run_job({"mode": "session", "session_file": str(path)})
    assert first["checked"]["blogId"] == "myblog"
    assert len(calls) == 1
    second = pc_runner.run_job({"mode": "session", "session_file": str(path)})
    assert second["checked"]["blogId"] == "myblog"
    assert second["checked"].get("cached") is True
    assert len(calls) == 1
    meta_text = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secret-aut" not in meta_text and "secret-ses" not in meta_text


def test_session_job_cache_invalidated_when_cookies_change(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _write_session(path)
    calls: list[int] = []

    def fake_check(state, **kw):
        calls.append(1)
        return {"logged_in": True, "blog_id": "myblog", "nick_name": "나", "http_status": 200}

    monkeypatch.setattr(pc_runner, "check_session", fake_check)
    pc_runner.run_job({"mode": "session", "session_file": str(path)})
    assert len(calls) == 1
    # 새 쿠키로 다시 저장 → 캐시는 무효라 다시 확인한다
    store = store_mod.SessionStore(path)
    store.save(
        store_mod.storage_state_from_cookies(
            [store_mod._cookie("NID_AUT", "new-aut"), store_mod._cookie("NID_SES", "new-ses")]
        )
    )
    assert not (tmp_path / "state.meta.json").exists()
    pc_runner.run_job({"mode": "session", "session_file": str(path)})
    assert len(calls) == 2


def test_session_job_missing_file_is_not_found(tmp_path) -> None:
    result = pc_runner.run_job({"mode": "session", "session_file": str(tmp_path / "none.json")})
    assert result["ok"] is True and result["found"] is False and result["hasLogin"] is False


def test_editor_without_session_fails_before_browser(tmp_path, monkeypatch) -> None:
    def boom(*args, **kwargs):  # pragma: no cover - 불리면 안 된다
        raise AssertionError("_open_context 가 불리면 안 됩니다")

    monkeypatch.setattr(pc_runner, "_open_context", boom)
    result = pc_runner.run_job({"mode": "editor", "blog_id": "myblog", "session_file": str(tmp_path / "none.json")})
    assert result["ok"] is False
    assert result["code"] == "SESSION_MISSING"
    assert result["stage"] == "session"


def test_editor_with_expired_session_fails_fast(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    state = store_mod.storage_state_from_cookies(
        [
            store_mod._cookie("NID_AUT", "a"),
            store_mod._cookie("NID_SES", "b", expires=time.time() - 60),
        ]
    )
    # save 는 만료를 거절하므로 파일을 직접 써서 만료 상태를 만든다
    path.write_text(json.dumps(state), encoding="utf-8")

    def boom(*args, **kwargs):  # pragma: no cover
        raise AssertionError("_open_context 가 불리면 안 됩니다")

    monkeypatch.setattr(pc_runner, "_open_context", boom)
    result = pc_runner.run_job({"mode": "editor", "blog_id": "myblog", "session_file": str(path)})
    assert result["ok"] is False and result["code"] == "SESSION_EXPIRED"


def test_job_cookies_are_accepted_and_filtered() -> None:
    job = {"cookies": [store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b")]}
    state = pc_runner._session_state(job)
    assert state is not None
    cookies = pc_runner._session_cookies(job, state)
    assert [c["name"] for c in cookies] == ["NID_AUT", "NID_SES"]


def test_missing_blog_id_is_coded(tmp_path) -> None:
    result = pc_runner.run_job({"mode": "editor", "session_file": str(tmp_path / "x.json")})
    assert result["ok"] is False and result["code"] == "BLOG_ID_MISSING"
