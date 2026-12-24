"""Naver login session — store, check, loopback receiver, blogid cache.

Public API::

    from components import session

    session.save("NID_AUT=...; NID_SES=...")          # or a state dict / file
    session.status()                                   # {"found", "haslogin", "names", ...}
    session.status(check=True)                         # also verifies live via HTTP
    session.check()                                    # {"loggedin", "blogid", "nickname", ...}
    session.pair()                                     # pairing token file for the extension
    session.serve()                                    # loopback receiver on 127.0.0.1:8766
    session.clear()                                    # delete session file (+ blogid cache)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from ..errors import SESSIONEXPIRED, SESSIONMISSING
from . import meta as metamodule
from .check import BLOGUSERINFOURL, checksession, ensureloggedin
from .store import (
    ALLOWEDCOOKIES,
    ALLOWEDDOMAINS,
    NAVERDOMAIN,
    SessionError,
    SessionStore,
    makecookie,
    cookiesummary,
    defaultstatepath,
    filterallowed,
    hasalllogin,
    haslogincookies,
    importcookieheader,
    isallowedcookie,
    isexpired,
    loadstoragestate,
    parsecookieheader,
    savestoragestate,
    statefromcookiesfile,
    storagestatefromcookies,
    summarizecookieheader,
    validate,
)


def statefrom(source: Any) -> dict[str, Any]:
    """Cookie header string / cookie list / state mapping → state dict."""
    if isinstance(source, str):
        return storagestatefromcookies(parsecookieheader(source))
    if isinstance(source, Mapping):
        cookies = source.get("cookies")
        if isinstance(cookies, list):
            return dict(source)
        if source.get("name") and source.get("value"):
            return storagestatefromcookies([dict(source)])
        raise SessionError("세션 사전에는 cookies 목록이 있어야 합니다", exitcode=2)
    if isinstance(source, Iterable):
        items = [dict(item) for item in source if isinstance(item, Mapping)]
        if not items:
            raise SessionError("쿠키가 하나도 없습니다", exitcode=2)
        return storagestatefromcookies(items)
    raise SessionError("세션은 쿠키 문자열 · 쿠키 목록 · state 사전 중 하나여야 합니다", exitcode=2)


def save(source: Any, sessionfile: str | Path | None = None) -> Path:
    """Save a Naver session (NID_AUT · NID_SES only) and invalidate the blogid cache."""
    return SessionStore(sessionfile).save(statefrom(source))


def clear(sessionfile: str | Path | None = None) -> bool:
    """Delete the saved session file and its blogid cache. True if a file was removed."""
    return SessionStore(sessionfile).clear()


def status(
    sessionfile: str | Path | None = None,
    *,
    check: bool = False,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Session metadata only (never cookie values).

    With ``check=True`` the session is also verified live against Naver and the
    result is put under ``"checked"``; a missing session raises ``SESSIONMISSING``
    and a logged-out one raises ``SESSIONEXPIRED``.
    """
    store = SessionStore(sessionfile)
    summary = store.summary()
    payload: dict[str, Any] = {
        "found": bool(summary["found"]),
        "haslogin": bool(summary["haslogin"]),
        "names": list(summary["names"]),
        "cookies": int(summary["cookies"]),
        "expiresat": summary["expiresat"],
        "path": str(store.path),
    }
    if not check:
        return payload
    if not payload["found"]:
        raise SessionError(
            "세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달하거나 `components.session.save()` 로 저장해 주세요",
            code=SESSIONMISSING,
            details={"path": str(store.path)},
        )
    result = checksession(path=str(store.path), fetcher=fetcher, timeout=timeout)
    payload["checked"] = result
    if not result.get("loggedin"):
        raise SessionError(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSIONEXPIRED,
            details={"path": str(store.path)},
        )
    state = store.load()
    if state is not None and result.get("blogid"):
        metamodule.writemeta(store.path, state, result["blogid"], result.get("nickname"))
    return payload


def check(
    sessionfile: str | Path | None = None,
    *,
    state: Mapping[str, Any] | None = None,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
    requirelogin: bool = False,
) -> dict[str, Any]:
    """Verify the session live through ``BlogUserInfo.naver`` (read-only HTTP).

    Returns ``{"loggedin", "blogid", "nickname", "httpstatus", ...}`` and refreshes
    the blogid cache when logged in. With ``requirelogin=True`` a logged-out
    session raises ``SESSIONEXPIRED``.
    """
    store = SessionStore(sessionfile)
    result = checksession(state, path=str(store.path), fetcher=fetcher, timeout=timeout)
    if result.get("loggedin") and result.get("blogid") and store.path.exists():
        current = state if state is not None else store.load()
        if current is not None:
            metamodule.writemeta(store.path, current, result["blogid"], result.get("nickname"))
    if requirelogin and not result.get("loggedin"):
        raise SessionError(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSIONEXPIRED,
        )
    return result


def pair(
    tokenfile: str | Path | None = None,
    *,
    rotate: bool = False,
    reveal: bool = False,
) -> dict[str, Any]:
    """Create (or rotate) the extension pairing token file. The token value is never logged."""
    from . import receiver

    path = receiver.tokenpath(tokenfile)
    if rotate:
        token, created = receiver.rotatetoken(path), True
    else:
        token, created = receiver.ensuretoken(path)
    payload: dict[str, Any] = {"tokenfile": str(path), "created": bool(created), "rotated": bool(rotate)}
    if reveal:
        payload["token"] = token
    return payload


def serve(
    port: int | None = None,
    *,
    sessionfile: str | Path | None = None,
    tokenfile: str | Path | None = None,
) -> int:
    """Run the loopback receiver (127.0.0.1:8766 by default) until interrupted."""
    from . import receiver

    return receiver.serve(port, sessionpath=sessionfile, tokenfile=tokenfile)


__all__ = [
    "ALLOWEDCOOKIES",
    "ALLOWEDDOMAINS",
    "BLOGUSERINFOURL",
    "NAVERDOMAIN",
    "SessionError",
    "SessionStore",
    "check",
    "checksession",
    "clear",
    "cookiesummary",
    "defaultstatepath",
    "ensureloggedin",
    "filterallowed",
    "hasalllogin",
    "haslogincookies",
    "importcookieheader",
    "isallowedcookie",
    "isexpired",
    "loadstoragestate",
    "pair",
    "parsecookieheader",
    "save",
    "savestoragestate",
    "serve",
    "statefromcookiesfile",
    "status",
    "storagestatefromcookies",
    "summarizecookieheader",
    "validate",
]
