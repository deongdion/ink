"""네이버 응답 읽기 — HTTP 한 곳에 모은 얇은 껍데기.

카테고리 조회와 로그인 확인이 공개 주소를 읽는다(비공개 블로그만 세션 쿠키를
붙인다). 표준 라이브러리만 쓴다 — 이 패키지의 핵심 의존성은 PyYAML 하나뿐이다.

응답 몇 가지는 JSON 앞에 ``)]}',`` 같은 가드 문자열을 붙여 온다(네이버가
스크립트 삽입을 막으려고 쓰는 관례). :func:`parse_json` 이 걷어낸다.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterable, Mapping

UA_PC = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
ACCEPT_JSON = "application/json, text/plain, */*"
ACCEPT_HTML = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,"
    "image/webp,image/apng,*/*;q=0.8"
)


class NetError(RuntimeError):
    """네이버가 응답하지 않거나 막았을 때."""

    def __init__(self, message: str, *, status: int = 0, url: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.url = url


def parse_json(text: str) -> Any:
    """JSON 앞의 가드(``)]}',``)와 BOM 을 걷어내고 읽는다."""
    raw = (text or "").lstrip("\ufeff \t\r\n")
    for guard in ("while(1);", "for(;;);", ")]}',"):
        if raw.startswith(guard):
            raw = raw[len(guard):].lstrip()
            break
    start = raw.find("{")
    if start > 0:
        raw = raw[start:]
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise NetError(f"JSON 응답을 읽지 못했습니다: {error}") from error


def cookie_header(
    *,
    cookies: Iterable[Mapping[str, Any]] | None = None,
    cookie: str | None = None,
    storage_state: Mapping[str, Any] | str | None = None,
) -> str:
    """세션·쿠키 문자열 → ``Cookie`` 헤더 값. 값은 밖으로 내보내지 않는다."""
    if cookie:
        return cookie.strip()
    pairs: list[str] = []
    if cookies:
        pairs = [f"{item.get('name')}={item.get('value')}" for item in cookies if item.get("name")]
    elif storage_state is not None:
        state: Mapping[str, Any] | None
        if isinstance(storage_state, Mapping):
            state = storage_state
        else:
            from .session.store import load_storage_state

            state = load_storage_state(storage_state)
        now = time.time()
        allowed = None
        try:
            from .session.store import ALLOWED_COOKIES

            allowed = set(ALLOWED_COOKIES)
        except Exception:  # noqa: BLE001 — 옛 호출 호환
            allowed = None
        for item in (state or {}).get("cookies") or []:
            name = item.get("name")
            if not name:
                continue
            if allowed is not None and name not in allowed:
                continue
            if "naver.com" not in str(item.get("domain") or "naver.com"):
                continue
            expires = item.get("expires")
            try:
                if expires and float(expires) > 0 and float(expires) < now:
                    continue
            except (TypeError, ValueError):
                pass
            pairs.append(f"{name}={item.get('value')}")
    return "; ".join(pairs)


def fetch_text(
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    encoding: str | None = None,
) -> str:
    """주소 하나를 읽어 글자로 돌려준다."""
    request = _request(url, headers=headers, cookie=cookie)
    return _open(request, url, timeout=timeout, encoding=encoding)


def post_form(
    url: str,
    fields: Mapping[str, Any],
    *,
    headers: Mapping[str, str] | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    encoding: str | None = None,
) -> str:
    """폼 값(``application/x-www-form-urlencoded``)을 보내고 응답 글자를 돌려준다."""
    body = urllib.parse.urlencode({key: value for key, value in fields.items()}).encode("utf-8")
    merged = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
    merged.update(headers or {})
    request = _request(url, headers=merged, cookie=cookie, data=body)
    return _open(request, url, timeout=timeout, encoding=encoding)


def _request(
    url: str,
    *,
    headers: Mapping[str, str] | None,
    cookie: str | None,
    data: bytes | None = None,
) -> urllib.request.Request:
    request_headers = {"User-Agent": UA_PC, "Accept": ACCEPT_JSON, "Accept-Language": "ko-KR,ko;q=0.9"}
    request_headers.update(headers or {})
    if cookie:
        request_headers["Cookie"] = cookie
    return urllib.request.Request(url, data=data, headers=request_headers)


def _open(
    request: urllib.request.Request,
    url: str,
    *,
    timeout: float,
    encoding: str | None,
) -> str:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 사용자가 준 주소
            data = response.read()
            getter = getattr(response.headers, "get_content_charset", None)
            charset = (getter() if callable(getter) else "") or "utf-8"
    except urllib.error.HTTPError as error:
        body = ""
        try:
            body = error.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise NetError(f"HTTP {error.code} — {url} {body}".strip(), status=error.code, url=url) from error
    except urllib.error.URLError as error:
        raise NetError(f"연결하지 못했습니다: {error.reason} — {url}", url=url) from error
    return data.decode(encoding or charset, "replace")


def fetch_json(
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: "Callable[..., str] | None" = None,
) -> Any:
    """주소 하나를 읽어 JSON 으로 푼다(``)]}',`` 가드 걷어냄)."""
    fetch = fetcher or fetch_text
    return parse_json(fetch(url, headers=headers, cookie=cookie, timeout=timeout))


def quote(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def with_params(url: str, params: Mapping[str, Any] | None) -> str:
    """빈 값은 빼고 쿼리를 붙인다."""
    if not params:
        return url
    clean = {key: value for key, value in params.items() if value not in (None, "")}
    return f"{url}?{urllib.parse.urlencode(clean)}"
