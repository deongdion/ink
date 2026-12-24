"""설정 — 경로 기본값과 선택적 환경변수 두 개(NB_SESSION_FILE · PC_AGENT_TOKEN)."""

from __future__ import annotations

import os

import pytest

from components import config
from components.errors import ComponentError


def test_default_session_path_without_env(monkeypatch) -> None:
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    assert config.default_session_path() == config.local_data_dir() / "storage_state.json"


def test_default_session_path_env_fallback(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "s.json"))
    assert config.default_session_path() == tmp_path / "s.json"
    # 명시 인자가 환경변수보다 우선한다
    assert config.default_session_path(tmp_path / "explicit.json") == tmp_path / "explicit.json"


def test_pc_token_argument_wins_over_env(monkeypatch) -> None:
    monkeypatch.setenv("PC_AGENT_TOKEN", "env-token")
    assert config.pc_token() == "env-token"
    assert config.pc_token("arg-token") == "arg-token"
    monkeypatch.delenv("PC_AGENT_TOKEN", raising=False)
    assert config.pc_token() == ""


def test_default_token_path_uses_data_dir(monkeypatch) -> None:
    assert config.default_token_path() == config.local_data_dir() / "receiver-token"


def test_component_error_to_error_shape() -> None:
    error = ComponentError("x", code="SESSION_EXPIRED", details={"a": 1}, status=401)
    assert error.to_error() == {"ok": False, "error": "x", "code": "SESSION_EXPIRED", "details": {"a": 1}, "status": 401}


def test_removed_env_vars_are_not_read(monkeypatch, tmp_path) -> None:
    """옛 환경변수 표면은 없다 — 세션 경로·토큰 외에는 환경변수를 읽지 않는다."""
    for name in (
        "NB_BLOG_ID",
        "NB_STORAGE_STATE",
        "PC_AGENT_BASE",
        "NB_PC_REMOTE_ROOT",
        "NB_PC_HOME",
        "NB_PC_PYTHON",
        "NB_PC_CHANNEL",
        "NB_PC_HEADLESS",
        "NB_RECEIVER_PORT",
        "NB_RECEIVER_TOKEN_FILE",
        "NB_TEMPLATES_DIR",
    ):
        assert not hasattr(config, name)
    monkeypatch.setenv("NB_STORAGE_STATE", str(tmp_path / "legacy.json"))
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    assert config.default_session_path() == config.local_data_dir() / "storage_state.json"
    assert "NB_STORAGE_STATE" not in open(config.__file__, encoding="utf-8").read()
    assert os.environ["NB_STORAGE_STATE"] == str(tmp_path / "legacy.json")
