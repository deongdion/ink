"""Playwright 브라우저 하나 — 발행·통계·애드포스트가 같이 쓰는 얇은 껍데기.

피클/서버에서 단독으로 돈다. 사용자 PC나 크롬 확장에 기대지 않는다.
로그인은 :mod:`nb_components.session` 의 ``storage_state.json``(쿠키)으로 넘긴다.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Iterable, Mapping


class BrowserError(RuntimeError):
    """브라우저를 열지 못했을 때."""


class BrowserSession:
    """페이지 하나와 그 쿠키를 들고 있는 최소 세션."""

    def __init__(
        self,
        *,
        storage_state: str | Path | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        slow_mo: int = 0,
        timeout_ms: int = 60000,
        page: Any = None,
        user_agent: str | None = None,
    ) -> None:
        self.storage_state = storage_state
        self.cookies_in = cookies
        self.headless = headless
        self.slow_mo = slow_mo
        self.timeout_ms = timeout_ms
        self.page = page
        self.user_agent = user_agent
        self._owned = page is None
        self._play = None
        self._browser = None
        self.context = None

    def __enter__(self) -> "BrowserSession":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def start(self) -> "BrowserSession":
        if self.page is not None:
            return self
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:  # pragma: no cover - 선택 의존성
            raise BrowserError(
                "playwright 가 필요합니다 — `pip install 'nb-components[publish]'` 뒤 "
                "`playwright install chromium`"
            ) from error
        from . import session as session_mod

        state = (
            self.storage_state
            if isinstance(self.storage_state, Mapping)
            else session_mod.load_storage_state(self.storage_state, self.cookies_in)
        )
        if not state:
            raise BrowserError(
                "네이버 로그인 세션이 없습니다 — `nb-blog session import --cookie \"NID_AUT=...; NID_SES=...\"` "
                "또는 `nb-blog login --headed` 로 storage_state.json 을 만들어 주세요"
            )
        self._play = sync_playwright().start()
        self._browser = self._play.chromium.launch(headless=self.headless, slow_mo=self.slow_mo)
        options: dict[str, Any] = {"storage_state": state}
        if self.user_agent:
            options["user_agent"] = self.user_agent
        self.context = self._browser.new_context(**options)
        self.page = self.context.new_page()
        return self

    def close(self) -> None:
        if not self._owned:
            return
        for closer in (self.context, self._browser):
            try:
                closer.close()  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
        try:
            self._play.stop()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        self._play = self._browser = self.context = self.page = None

    # -- 쓰기 --------------------------------------------------------------
    def goto(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if arg is None:
            return self.page.evaluate(script)
        return self.page.evaluate(script, arg)

    def wait(self, seconds: float) -> None:
        try:
            self.page.wait_for_timeout(seconds * 1000)
        except AttributeError:
            time.sleep(seconds)

    def cookies(self) -> list[dict[str, Any]]:
        """지금 브라우저의 쿠키 — HttpOnly 포함."""
        if self.context is not None:
            return [dict(cookie) for cookie in self.context.cookies()]
        getter = getattr(self.page, "cookies", None)
        return [dict(cookie) for cookie in (getter() if callable(getter) else [])]

    @property
    def url(self) -> str:
        return str(getattr(self.page, "url", ""))

    def screenshot(self, path: str) -> str:
        self.page.screenshot(path=path, full_page=False)
        return path
