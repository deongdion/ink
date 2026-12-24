"""Defaults and paths — shared by the whole package.

Everything is passed as Python arguments. Only two optional environment
fallbacks exist:

* ``NB_SESSION_FILE`` — overrides the default session file path.
* ``PC_AGENT_TOKEN`` — PC agent bearer token when ``pc_token=`` is omitted.

Default session file:

* Windows: ``%LOCALAPPDATA%\\nbcomponents\\storage_state.json``
* Unix:    ``~/.config/nbcomponents/storage_state.json``
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENV_SESSION_FILE = "NB_SESSION_FILE"
ENV_PC_TOKEN = "PC_AGENT_TOKEN"

DEFAULT_PC_URL = "https://pc.rockp.in"
DEFAULT_REMOTE_ROOT = "blogauto"
DEFAULT_RECEIVER_PORT = 8766

SESSION_DIR_NAME = "nbcomponents"
SESSION_FILE_NAME = "storage_state.json"
META_FILE_NAME = "session_meta.json"
TOKEN_FILE_NAME = "receiver-token"


def local_data_dir() -> Path:
    """Per-user data folder — holds the session file and the receiver token."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / SESSION_DIR_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / SESSION_DIR_NAME


def default_session_path(session_file: str | Path | None = None) -> Path:
    """Session file path: explicit argument > ``NB_SESSION_FILE`` > platform default."""
    if session_file:
        return Path(session_file).expanduser()
    env = (os.environ.get(ENV_SESSION_FILE) or "").strip()
    if env:
        return Path(env).expanduser()
    return local_data_dir() / SESSION_FILE_NAME


def default_token_path() -> Path:
    """Receiver pairing token file in the user data folder."""
    return local_data_dir() / TOKEN_FILE_NAME


def pc_token(token: str | None = None) -> str:
    """PC agent token: explicit argument > ``PC_AGENT_TOKEN`` > empty string."""
    if token is not None:
        return str(token).strip()
    return (os.environ.get(ENV_PC_TOKEN) or "").strip()
