"""Tiny blogid cache living next to the session file.

The cache is tied to the current session cookies through a one-way SHA-256
fingerprint, so it is automatically stale whenever the session changes
(receiver POST, ``session.save``, ``session.clear``). It never stores cookie
values — only ``blogid``, ``nickname``, ``checkedat`` and the fingerprint.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

METAVERSION = 1


def metapath(sessionpath: str | Path) -> Path:
    """Sibling metadata path: ``state.json`` → ``state.meta.json``."""
    path = Path(sessionpath).expanduser()
    if path.suffix.lower() == ".json":
        return path.with_name(path.stem + ".meta.json")
    return path.with_name(path.name + ".meta.json")


def sessionfingerprint(cookies: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None) -> str:
    """One-way fingerprint of the allowed session cookies (name=value pairs)."""
    if isinstance(cookies, Mapping):
        cookies = cookies.get("cookies") or []
    pairs = sorted(
        f"{cookie.get('name')}={cookie.get('value')}"
        for cookie in (cookies or [])
        if isinstance(cookie, Mapping) and cookie.get("name") and cookie.get("value")
    )
    digest = hashlib.sha256()
    digest.update(b"nbcomponents-session-v1\0")
    digest.update("\n".join(pairs).encode("utf-8"))
    return digest.hexdigest()


def readmeta(sessionpath: str | Path, cookies: Any = None) -> dict[str, Any] | None:
    """Return the cached metadata if it matches the current session cookies."""
    path = metapath(sessionpath)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, Mapping):
        return None
    if cookies is not None and data.get("fingerprint") != sessionfingerprint(cookies):
        return None
    blogid = str(data.get("blogid") or "").strip()
    if not blogid:
        return None
    return {
        "blogid": blogid,
        "nickname": data.get("nickname") or None,
        "checkedat": data.get("checkedat"),
        "fingerprint": data.get("fingerprint"),
    }


def writemeta(
    sessionpath: str | Path,
    cookies: Any,
    blogid: str,
    nickname: str | None = None,
    *,
    checkedat: str | None = None,
) -> dict[str, Any]:
    """Store the blogid cache atomically — never writes cookie values."""
    blogid = str(blogid or "").strip()
    if not blogid:
        raise ValueError("blogid 가 비었습니다")
    payload = {
        "version": METAVERSION,
        "blogid": blogid,
        "nickname": nickname or None,
        "checkedat": checkedat or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fingerprint": sessionfingerprint(cookies),
    }
    target = metapath(sessionpath)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return dict(payload)


def clearmeta(sessionpath: str | Path) -> bool:
    """Remove the sibling metadata file. Returns True if something was removed."""
    path = metapath(sessionpath)
    if path.exists():
        try:
            path.unlink()
            return True
        except OSError:
            return False
    return False
