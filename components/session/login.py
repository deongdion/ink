"""로컬 데스크톱 디버그용 — 화면 있는 브라우저에서 사람이 직접 로그인한다.

평소 길은 브라우저 확장 → PC loopback 수신기다. 이 모듈은 화면이 있는 로컬
환경에서만 쓰는 보조 수단이다(자동 로그인·캡차 우회 없음).
"""

from __future__ import annotations

import time
from pathlib import Path

from ..errors import PLAYWRIGHT_MISSING
from .store import SessionError, SessionStore

LOGIN_URL = "https://nid.naver.com/nidlogin.login?mode=form&url=https%3A%2F%2Fblog.naver.com%2F"


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:  # pragma: no cover - 선택 의존성
        raise SessionError(
            "playwright 가 설치돼 있지 않습니다 — `pip install 'nbcomponents[publish]'` 뒤 "
            "`playwright install chromium` 을 실행하세요.",
            code=PLAYWRIGHT_MISSING,
        ) from error
    return sync_playwright()


def login_interactive(
    path: str | Path | None = None,
    *,
    headless: bool = False,
    timeout: int = 300,
    login_url: str = LOGIN_URL,
) -> Path:
    """브라우저를 열어 사람이 로그인하게 하고, 끝나면 세션을 저장한다."""
    store = SessionStore(path, allow_legacy=False)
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
                    target = store.save(state)
                    print(f"세션을 저장했어요: {target}")
                    return target
                page.wait_for_timeout(1000)
            raise SessionError(
                f"{timeout}초 안에 로그인이 끝나지 않았습니다. --timeout 을 늘리거나 브라우저 확장으로 세션을 전달하세요.",
                exit_code=1,
            )
        finally:
            context.close()
            browser.close()
