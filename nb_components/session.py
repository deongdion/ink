"""네이버 로그인 세션 — 사용자 PC 없이 피클/서버에서 쓰는 길.

세 가지 길이 있고, 셋 다 같은 ``storage_state.json`` 을 만든다.

1. **쿠키 붙여넣기(가장 실용적)** — 브라우저 개발자도구에서 복사한 쿠키 문자열을
   그대로 넣는다::

       nb-blog session import --cookie "NID_AUT=...; NID_SES=..." --out storage_state.json

   환경변수로도 된다: ``NAVER_NID_AUT`` · ``NAVER_NID_SES`` · ``NAVER_COOKIE``.

2. **로그인 화면에서 직접 로그인** — 화면이 있는 환경(서버 데스크톱·noVNC)에서
   브라우저를 열어 로그인하고 세션을 저장한다::

       nb-blog login --headed --out storage_state.json

3. **이미 있는 세션 파일** — Playwright 의 ``storage_state.json`` 을 그대로 준다.

세션 파일에는 로그인 쿠키가 들어 있다. 저장은 소유자만 읽게(0600) 하고,
깃에는 절대 올리지 않는다(.gitignore 에 들어 있다).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

ENV_STATE = "NB_STORAGE_STATE"
ENV_COOKIE = "NAVER_COOKIE"
ENV_AUT = "NAVER_NID_AUT"
ENV_SES = "NAVER_NID_SES"
DEFAULT_STATE = "~/.nb_components/naver_storage_state.json"
NAVER_DOMAIN = ".naver.com"


class SessionError(RuntimeError):
    """세션이 없거나 로그인이 안 됐을 때."""


def default_state_path() -> Path:
    env = os.environ.get(ENV_STATE)
    return Path(env).expanduser() if env else Path(DEFAULT_STATE).expanduser()


def _cookie(name: str, value: str, domain: str = NAVER_DOMAIN, **extra: Any) -> dict[str, Any]:
    cookie = {
        "name": name,
        "value": value,
        "domain": domain,
        "path": "/",
        "expires": -1,
        "httpOnly": True,
        "secure": True,
        "sameSite": "None",
    }
    cookie.update(extra)
    return cookie


def parse_cookie_header(text: str, domain: str = NAVER_DOMAIN) -> list[dict[str, Any]]:
    """``"NID_AUT=...; NID_SES=..."`` → Playwright 쿠키 목록.

    JSON 목록이나 ``storage_state.json`` 전문을 줘도 된다.
    """
    raw = (text or "").strip()
    if not raw:
        raise SessionError("쿠키 문자열이 비었습니다")
    if raw.startswith("{") or raw.startswith("["):
        data = json.loads(raw)
        if isinstance(data, Mapping) and isinstance(data.get("cookies"), list):
            return list(data["cookies"])
        if isinstance(data, list):
            return [dict(item) for item in data]
        raise SessionError("쿠키 JSON 은 목록이거나 {cookies: [...]} 여야 합니다")
    cookies = []
    for part in raw.replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if not name:
            continue
        cookies.append(_cookie(name, value.strip(), domain))
    if not cookies:
        raise SessionError("쿠키 문자열에서 이름=값을 하나도 못 찾았습니다")
    return cookies


def cookies_from_env() -> list[dict[str, Any]]:
    """환경변수에서 로그인 쿠키를 만든다 — 있으면 빈 목록이 아니다."""
    header = os.environ.get(ENV_COOKIE)
    if header:
        return parse_cookie_header(header)
    cookies = []
    aut, ses = os.environ.get(ENV_AUT), os.environ.get(ENV_SES)
    if aut:
        cookies.append(_cookie("NID_AUT", aut))
    if ses:
        cookies.append(_cookie("NID_SES", ses))
    return cookies


def storage_state_from_cookies(cookies: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    return {"cookies": [dict(cookie) for cookie in cookies], "origins": []}


def save_storage_state(state: Mapping[str, Any], path: str | Path | None = None) -> Path:
    """세션 저장 — 소유자만 읽을 수 있게(0600)."""
    target = Path(path).expanduser() if path else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return target


def import_cookie_header(cookie: str, path: str | Path | None = None) -> Path:
    """쿠키 문자열 → storage_state.json."""
    return save_storage_state(storage_state_from_cookies(parse_cookie_header(cookie)), path)


def load_storage_state(
    path: str | Path | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """세션 파일을 찾아 읽는다 — 경로·환경변수·쿠키 순서. 없으면 ``None``."""
    if cookies:
        return storage_state_from_cookies(cookies)
    env_cookies = cookies_from_env()
    if env_cookies:
        return storage_state_from_cookies(env_cookies)
    candidates = []
    if path:
        candidates.append(Path(path).expanduser())
    candidates.append(default_state_path())
    for candidate in candidates:
        if candidate.exists():
            data = json.loads(candidate.read_text(encoding="utf-8"))
            if not isinstance(data, Mapping) or "cookies" not in data:
                raise SessionError(f"세션 파일 모양이 아닙니다: {candidate}")
            return dict(data)
    return None


def has_login_cookies(state: Mapping[str, Any] | None) -> bool:
    if not state:
        return False
    names = {str(cookie.get("name")) for cookie in state.get("cookies") or []}
    return "NID_AUT" in names and "NID_SES" in names


def cookie_summary(state: Mapping[str, Any] | None) -> dict[str, Any]:
    """세션 파일의 쿠키 이름·만료만 — 값은 절대 내보내지 않는다."""
    if not state:
        return {"cookies": 0, "has_login": False}
    cookies = state.get("cookies") or []
    expires = [cookie.get("expires") for cookie in cookies if cookie.get("name") in ("NID_AUT", "NID_SES")]
    soonest = None
    for value in expires:
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if value and value > 0:
            soonest = value if soonest is None else min(soonest, value)
    return {
        "cookies": len(cookies),
        "has_login": has_login_cookies(state),
        "names": sorted({str(cookie.get("name")) for cookie in cookies}),
        "expires_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(soonest)) if soonest else None,
    }


# ---------------------------------------------------------------------------
# Playwright 로 확인·로그인
# ---------------------------------------------------------------------------


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:  # pragma: no cover - 선택 의존성
        raise SessionError(
            "playwright 가 설치돼 있지 않습니다 — `pip install 'nb-components[publish]'` 뒤 "
            "`playwright install chromium` 을 실행하세요."
        ) from error
    return sync_playwright()


def check_session(
    state: Mapping[str, Any] | None = None,
    *,
    blog_id: str | None = None,
    headless: bool = True,
    timeout_ms: int = 30000,
) -> dict[str, Any]:
    """세션으로 네이버에 들어가 로그인 상태를 확인한다(읽기만)."""
    state = state or load_storage_state()
    if not state:
        return {"ok": False, "logged_in": False, "reason": "세션 파일이 없습니다"}
    with _playwright() as play:
        browser = play.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=state)
        page = context.new_page()
        try:
            page.goto("https://blog.naver.com/", wait_until="domcontentloaded", timeout=timeout_ms)
            data = page.evaluate(
                """async () => {
                  const r = await fetch('https://section.blog.naver.com/ajax/BlogUserInfo.naver',
                    {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
                  const t = await r.text();
                  const i = t.indexOf('{');
                  return {status: r.status, text: i >= 0 ? t.slice(i, i + 4000) : t.slice(0, 400)};
                }"""
            )
            payload: dict[str, Any] = {}
            try:
                payload = json.loads(data.get("text") or "{}")
            except json.JSONDecodeError:
                pass
            result = payload.get("result") or {}
            logged = bool(result.get("isLoggedIn"))
            found = str(result.get("domainIdOrUserId") or "") or blog_id or ""
            return {
                "ok": logged,
                "logged_in": logged,
                "blog_id": found or None,
                "nick_name": result.get("nickName") or None,
                "http_status": data.get("status"),
                **({} if logged else {"reason": "네이버 응답이 로그인 안 됨이라고 합니다 — 쿠키가 만료됐을 수 있어요"}),
            }
        finally:
            context.close()
            browser.close()


def login_interactive(
    path: str | Path | None = None,
    *,
    headless: bool = False,
    timeout: int = 300,
    login_url: str = "https://nid.naver.com/nidlogin.login?mode=form&url=https%3A%2F%2Fblog.naver.com%2F",
) -> Path:
    """브라우저를 열어 사람이 로그인하게 하고, 끝나면 세션을 저장한다.

    화면이 없는 서버(headless)에서는 사람이 누를 수 없으므로, 쿠키 붙여넣기
    (:func:`import_cookie_header`)를 쓰는 편이 낫다.
    """
    with _playwright() as play:
        browser = play.chromium.launch(headless=headless)
        context = browser.new_context()
        page = context.new_page()
        print("브라우저에서 네이버에 로그인해 주세요. 로그인이 끝나면 자동으로 저장합니다…")
        page.goto(login_url, wait_until="domcontentloaded")
        deadline = time.time() + timeout
        try:
            while time.time() < deadline:
                names = {cookie.get("name") for cookie in context.cookies()}
                if "NID_AUT" in names and "NID_SES" in names:
                    time.sleep(1.0)
                    state = context.storage_state()
                    target = save_storage_state(state, path)
                    print(f"세션을 저장했어요: {target}")
                    return target
                page.wait_for_timeout(1000)
            raise SessionError(
                f"{timeout}초 안에 로그인이 끝나지 않았습니다. --timeout 을 늘리거나 쿠키를 직접 넣어 주세요."
            )
        finally:
            context.close()
            browser.close()


def state_from_cookies_file(path: str | Path) -> dict[str, Any]:
    """텍스트 쿠키 파일(한 줄 또는 JSON) → storage_state."""
    return storage_state_from_cookies(parse_cookie_header(Path(path).read_text(encoding="utf-8")))


def summarize_cookie_header(cookie: str) -> list[str]:
    """쿠키 문자열의 이름만 — 로그·보고에 값을 남기지 않기 위해."""
    return [str(cookie.get("name")) for cookie in parse_cookie_header(cookie)]


def domain_of(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc or url
