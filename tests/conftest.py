"""테스트 공통 — 문서·세션·페이지 대역."""

from __future__ import annotations

import json
from typing import Any, Callable, Mapping

import pytest

from nb_components import fill as fill_module
from nb_components.theme import Theme


@pytest.fixture()
def theme() -> Theme:
    return Theme.default()


@pytest.fixture()
def simple_document(theme: Theme) -> dict[str, Any]:
    content = {
        "title": "테스트 글",
        "texts": ["첫째 칸 본문", "둘째 칸 본문", "셋째 칸 본문"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    return fill_module.fill("simple", content, theme=theme).document


class FakePage:
    """``page.evaluate`` 만 흉내 내는 대역 — 발행기는 이걸로 테스트한다."""

    def __init__(self, handler: Callable[[str, Any], Any] | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.url = "https://blog.naver.com/deongdion/postwrite"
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

    def script_for(self, needle: str) -> str | None:
        return next((script for script, _ in self.calls if needle in script), None)


class FakeSession:
    """브라우저 세션 대역 — 통계/애드포스트가 부르는 fetch 를 가로챈다."""

    def __init__(
        self,
        cookies: list[dict[str, Any]] | None = None,
        responder: Callable[[str, Mapping[str, str]], tuple[int, Any]] | None = None,
    ) -> None:
        self._cookies = cookies if cookies is not None else []
        self.responder = responder or (lambda url, headers: (200, {}))
        self.requests: list[dict[str, Any]] = []
        self.url = ""

    def start(self) -> "FakeSession":
        return self

    def close(self) -> None:
        pass

    def goto(self, url: str) -> None:
        self.url = url

    def wait(self, seconds: float) -> None:
        pass

    def cookies(self) -> list[dict[str, Any]]:
        return list(self._cookies)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if "fetch" in script:
            if isinstance(arg, str):
                url, headers = arg, {}
            else:
                url = str((arg or {}).get("url") or "")
                headers = dict((arg or {}).get("headers") or {})
            self.requests.append({"url": url, "headers": headers})
            status, data = self.responder(url, headers)
            text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            return {"status": status, "text": text, "url": url}
        return None
