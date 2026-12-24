"""Defaults and paths — shared by the whole package.

Everything is passed as Python arguments. Only two optional environment
fallbacks exist:

* ``NB_SESSION_FILE`` — overrides the default session file path.
* ``PC_AGENT_TOKEN`` — PC agent bearer token when ``pctoken=`` is omitted.

Default session file:

* Windows: ``%LOCALAPPDATA%\\nbcomponents\\state.json``
* Unix:    ``~/.config/nbcomponents/state.json``
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SESSION = "NB_SESSION_FILE"
TOKEN = "PC_AGENT_TOKEN"

URL = "https://pc.rockp.in"
ROOT = "blogauto"
PORT = 8766

DIR = "nbcomponents"
STATE = "state.json"
META = "meta.json"
PAIR = "token"


def home() -> Path:
    """Per-user data folder — holds the session file and the receiver token."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / DIR
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / DIR


def path(session: str | Path | None = None) -> Path:
    """Session file path: explicit argument > ``NB_SESSION_FILE`` > platform default."""
    if session:
        return Path(session).expanduser()
    env = (os.environ.get(SESSION) or "").strip()
    if env:
        return Path(env).expanduser()
    return home() / STATE


def pair() -> Path:
    """Receiver pairing token file in the user data folder."""
    return home() / PAIR


def token(token: str | None = None) -> str:
    """PC agent token: explicit argument > ``PC_AGENT_TOKEN`` > empty string."""
    if token is not None:
        return str(token).strip()
    return (os.environ.get(TOKEN) or "").strip()
