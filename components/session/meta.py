"""Tiny blog_id cache living next to the session file.

The cache is tied to the current session cookies through a one-way SHA-256
fingerprint, so it is automatically stale whenever the session changes
(receiver POST, ``session.save``, ``session.clear``). It never stores cookie
values — only ``blog_id``, ``nick_name``, ``checked_at`` and the fingerprint.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

META_VERSION = 1


def meta_path(session_path: str | Path) -> Path:
    """Sibling metadata path: ``storage_state.json`` → ``storage_state.meta.json``."""
    path = Path(session_path).expanduser()
    if path.suffix.lower() == ".json":
        return path.with_name(path.stem + ".meta.json")
    return path.with_name(path.name + ".meta.json")


def session_fingerprint(cookies: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None) -> str:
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


def read_meta(session_path: str | Path, cookies: Any = None) -> dict[str, Any] | None:
    """Return the cached metadata if it matches the current session cookies."""
    path = meta_path(session_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, Mapping):
        return None
    if cookies is not None and data.get("fingerprint") != session_fingerprint(cookies):
        return None
    blog_id = str(data.get("blog_id") or "").strip()
    if not blog_id:
        return None
    return {
        "blog_id": blog_id,
        "nick_name": data.get("nick_name") or None,
        "checked_at": data.get("checked_at"),
        "fingerprint": data.get("fingerprint"),
    }


def write_meta(
    session_path: str | Path,
    cookies: Any,
    blog_id: str,
    nick_name: str | None = None,
    *,
    checked_at: str | None = None,
) -> dict[str, Any]:
    """Store the blog_id cache atomically — never writes cookie values."""
    blog_id = str(blog_id or "").strip()
    if not blog_id:
        raise ValueError("blog_id 가 비었습니다")
    payload = {
        "version": META_VERSION,
        "blog_id": blog_id,
        "nick_name": nick_name or None,
        "checked_at": checked_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fingerprint": session_fingerprint(cookies),
    }
    target = meta_path(session_path)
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


def clear_meta(session_path: str | Path) -> bool:
    """Remove the sibling metadata file. Returns True if something was removed."""
    path = meta_path(session_path)
    if path.exists():
        try:
            path.unlink()
            return True
        except OSError:
            return False
    return False
