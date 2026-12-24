"""설정·오류 계약 — 환경변수는 config 한 곳, 오류는 code + 종료 코드."""

from __future__ import annotations

import pytest

from components import config
from components.errors import ComponentError


def test_settings_from_env(monkeypatch) -> None:
    monkeypatch.setenv("NB_BLOG_ID", " myblog ")
    monkeypatch.setenv("PC_AGENT_BASE", "https://pc.example/")
    monkeypatch.setenv("PC_AGENT_TOKEN", "t0ken")
    monkeypatch.setenv("NB_PC_REMOTE_ROOT", "remote\\dir")
    settings = config.Settings.from_env()
    assert settings.blog_id == "myblog"
    assert settings.pc_agent_base == "https://pc.example"
    assert settings.pc_agent_token == "t0ken"
    assert "t0ken" not in repr(settings)
    assert settings.remote_root == "remote\\dir"
    assert settings.pc_python == "remote\\dir\\.venv\\Scripts\\python.exe"


def test_require_blog_id_raises_coded_error(monkeypatch) -> None:
    monkeypatch.delenv("NB_BLOG_ID", raising=False)
    settings = config.Settings.from_env()
    with pytest.raises(ComponentError) as error:
        settings.require_blog_id()
    assert error.value.code == "BLOG_ID_MISSING"
    assert error.value.exit_code == 2
    assert error.value.to_error()["ok"] is False


def test_default_session_path_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "s.json"))
    assert config.default_session_path() == tmp_path / "s.json"


def test_component_error_to_error_shape() -> None:
    error = ComponentError("x", code="SESSION_EXPIRED", details={"a": 1}, status=401)
    assert error.to_error() == {"ok": False, "error": "x", "code": "SESSION_EXPIRED", "details": {"a": 1}, "status": 401}
