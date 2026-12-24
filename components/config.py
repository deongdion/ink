"""설정 한 곳 — 환경변수는 여기서만 읽는다.

* 블로그 아이디는 기본값이 없다. ``--blog-id`` 또는 ``NB_BLOG_ID`` 로 받고, 없으면
  :data:`components.errors.BLOG_ID_MISSING` 으로 멈춘다.
* 세션 파일 기본 위치: ``NB_SESSION_FILE`` > Windows ``%LOCALAPPDATA%\\nbcomponents\\storage_state.json``
  > 그 밖 ``~/.config/nbcomponents/storage_state.json``. 예전 ``NB_STORAGE_STATE`` 와
  ``~/.components/naverstoragestate.json`` 은 한 릴리스 동안 읽기 fallback 으로만 본다.
* PC 에이전트 주소·토큰, 원격 작업 폴더, PC 파이썬 경로도 여기서만 읽는다.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .errors import BLOG_ID_MISSING, ComponentError

ENV_BLOG_ID = "NB_BLOG_ID"
ENV_SESSION_FILE = "NB_SESSION_FILE"
ENV_LEGACY_SESSION_FILE = "NB_STORAGE_STATE"
ENV_PC_AGENT_BASE = "PC_AGENT_BASE"
ENV_PC_AGENT_TOKEN = "PC_AGENT_TOKEN"
ENV_PC_REMOTE_ROOT = "NB_PC_REMOTE_ROOT"
ENV_PC_HOME = "NB_PC_HOME"
ENV_PC_PYTHON = "NB_PC_PYTHON"
ENV_PC_CHANNEL = "NB_PC_CHANNEL"
ENV_PC_HEADLESS = "NB_PC_HEADLESS"
ENV_RECEIVER_PORT = "NB_RECEIVER_PORT"
ENV_RECEIVER_TOKEN_FILE = "NB_RECEIVER_TOKEN_FILE"

#: PC 에이전트 기본 주소(지원님 PC 터널). 다른 주소는 PC_AGENT_BASE 로 바꾼다.
DEFAULT_PC_AGENT_BASE = "https://pc.rockp.in"
#: PC 안의 작업 폴더(에이전트 root 기준 상대 경로)
DEFAULT_REMOTE_ROOT = "blogauto"
DEFAULT_RECEIVER_PORT = 8766
LEGACY_SESSION_FILE = "~/.components/naverstoragestate.json"
SESSION_DIR_NAME = "nbcomponents"
SESSION_FILE_NAME = "storage_state.json"
TOKEN_FILE_NAME = "receiver-token"


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _truthy(value: str) -> bool:
    return value.lower() in ("1", "true", "yes", "on")


def local_data_dir() -> Path:
    """플랫폼별 사용자 데이터 폴더 — 세션 파일과 수신기 토큰이 산다."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / SESSION_DIR_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / SESSION_DIR_NAME


def default_session_path() -> Path:
    env = _env(ENV_SESSION_FILE)
    if env:
        return Path(env).expanduser()
    return local_data_dir() / SESSION_FILE_NAME


def legacy_session_paths() -> list[Path]:
    """한 릴리스 동안만 읽는 옛 세션 파일 자리."""
    paths: list[Path] = []
    env = _env(ENV_LEGACY_SESSION_FILE)
    if env:
        paths.append(Path(env).expanduser())
    legacy = Path(LEGACY_SESSION_FILE).expanduser()
    if legacy not in paths:
        paths.append(legacy)
    return paths


def default_token_path() -> Path:
    env = _env(ENV_RECEIVER_TOKEN_FILE)
    if env:
        return Path(env).expanduser()
    return local_data_dir() / TOKEN_FILE_NAME


def receiver_port() -> int:
    raw = _env(ENV_RECEIVER_PORT)
    try:
        return int(raw) if raw else DEFAULT_RECEIVER_PORT
    except ValueError:
        return DEFAULT_RECEIVER_PORT


@dataclass(frozen=True)
class Settings:
    """한 번 읽어 둔 설정 묶음."""

    blog_id: str = ""
    session_file: str = ""
    pc_agent_base: str = DEFAULT_PC_AGENT_BASE
    pc_agent_token: str = field(default="", repr=False)
    remote_root: str = DEFAULT_REMOTE_ROOT
    pc_home: str = ""
    pc_python: str = ""
    pc_channel: str = "chrome"
    pc_headless: bool = False
    receiver_port: int = DEFAULT_RECEIVER_PORT

    @classmethod
    def from_env(
        cls,
        *,
        blog_id: str | None = None,
        session_file: str | None = None,
        pc_agent_base: str | None = None,
        pc_agent_token: str | None = None,
        remote_root: str | None = None,
        pc_home: str | None = None,
        pc_python: str | None = None,
        pc_channel: str | None = None,
        pc_headless: bool | None = None,
    ) -> "Settings":
        root = (remote_root or _env(ENV_PC_REMOTE_ROOT) or DEFAULT_REMOTE_ROOT).replace("/", "\\").strip("\\")
        python = pc_python or _env(ENV_PC_PYTHON) or f"{root}\\.venv\\Scripts\\python.exe"
        headless = pc_headless if pc_headless is not None else _truthy(_env(ENV_PC_HEADLESS))
        return cls(
            blog_id=(blog_id if blog_id is not None else _env(ENV_BLOG_ID)).strip(),
            session_file=(session_file if session_file is not None else _env(ENV_SESSION_FILE)).strip(),
            pc_agent_base=(pc_agent_base or _env(ENV_PC_AGENT_BASE) or DEFAULT_PC_AGENT_BASE).rstrip("/"),
            pc_agent_token=(pc_agent_token if pc_agent_token is not None else _env(ENV_PC_AGENT_TOKEN)).strip(),
            remote_root=root or DEFAULT_REMOTE_ROOT,
            pc_home=(pc_home if pc_home is not None else _env(ENV_PC_HOME)).strip(),
            pc_python=python,
            pc_channel=(pc_channel or _env(ENV_PC_CHANNEL) or "chrome").strip() or "chrome",
            pc_headless=headless,
            receiver_port=receiver_port(),
        )

    def session_path(self) -> Path:
        if self.session_file:
            return Path(self.session_file).expanduser()
        return default_session_path()

    def require_blog_id(self, value: str | None = None) -> str:
        """블로그 아이디를 돌려주고, 없으면 ``BLOG_ID_MISSING``(exit 2)."""
        picked = (value if value is not None else self.blog_id or "").strip()
        if not picked:
            raise ComponentError(
                "블로그 아이디가 필요합니다 — --blog-id 를 주거나 NB_BLOG_ID 환경변수에 내 블로그 아이디를 넣으세요",
                code=BLOG_ID_MISSING,
                exit_code=2,
            )
        return picked


def settings(**overrides: object) -> Settings:
    return Settings.from_env(**overrides)  # type: ignore[arg-type]
