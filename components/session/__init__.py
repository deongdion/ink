"""Naver login session — store, check, loopback receiver, blog_id cache.

Public API::

    from components import session

    session.save("NID_AUT=...; NID_SES=...")          # or a storage_state dict / file
    session.status()                                   # {"found", "has_login", "names", ...}
    session.status(check=True)                         # also verifies live via HTTP
    session.check()                                    # {"logged_in", "blog_id", "nick_name", ...}
    session.pair()                                     # pairing token file for the extension
    session.serve()                                    # loopback receiver on 127.0.0.1:8766
    session.clear()                                    # delete session file (+ blog_id cache)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from ..errors import SESSION_EXPIRED, SESSION_MISSING
from . import meta as _meta
from .check import BLOG_USER_INFO_URL, check_session, ensure_logged_in
from .store import (
    ALLOWED_COOKIES,
    ALLOWED_DOMAINS,
    NAVER_DOMAIN,
    SessionError,
    SessionStore,
    _cookie,
    cookie_summary,
    default_state_path,
    filter_allowed,
    has_all_login,
    has_login_cookies,
    import_cookie_header,
    is_allowed_cookie,
    is_expired,
    load_storage_state,
    parse_cookie_header,
    save_storage_state,
    state_from_cookies_file,
    storage_state_from_cookies,
    summarize_cookie_header,
    validate,
)


def _state_from(source: Any) -> dict[str, Any]:
    """Cookie header string / cookie list / storage_state mapping → storage_state dict."""
    if isinstance(source, str):
        return storage_state_from_cookies(parse_cookie_header(source))
    if isinstance(source, Mapping):
        cookies = source.get("cookies")
        if isinstance(cookies, list):
            return dict(source)
        if source.get("name") and source.get("value"):
            return storage_state_from_cookies([dict(source)])
        raise SessionError("세션 사전에는 cookies 목록이 있어야 합니다", exit_code=2)
    if isinstance(source, Iterable):
        items = [dict(item) for item in source if isinstance(item, Mapping)]
        if not items:
            raise SessionError("쿠키가 하나도 없습니다", exit_code=2)
        return storage_state_from_cookies(items)
    raise SessionError("세션은 쿠키 문자열 · 쿠키 목록 · storage_state 사전 중 하나여야 합니다", exit_code=2)


def save(source: Any, session_file: str | Path | None = None) -> Path:
    """Save a Naver session (NID_AUT · NID_SES only) and invalidate the blog_id cache."""
    return SessionStore(session_file).save(_state_from(source))


def clear(session_file: str | Path | None = None) -> bool:
    """Delete the saved session file and its blog_id cache. True if a file was removed."""
    return SessionStore(session_file).clear()


def status(
    session_file: str | Path | None = None,
    *,
    check: bool = False,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Session metadata only (never cookie values).

    With ``check=True`` the session is also verified live against Naver and the
    result is put under ``"checked"``; a missing session raises ``SESSION_MISSING``
    and a logged-out one raises ``SESSION_EXPIRED``.
    """
    store = SessionStore(session_file)
    summary = store.summary()
    payload: dict[str, Any] = {
        "found": bool(summary["found"]),
        "has_login": bool(summary["has_login"]),
        "names": list(summary["names"]),
        "cookies": int(summary["cookies"]),
        "expires_at": summary["expires_at"],
        "path": str(store.path),
    }
    if not check:
        return payload
    if not payload["found"]:
        raise SessionError(
            "세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달하거나 `components.session.save()` 로 저장해 주세요",
            code=SESSION_MISSING,
            details={"path": str(store.path)},
        )
    result = check_session(path=str(store.path), fetcher=fetcher, timeout=timeout)
    payload["checked"] = result
    if not result.get("logged_in"):
        raise SessionError(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSION_EXPIRED,
            details={"path": str(store.path)},
        )
    state = store.load()
    if state is not None and result.get("blog_id"):
        _meta.write_meta(store.path, state, result["blog_id"], result.get("nick_name"))
    return payload


def check(
    session_file: str | Path | None = None,
    *,
    state: Mapping[str, Any] | None = None,
    fetcher: Callable[..., str] | None = None,
    timeout: float = 15.0,
    require_login: bool = False,
) -> dict[str, Any]:
    """Verify the session live through ``BlogUserInfo.naver`` (read-only HTTP).

    Returns ``{"logged_in", "blog_id", "nick_name", "http_status", ...}`` and refreshes
    the blog_id cache when logged in. With ``require_login=True`` a logged-out
    session raises ``SESSION_EXPIRED``.
    """
    store = SessionStore(session_file)
    result = check_session(state, path=str(store.path), fetcher=fetcher, timeout=timeout)
    if result.get("logged_in") and result.get("blog_id") and store.path.exists():
        current = state if state is not None else store.load()
        if current is not None:
            _meta.write_meta(store.path, current, result["blog_id"], result.get("nick_name"))
    if require_login and not result.get("logged_in"):
        raise SessionError(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSION_EXPIRED,
        )
    return result


def pair(
    token_file: str | Path | None = None,
    *,
    rotate: bool = False,
    reveal: bool = False,
) -> dict[str, Any]:
    """Create (or rotate) the extension pairing token file. The token value is never logged."""
    from . import receiver

    path = receiver.token_path(token_file)
    if rotate:
        token, created = receiver.rotate_token(path), True
    else:
        token, created = receiver.ensure_token(path)
    payload: dict[str, Any] = {"token_file": str(path), "created": bool(created), "rotated": bool(rotate)}
    if reveal:
        payload["token"] = token
    return payload


def serve(
    port: int | None = None,
    *,
    session_file: str | Path | None = None,
    token_file: str | Path | None = None,
) -> int:
    """Run the loopback receiver (127.0.0.1:8766 by default) until interrupted."""
    from . import receiver

    return receiver.serve(port, session_path=session_file, token_file=token_file)


__all__ = [
    "ALLOWED_COOKIES",
    "ALLOWED_DOMAINS",
    "BLOG_USER_INFO_URL",
    "NAVER_DOMAIN",
    "SessionError",
    "SessionStore",
    "check",
    "check_session",
    "clear",
    "cookie_summary",
    "default_state_path",
    "ensure_logged_in",
    "filter_allowed",
    "has_all_login",
    "has_login_cookies",
    "import_cookie_header",
    "is_allowed_cookie",
    "is_expired",
    "load_storage_state",
    "pair",
    "parse_cookie_header",
    "save",
    "save_storage_state",
    "serve",
    "state_from_cookies_file",
    "status",
    "storage_state_from_cookies",
    "summarize_cookie_header",
    "validate",
]
