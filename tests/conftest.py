"""테스트 공통 — 문서·페이지 대역."""

from __future__ import annotations

from typing import Any, Callable

import pytest

from components.content import fill as fillmodule
from components.content.theme import Theme


@pytest.fixture()
def theme() -> Theme:
    return Theme.default()


@pytest.fixture()
def simpledocument(theme: Theme) -> dict[str, Any]:
    content = {
        "title": "테스트 글",
        "texts": ["첫째 칸 본문", "둘째 칸 본문", "셋째 칸 본문"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    return fillmodule.fill("simple", content, theme=theme).document


class FakePage:
    """``page.evaluate`` 만 흉내 내는 대역 — 발행기는 이걸로 테스트한다."""

    def __init__(self, handler: Callable[[str, Any], Any] | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.url = "https://blog.naver.com/myblog/postwrite"
        self.handler = handler or (lambda script, arg: None)

    def goto(self, url: str, **kwargs: Any) -> None:
        self.calls.append(("goto", url))
        self.url = url

    def evaluate(self, script: str, arg: Any = None) -> Any:
        self.calls.append((script, arg))
        return self.handler(script, arg)

    def wait_for_timeout(self, ms: float) -> None:
        pass

    def screenshot(self, path: str, full_page: bool = False) -> None:
        pass

    def scripts(self, needle: str) -> list[Any]:
        return [arg for script, arg in self.calls if needle in script]

    def scriptfor(self, needle: str) -> str | None:
        return next((script for script, unused in self.calls if needle in script), None)
