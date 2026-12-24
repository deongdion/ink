"""로그인 확인 — 브라우저 없이 HTTP 로 ``BlogUserInfo.naver`` 만 읽는다.

예전에는 Playwright Chromium 을 띄워 같은 요청을 했다(세션 확인 한 번에 브라우저 전체
기동). 이제는 :mod:`components.net` 으로 쿠키 헤더만 붙여 보낸다.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .. import net
from ..errors import EXPIRED, MISSING
from .store import Store, Error, both

ENDPOINT = "https://section.blog.naver.com/ajax/BlogUserInfo.naver"
FETCH = Callable[..., str]


def verify(
    state: Mapping[str, Any] | None = None,
    *,
    path: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """세션으로 네이버에 로그인돼 있는지 확인한다(읽기만)."""
    store = Store(path)
    state = state if state is not None else store.load()
    if not state:
        raise Error(
            "세션 파일이 없습니다 — session.save(session.fetch(token=토큰)) 로 받아 저장하세요. 토큰은 확장의 6자리 코드를 session.claim(code) 에 넣어 받습니다(README 2장)",
            code=MISSING,
        )
    cookies = store.usable(state)
    if not both(cookies):
        raise Error(
            "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인하면 확장이 새로 올립니다. 그다음 session.save(session.fetch(token=토큰)) 로 다시 받으세요",
            code=MISSING,
        )
    line = net.header(cookies=cookies)
    fetch = fetcher or net.text
    text = fetch(
        ENDPOINT,
        headers={"Accept": net.JSON, "Referer": "https://blog.naver.com/"},
        cookie=line,
        timeout=timeout,
    )
    try:
        payload = net.parse(text)
    except net.Error:
        payload = {}
    result = payload.get("result") if isinstance(payload, Mapping) else {}
    if not isinstance(result, Mapping):
        result = {}
    logged = bool(result.get("isLoggedIn"))
    found = str(result.get("domainIdOrUserId") or "") or None
    return {
        "signed": logged,
        "id": found,
        "nick": result.get("nickName") or None,
        "status": 200,
        **({} if logged else {"reason": "네이버가 로그인 안 됨이라고 답했습니다 — 쿠키가 만료됐을 수 있어요"}),
    }


def ensure(state: Mapping[str, Any] | None = None, *, path: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """확인해서 로그인이 안 돼 있으면 ``EXPIRED`` 로 멈춘다."""
    result = verify(state, path=path, **kwargs)
    if not result.get("signed"):
        raise Error(
            result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=EXPIRED,
        )
    return result
