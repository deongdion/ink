"""로그인 확인 — 브라우저 없이 HTTP 로 ``BlogUserInfo.naver`` 만 읽는다.

예전에는 Playwright Chromium 을 띄워 같은 요청을 했다(세션 확인 한 번에 브라우저 전체
기동). 이제는 :mod:`components.net` 으로 쿠키 헤더만 붙여 보낸다.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .. import net
from ..errors import SESSIONEXPIRED, SESSIONMISSING
from .store import SessionStore, SessionError, hasalllogin

BLOGUSERINFOURL = "https://section.blog.naver.com/ajax/BlogUserInfo.naver"
FETCH = Callable[..., str]


def checksession(
    state: Mapping[str, Any] | None = None,
    *,
    path: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """세션으로 네이버에 로그인돼 있는지 확인한다(읽기만)."""
    store = SessionStore(path)
    state = state if state is not None else store.load()
    if not state:
        raise SessionError(
            "세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달하거나 `components.session.save()` 로 저장해 주세요",
            code=SESSIONMISSING,
        )
    cookies = store.cookiesforplaywright(state)
    if not hasalllogin(cookies):
        raise SessionError(
            "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인한 뒤 세션을 전달해 주세요",
            code=SESSIONMISSING,
        )
    cookievalue = net.cookieheader(cookies=cookies)
    fetch = fetcher or net.fetchtext
    text = fetch(
        BLOGUSERINFOURL,
        headers={"Accept": net.ACCEPTJSON, "Referer": "https://blog.naver.com/"},
        cookie=cookievalue,
        timeout=timeout,
    )
    try:
        payload = net.parsejson(text)
    except net.NetError:
        payload = {}
    result = payload.get("result") if isinstance(payload, Mapping) else {}
    if not isinstance(result, Mapping):
        result = {}
    logged = bool(result.get("isLoggedIn"))
    found = str(result.get("domainIdOrUserId") or "") or None
    return {
        "loggedin": logged,
        "blogid": found,
        "nickname": result.get("nickName") or None,
        "httpstatus": 200,
        **({} if logged else {"reason": "네이버가 로그인 안 됨이라고 답했습니다 — 쿠키가 만료됐을 수 있어요"}),
    }


def ensureloggedin(state: Mapping[str, Any] | None = None, *, path: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """확인해서 로그인이 안 돼 있으면 ``SESSIONEXPIRED`` 로 멈춘다."""
    result = checksession(state, path=path, **kwargs)
    if not result.get("loggedin"):
        raise SessionError(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSIONEXPIRED,
        )
    return result
