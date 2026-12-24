"""원격 세션 수신기(ink.bloub.app)에서 세션을 읽는다 — 표준 라이브러리만, 새 의존성 0.

    from components import session

    state = session.fetch("https://ink.bloub.app", token="기기토큰")
    state = session.fetch("https://ink.bloub.app", token="기기토큰", blog="myblog")

``GET /session`` 이 돌려준 AES-GCM 복호화 세션을 로컬 ``state.json`` 과 같은
Playwright storage_state 모양(``{"cookies": [...], "origins": []}``)으로 돌려준다.
허용 쿠키(NID_AUT·NID_SES)만 남기고, 쿠키 값·토큰은 로그나 예외 메시지에 남기지 않는다.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ..errors import CORRUPT, DENIED, MISSING, UNREACHABLE
from .store import COOKIES, Error, filter as clean, wrap

BASE = "https://ink.bloub.app"
# Cloudflare 가 파이썬 기본 UA 를 막는다(1010) — 브라우저 UA 를 붙인다.
AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)


def fetch(
    url: str = BASE,
    token: str | None = None,
    blog: str | None = None,
    *,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """``GET {url}/session`` → ``Store`` 가 읽는 state 사전(``{"cookies", "origins"}``)."""
    base = (url or BASE).rstrip("/")
    if not base.startswith("https://") and not base.startswith(("http://127.0.0.1", "http://localhost")):
        raise Error("원격 세션 주소는 https:// 여야 합니다(로컬이면 http://127.0.0.1)", exitcode=2)
    if not token:
        raise Error("기기 토큰이 필요합니다 — 페어링으로 발급받은 토큰을 넘겨 주세요", code=DENIED, exitcode=2)
    address = base + "/session"
    if blog:
        address += "?" + urllib.parse.urlencode({"blog": blog})
    request = urllib.request.Request(
        address,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Error("기기 토큰이 맞지 않거나 폐기됐습니다", code=DENIED, exitcode=1) from error
        if error.code == 404:
            raise Error("원격에 저장된 세션이 없습니다 — 확장이 아직 전달하지 않았습니다", code=MISSING, exitcode=1) from error
        raise Error(f"원격 세션을 읽지 못했습니다 (HTTP {error.code})", code=CORRUPT, exitcode=1) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise Error(
            f"원격 세션 수신기에 닿지 못했습니다: {getattr(error, 'reason', error)}",
            code=UNREACHABLE,
            exitcode=1,
        ) from error
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Error("원격 응답이 JSON 이 아닙니다", code=CORRUPT, exitcode=1) from error
    state = data.get("state") if isinstance(data, dict) else None
    cookies = state.get("cookies") if isinstance(state, dict) else None
    if not isinstance(cookies, list):
        raise Error("원격 응답에 세션 쿠키가 없습니다", code=CORRUPT, exitcode=1)
    picked = clean(cookies)
    names = {cookie["name"] for cookie in picked}
    absent = [name for name in COOKIES if name not in names]
    if absent:
        raise Error(f"원격 세션에 로그인 쿠키가 빠졌습니다: {', '.join(absent)}", code=MISSING, exitcode=1)
    return wrap(picked)
