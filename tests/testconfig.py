"""설정 — 경로 기본값과 선택적 환경변수 두 개(NB_SESSION_FILE · PC_AGENT_TOKEN)."""

from __future__ import annotations

import os

import pytest

from components import config
from components.errors import ComponentError


def testdefaultsessionpathwithoutenv(monkeypatch) -> None:
    monkeypatch.delenv("NB_SESSION_FILE", raising=False)
    assert config.defaultsessionpath() == config.localdatadir() / "state.json"


def testdefaultsessionpathenvfallback(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NB_SESSION_FILE", str(tmp_path / "s.json"))
    assert config.defaultsessionpath() == tmp_path / "s.json"
    # 명시 인자가 환경변수보다 우선한다
    assert config.defaultsessionpath(tmp_path / "explicit.json") == tmp_path / "explicit.json"


def testpctokenargumentwinsoverenv(monkeypatch) -> None:
    monkeypatch.setenv("PC_AGENT_TOKEN", "envtoken")
    assert config.pctoken() == "envtoken"
    assert config.pctoken("argtoken") == "argtoken"
    monkeypatch.delenv("PC_AGENT_TOKEN", raising=False)
    assert config.pctoken() == ""


def testdefaulttokenpathusesdatadir(monkeypatch) -> None:
    assert config.defaulttokenpath() == config.localdatadir() / "receivertoken"


def testcomponenterrortoerrorshape() -> None:
    error = ComponentError("x", code="SESSIONEXPIRED", details={"a": 1}, status=401)
    assert error.toerror() == {"ok": False, "error": "x", "code": "SESSIONEXPIRED", "details": {"a": 1}, "status": 401}


def testremovedenvvarsarenotread(monkeypatch, tmp_path) -> None:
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
    assert config.defaultsessionpath() == config.localdatadir() / "state.json"
    assert "NB_STORAGE_STATE" not in open(config.__file__, encoding="utf-8").read()
    assert os.environ["NB_STORAGE_STATE"] == str(tmp_path / "legacy.json")
