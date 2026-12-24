"""Naver login session — store, check, remote claim/peek/fetch, blog id cache.

Public API::

    from components import session

    session.save("NID_AUT=...; NID_SES=...")          # or a state dict / file
    session.status()                                   # {"found", "valid", "names", "expires", "path"}
    session.status(check=True)                         # also verifies live via HTTP
    session.check()                                    # {"signed", "id", "nick", "status"}
    session.claim("482913")                            # 6-digit code from extension → {"token", "blog", "user", "nick"}
    session.peek(token=token, refresh=True)            # which blog, how fresh — no cookies
    session.save(session.fetch(token=token))           # remote session → default file, where Blog() reads it
    session.clear()                                    # delete session file (+ blog id cache)

``pair()`` / ``serve()`` are the old loopback receiver. The Bloub Ink extension no longer talks to it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from ..errors import EXPIRED, MISSING
from . import meta as meta
from .check import ENDPOINT, verify, ensure
from .link import connect
from .remote import BASE, claim, fetch, peek
from .store import (
    COOKIES,
    DOMAINS,
    DOMAIN,
    Error,
    Store,
    cookie,
    summary,
    defaults,
    filter,
    both,
    live,
    ingest,
    allowed,
    expired,
    readstate,
    parse,
    write,
    filecookies,
    wrap,
    names,
    validate,
)


def state(source: Any) -> dict[str, Any]:
    """Cookie header string / cookie list / state mapping → state dict."""
    if isinstance(source, str):
        return wrap(parse(source))
    if isinstance(source, Mapping):
        cookies = source.get("cookies")
        if isinstance(cookies, list):
            return dict(source)
        if source.get("name") and source.get("value"):
            return wrap([dict(source)])
        raise Error("세션 사전에는 cookies 목록이 있어야 합니다", exitcode=2)
    if isinstance(source, Iterable):
        items = [dict(item) for item in source if isinstance(item, Mapping)]
        if not items:
            raise Error("쿠키가 하나도 없습니다", exitcode=2)
        return wrap(items)
    raise Error("세션은 쿠키 문자열 · 쿠키 목록 · state 사전 중 하나여야 합니다", exitcode=2)


def save(source: Any, session: str | Path | None = None) -> Path:
    """Save a Naver session (NID_AUT · NID_SES only) and invalidate the blogid cache."""
    return Store(session).save(state(source))


def clear(session: str | Path | None = None) -> bool:
    """Delete the saved session file, its blog id cache and the kept token. True if a file was removed."""
    from .link import where

    store = Store(session)
    where(store).unlink(missing_ok=True)
    return store.clear()


def status(
    session: str | Path | None = None,
    *,
    check: bool = False,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Session metadata only (never cookie values).

    With ``check=True`` the session is also verified live against Naver and the
    result is put under ``"checked"``; a missing session raises ``MISSING``
    and a logged-out one raises ``EXPIRED``.
    """
    store = Store(session)
    summary = store.summary()
    payload: dict[str, Any] = {
        "found": bool(summary["found"]),
        "valid": bool(summary["valid"]),
        "names": list(summary["names"]),
        "cookies": int(summary["cookies"]),
        "expires": summary["expires"],
        "path": str(store.path),
    }
    if not check:
        return payload
    if not payload["found"]:
        raise Error(
            "세션 파일이 없습니다 — session.connect() 를 부르세요. 처음이면 사용자에게 Bloub Ink 팝업의 6자리 코드를 받아 session.connect('코드') 로 부릅니다",
            code=MISSING,
            details={"path": str(store.path)},
        )
    result = verify(path=str(store.path), fetcher=fetcher, timeout=timeout)
    payload["checked"] = result
    if not result.get("signed"):
        raise Error(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=EXPIRED,
            details={"path": str(store.path)},
        )
    state = store.load()
    if state is not None and result.get("id"):
        meta.write(store.path, state, result["id"], result.get("nick"))
    return payload


def check(
    session: str | Path | None = None,
    *,
    state: Mapping[str, Any] | None = None,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
    strict: bool = False,
) -> dict[str, Any]:
    """Verify the session live through ``BlogUserInfo.naver`` (read-only HTTP).

    Returns ``{"signed", "id", "nick", "status", ...}`` and refreshes
    the blog id cache when logged in. With ``strict=True`` a logged-out
    session raises ``EXPIRED``.
    """
    store = Store(session)
    result = verify(state, path=str(store.path), fetcher=fetcher, timeout=timeout)
    if result.get("signed") and result.get("id") and store.path.exists():
        current = state if state is not None else store.load()
        if current is not None:
            meta.write(store.path, current, result["id"], result.get("nick"))
    if strict and not result.get("signed"):
        raise Error(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=EXPIRED,
        )
    return result


def pair(
    token: str | Path | None = None,
    *,
    rotate: bool = False,
    reveal: bool = False,
) -> dict[str, Any]:
    """Old loopback receiver only: create (or rotate) its token file. Not for ink.bloub.app — use ``claim()``."""
    from . import receiver

    path = receiver.where(token)
    if rotate:
        key, created = receiver.rotate(path), True
    else:
        key, created = receiver.ensure(path)
    payload: dict[str, Any] = {"path": str(path), "created": bool(created), "rotated": bool(rotate)}
    if reveal:
        payload["token"] = key
    return payload


def serve(
    port: int | None = None,
    *,
    session: str | Path | None = None,
    token: str | Path | None = None,
) -> int:
    """Old loopback receiver (127.0.0.1:8766); blocks until interrupted. The extension no longer uses it."""
    from . import receiver

    return receiver.serve(port, session=session, token=token)


__all__ = [
    "BASE",
    "COOKIES",
    "DOMAIN",
    "DOMAINS",
    "ENDPOINT",
    "Error",
    "Store",
    "check",
    "claim",
    "connect",
    "clear",
    "ensure",
    "fetch",
    "live",
    "pair",
    "parse",
    "peek",
    "save",
    "serve",
    "state",
    "status",
    "summary",
    "validate",
    "verify",
    "wrap",
]
