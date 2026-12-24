"""원격 세션 수신기(ink.bloub.app)에서 세션을 읽는다 — 표준 라이브러리만, 새 의존성 0.

    from components import session

    state = session.fetch("https://ink.bloub.app", token="기기토큰")
    state = session.fetch("https://ink.bloub.app", token="기기토큰", blog="myblog")
    state = session.fetch("https://ink.bloub.app", token="기기토큰", refresh=True)
    pair = session.claim("482913")          # 확장이 보여 준 6자리 코드 → 영구 기기 토큰

``GET /session`` 이 돌려준 AES-GCM 복호화 세션을 로컬 ``state.json`` 과 같은
Playwright storage_state 모양(``{"cookies": [...], "origins": []}``)으로 돌려준다.
허용 쿠키(NID_AUT·NID_SES)만 남기고, 쿠키 값·토큰은 로그나 예외 메시지에 남기지 않는다.

``refresh=True`` 는 ``GET /session?refresh=1`` 이다 — 브라우저 확장이 켜져 있으면 그 자리에서
최신 쿠키를 올려 ``source: "live"``, 꺼져 있거나 잠시 안에 안 오면 서버에 마지막으로 저장된
캐시 세션을 ``source: "cache"`` 로 돌려준다(최대 약 8초 기다린다).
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


def _base(url: str | None) -> str:
    base = (url or BASE).rstrip("/")
    if not base.startswith("https://") and not base.startswith(("http://127.0.0.1", "http://localhost")):
        raise Error("원격 세션 주소는 https:// 여야 합니다(로컬이면 http://127.0.0.1)", exitcode=2)
    return base


def _json(request: urllib.request.Request, timeout: float, what: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Error("기기 토큰이 맞지 않거나 폐기됐습니다", code=DENIED, exitcode=1) from error
        if error.code == 404:
            raise Error("원격에 저장된 세션이 없습니다 — 확장이 아직 전달하지 않았습니다", code=MISSING, exitcode=1) from error
        detail = ""
        try:
            body = json.loads(error.read().decode("utf-8"))
            if isinstance(body, dict):
                detail = str(body.get("error") or "")
        except Exception:  # noqa: BLE001 — 오류 본문은 있으면 쓰고 없으면 넘어간다
            detail = ""
        if error.code == 400 and detail:
            raise Error(detail, code=DENIED, exitcode=1) from error
        raise Error(f"원격 {what}를 처리하지 못했습니다 (HTTP {error.code})", code=CORRUPT, exitcode=1) from error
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
    if not isinstance(data, dict):
        raise Error("원격 응답이 JSON 객체가 아닙니다", code=CORRUPT, exitcode=1)
    return data


def fetch(
    url: str = BASE,
    token: str | None = None,
    blog: str | None = None,
    *,
    refresh: bool = False,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """``GET {url}/session`` → ``Store`` 가 읽는 state 사전(``{"cookies", "origins"}``)."""
    base = _base(url)
    if not token:
        raise Error("기기 토큰이 필요합니다 — 페어링으로 발급받은 토큰을 넘겨 주세요", code=DENIED, exitcode=2)
    params: dict[str, Any] = {}
    if blog:
        params["blog"] = blog
    if refresh:
        params["refresh"] = "1"
    address = base + "/session" + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(
        address,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": AGENT},
        method="GET",
    )
    data = _json(request, timeout, "세션")
    state = data.get("state")
    cookies = state.get("cookies") if isinstance(state, dict) else None
    if not isinstance(cookies, list):
        raise Error("원격 응답에 세션 쿠키가 없습니다", code=CORRUPT, exitcode=1)
    picked = clean(cookies)
    names = {cookie["name"] for cookie in picked}
    absent = [name for name in COOKIES if name not in names]
    if absent:
        raise Error(f"원격 세션에 로그인 쿠키가 빠졌습니다: {', '.join(absent)}", code=MISSING, exitcode=1)
    return wrap(picked)


def claim(
    code: str,
    url: str = BASE,
    *,
    device: str = "agent",
    timeout: float = 15.0,
) -> dict[str, Any]:
    """확장이 보여 준 6자리 코드를 영구 기기 토큰으로 바꾼다 — ``POST {url}/pair/claim``.

    돌려주는 사전: ``{"token", "blog", "user", "nick", "id", "device", "role", "created"}``.
    토큰 원문은 이 반환값에만 있고 로그·예외 문구에는 남기지 않는다.
    """
    base = _base(url)
    digits = str(code or "").strip()
    if len(digits) != 6 or not digits.isdigit():
        raise Error("6자리 숫자 페어링 코드가 필요합니다", code=CORRUPT, exitcode=2)
    body = json.dumps({"code": digits, "device": device}).encode("utf-8")
    request = urllib.request.Request(
        base + "/pair/claim",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": AGENT,
        },
        method="POST",
    )
    data = _json(request, timeout, "페어링 코드")
    token = data.get("token")
    if not data.get("ok") or not isinstance(token, str) or len(token) < 32:
        raise Error("원격 응답에 기기 토큰이 없습니다", code=CORRUPT, exitcode=1)
    return {
        "token": token,
        "blog": str(data.get("blog") or ""),
        "user": str(data.get("user") or ""),
        "nick": str(data.get("nick") or ""),
        "id": str(data.get("id") or ""),
        "device": str(data.get("device") or device),
        "role": str(data.get("role") or "agent"),
        "created": str(data.get("created") or ""),
    }
