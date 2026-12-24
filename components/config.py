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

ENVSESSIONFILE = "NB_SESSION_FILE"
ENVPCTOKEN = "PC_AGENT_TOKEN"

DEFAULTPCURL = "https://pc.rockp.in"
DEFAULTREMOTEROOT = "blogauto"
DEFAULTRECEIVERPORT = 8766

SESSIONDIRNAME = "nbcomponents"
SESSIONFILENAME = "state.json"
METAFILENAME = "meta.json"
TOKENFILENAME = "receivertoken"


def localdatadir() -> Path:
    """Per-user data folder — holds the session file and the receiver token."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / SESSIONDIRNAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / SESSIONDIRNAME


def defaultsessionpath(sessionfile: str | Path | None = None) -> Path:
    """Session file path: explicit argument > ``NB_SESSION_FILE`` > platform default."""
    if sessionfile:
        return Path(sessionfile).expanduser()
    env = (os.environ.get(ENVSESSIONFILE) or "").strip()
    if env:
        return Path(env).expanduser()
    return localdatadir() / SESSIONFILENAME


def defaulttokenpath() -> Path:
    """Receiver pairing token file in the user data folder."""
    return localdatadir() / TOKENFILENAME


def pctoken(token: str | None = None) -> str:
    """PC agent token: explicit argument > ``PC_AGENT_TOKEN`` > empty string."""
    if token is not None:
        return str(token).strip()
    return (os.environ.get(ENVPCTOKEN) or "").strip()
