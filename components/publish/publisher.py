"""Playwright 발행기 — 사용자 PC도 크롬 확장도 없이 서버·에이전트에서 발행한다.

네이버 글쓰기 화면(``blog.naver.com/{블로그id}/postwrite``)을 Playwright 로 열고,
편집기가 쓰는 것과 **같은 길**로 문서를 얹는다.

1. 사진을 편집기 캔버스에 ``paste`` 이벤트로 붙여넣는다 → 네이버가 스스로 업로드한다.
2. 올라온 사진의 주소·치수를 읽어 발행 폼 문서를 만든다.
3. 문서 전체를 ``SmartEditor`` 의 ``setComponentList`` 로 갈아 끼운다.
4. 발행 대화상자에서 카테고리·태그·공개설정·예약 시각을 정하고 발행 단추를 누른다.

이 파일은 수명·순서만 잡는다. 사진은 :mod:`components.publish.images`, 페이지 안
읽기는 :mod:`components.publish.editor`, 확인은 :mod:`components.publish.verify` 에 있다.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

from .. import session
from ..content import publishform
from ..content.publishform import ALIGN, FONT, Upload
from ..editor import jsbridge
from . import editor as editormod
from . import images as imagesmod
from . import verify
from .plan import (
    URL,
    VISIBILITY,
    Missing,
    Blocked,
    Error,
    Plan,
    Result,
    log,
    code,
    dialog,
    when,
)

__all__ = [
    "URL",
    "VISIBILITY",
    "Missing",
    "Blocked",
    "Error",
    "Plan",
    "Result",
    "log",
    "dialog",
    "when",
    "tags",
    "Page",
    "Publisher",
    "heading",
    "run",
]


class Page:
    """``page.evaluate`` 만 쓰는 얇은 껍데기 — 테스트에서 갈아 끼울 수 있게."""

    def __init__(self, page: Any) -> None:
        self.rawpage = page

    def goto(self, url: str, timeout: int = 60000) -> None:
        self.rawpage.goto(url, wait_until="domcontentloaded", timeout=timeout)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if arg is None:
            return self.rawpage.evaluate(script)
        return self.rawpage.evaluate(script, arg)

    def screenshot(self, path: str) -> str:
        self.rawpage.screenshot(path=path, full_page=False)
        return path

    def wait(self, seconds: float) -> None:
        try:
            self.rawpage.wait_for_timeout(seconds * 1000)
        except AttributeError:
            time.sleep(seconds)

    @property
    def url(self) -> str:
        return str(getattr(self.rawpage, "url", ""))


class Publisher:
    """네이버 블로그 발행기.

    ``page`` 를 주면 브라우저를 열지 않는다(테스트·이미 열린 세션) — 이때 ``open``
    은 주소 이동만 한다.
    """

    def __init__(
        self,
        id: str,
        *,
        state: str | Path | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        slow: int = 0,
        font: str = FONT,
        align: str = ALIGN,
        timeout: int = 60000,
        dwell: int = 0,
        page: Any = None,
        shots: str | Path | None = None,
        channel: str | None = None,
        stealth: bool = True,
        locale: str = "ko-KR",
        zone: str = "Asia/Seoul",
        viewport: tuple[int, int] | None = None,
        options: Mapping[str, Any] | None = None,
    ) -> None:
        self.id = id
        self.state = state
        self.cookies = cookies
        self.headless = headless
        self.slow = slow
        self.font = font
        self.align = align
        self.timeout = timeout
        self.dwell = dwell
        self.shots = Path(shots) if shots else None
        self.channel = channel
        self.stealth = stealth
        self.locale = locale
        self.zone = zone
        self.viewport = viewport
        self.options = dict(options or {})
        self.last: dict[str, Any] = {}
        self.page: Any = Page(page) if page is not None and not isinstance(page, Page) else page
        self.owned = page is None
        self.play = None
        self.browser = None
        self.context = None
        self.ready = False
        self.warnings: list[str] = []

    # -- 수명 --------------------------------------------------------------
    def __enter__(self) -> "Publisher":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def start(self) -> "Publisher":
        if self.page is not None:
            return self
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:  # pragma: no cover - 선택 의존성
            raise Missing(
                "playwright 가 필요합니다 — `pip install 'ink[publish]'` 뒤 "
                "`playwright install chromium`",
                code="uninstalled",
            ) from error
        if isinstance(self.state, Mapping):
            state: Mapping[str, Any] | None = self.state
        else:
            state = session.readstate(self.state, self.cookies)
        if not state:
            raise Missing(
                "네이버 로그인 세션이 없습니다 — session.connect() 를 부르세요. "
                "처음이면 사용자에게 6자리 코드를 받아 session.connect('코드') 로 부릅니다",
                code="missing",
            )
        self.play = sync_playwright().start()
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if self.stealth and not self.headless:
            args.append("--start-maximized" if not self.viewport else "--window-size=1280,900")
        launch: dict[str, Any] = {
            "headless": self.headless,
            "slow_mo": self.slow,
            "args": args,
            "ignore_default_args": ["--enable-automation"],
        }
        if self.channel:
            try:
                self.browser = self.play.chromium.launch(channel=self.channel, **launch)
            except Exception as error:  # noqa: BLE001 — 크롬이 없으면 번들 크로미움
                self.warnings.append(f"{self.channel} 채널로 못 띄워 번들 크로미움을 씁니다: {error}")
                self.browser = self.play.chromium.launch(**launch)
        else:
            self.browser = self.play.chromium.launch(**launch)
        viewport = {"width": self.viewport[0], "height": self.viewport[1]} if self.viewport else None
        self.context = self.browser.new_context(
            storage_state=dict(state),
            locale=self.locale,
            timezone_id=self.zone,
            viewport=viewport,
        )
        if self.stealth:
            # 자동화 표시를 지우고, 플러그인·언어·크롬 객체를 실제 브라우저처럼 둔다
            self.context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
        self.page = Page(self.context.new_page())
        return self

    def close(self) -> None:
        self.ready = False
        if not self.owned:
            return
        for closer in (self.context, self.browser):
            try:
                closer.close()  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
        try:
            self.play.stop()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        self.play = self.browser = self.context = None
        self.page = None

    # -- 편집기 열기 --------------------------------------------------------
    def open(self, *, wait: bool = True) -> None:
        if self.page is None:
            self.start()
        url = URL.format(id=self.id)
        self.page.goto(url, timeout=self.timeout)
        self.install()
        if wait:
            self.wait()

    def install(self) -> str:
        version = self.page.evaluate(jsbridge.install())
        if version != jsbridge.VERSION:
            raise Error(f"브릿지 버전이 맞지 않습니다: {version}")
        return version

    def ensure(self) -> None:
        try:
            version = self.page.evaluate("window.pen && window.pen.version")
        except Exception:  # noqa: BLE001
            version = None
        if version != jsbridge.VERSION:
            self.install()

    def call(self, script: str, arg: Any = None) -> Any:
        self.ensure()
        return self.page.evaluate(script, arg)

    def wait(self, *, limit: int | None = None) -> dict[str, Any]:
        """편집기(mainFrame 또는 최상위 SmartEditor → 문서 서비스)가 준비될 때까지 본다."""
        deadline = time.time() + (limit or max(120, self.timeout // 1000))
        last: dict[str, Any] = {"ready": False, "stage": "start"}
        while time.time() < deadline:
            self.call(jsbridge.dismiss())
            last = self.call(jsbridge.probe()) or {}
            if last.get("ready"):
                self.ready = True
                return last
            self.page.wait(0.5)
        raise Error(
            f"네이버 글쓰기 화면이 준비되지 않았습니다 (마지막 단계: {last.get('stage')})"
        )

    def dismiss(self) -> dict[str, Any]:
        return self.call(jsbridge.dismiss())

    # -- 사진 --------------------------------------------------------------
    def upload(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, Any] | Iterable[Any] | None = None,
    ) -> tuple[dict[str, Upload], list[str]]:
        """문서의 사진 자리 → 붙여넣기 업로드. ``(src→업로드기록, 실패한 src)``."""
        return imagesmod.upload(self.call, document, images)

    # -- 네이버 읽기 (블로그 id·카테고리·링크 서명·지도) ---------------------
    def blog(self) -> dict[str, Any]:
        return editormod.blog(self.call)

    def fetch(self) -> list[dict[str, str]]:
        return editormod.fetch(self.call, self.id)

    def card(self, link: str) -> dict[str, Any]:
        return editormod.card(self.call, self.id, link)

    def static(self, latitude: float, longitude: float) -> str:
        return editormod.static(self.call, self.id, latitude, longitude)

    def prepare(self, document: dict[str, Any]) -> dict[str, Any]:
        """링크 서명·지도 그림을 채운다. 실패해도 나머지는 발행한다."""
        return editormod.prepare(self.call, self.id, document, self.warnings)

    # -- 문서 얹기 ----------------------------------------------------------
    def place(
        self,
        document: Mapping[str, Any],
        uploads: Mapping[str, Upload | Mapping[str, Any]],
        *,
        title: str = "",
        hero: str | None = None,
        signs: Mapping[str, Any] | None = None,
    ) -> int:
        payload = publishform.build(
            document,
            font=self.font,
            align=self.align,
            uploads=uploads,
            signs=signs or {},
            hero=hero if hero is not None else publishform.NIL,
        )
        script = jsbridge.place(payload["document"]["components"], title or heading(document),
                                         self.font, self.options or None)
        shot = self.call(script) or {}
        if shot.get("error"):
            raise Error(str(shot["error"]))
        self.last = shot
        return int(shot.get("skipped") or 0)

    def draft(self) -> dict[str, Any]:
        result = self.call(jsbridge.draft()) or {}
        if result.get("error"):
            raise Error(f"임시저장을 못 눌렀습니다: {result['error']}")
        self.page.wait(1.5)
        return result

    def publish(self, plan: Plan, *, source: str | None = None) -> dict[str, Any]:
        """발행 대화상자를 몰아 발행(또는 예약)한다."""
        form = dialog(plan)
        start = source or self.page.url
        try:
            result = self.call(jsbridge.dialog(form))
        except Exception as error:  # noqa: BLE001 — 대화상자 어느 단계든 여기로 온다
            message = reason(error)
            raise Blocked(
                f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {message}",
                code=code(message),
            ) from error
        if not isinstance(result, Mapping) or result.get("error"):
            message = str((result or {}).get("error") if isinstance(result, Mapping) else result)
            raise Blocked(
                f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {message}",
                code=code(message),
            )
        confirmed = self.confirm(start, plan)
        url = self.page.url if confirmed else None
        published = self.published(url) if (confirmed and url and plan.tags) else None
        return {
            "confirmed": confirmed,
            "url": url,
            "missed": int(result.get("missed") or 0),
            "detail": result.get("detail") or {},
            "tags": published,
            "steps": result.get("steps") or [],
        }

    def published(self, url: str, *, tries: int = 4, pause: float = 4.0) -> list[str] | None:
        """발행된 글에 실제로 붙은 태그 — 글의 태그 목록으로, 못 읽으면 RSS 의 ``<tag>`` 로."""
        found = self.labels(url)
        if found is not None:
            return found
        return verify.published(self.rss, url, tries=tries, pause=pause, wait=self.page.wait)

    def labels(self, url: str) -> list[str] | None:
        """글 하나의 태그 목록. 로그인한 화면에서 읽어 비공개 글도 보인다."""
        no = log(url)
        if not no:
            return None
        try:
            raw = self.page.evaluate(
                "async (path) => { const r = await fetch(path); return r.ok ? await r.text() : null; }",
                f"/BlogTagListInfo.naver?blogId={self.id}&logNoList={no}&logType=mylog",
            )
        except Exception:  # noqa: BLE001 — 확인은 덤이다
            return None
        return verify.listed(raw, no)

    def rss(self) -> str | None:
        """블로그 RSS 원문 — 같은 PC(한국 IP)에서 받는다."""
        return verify.rss(self.id)

    def confirm(self, source: str, plan: Plan) -> bool:
        return verify.confirm(self, source, plan)

    # -- 한 번에 ------------------------------------------------------------
    def run(
        self,
        document: Mapping[str, Any],
        plan: Plan | None = None,
        *,
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        title: str = "",
        hero: str | None = None,
        dwell: int | None = None,
        prepare: bool = True,
    ) -> Result:
        """편집기 열기 → 사진 → 링크/지도 → 문서 → (머무름) → 발행까지."""
        plan = plan or Plan()
        self.open()
        working = json.loads(json.dumps(document))  # 원본을 건드리지 않는다
        uploads, failed = self.upload(working, images)
        if failed:
            self.warnings.extend(failed)
            if plan.mode != "editor" and not plan.partial:
                raise Blocked(
                    f"사진 {len(failed)}장을 올리지 못해 발행하지 않았습니다 — {failed[0]}",
                    code="absent",
                    details={"failed": failed},
                )
        signs = self.prepare(working) if prepare else {}
        skipped = self.place(working, uploads, title=title, hero=hero, signs=signs)
        dwell = plan.dwell if plan.dwell is not None else self.dwell
        if dwell and plan.mode in ("publish", "schedule"):
            self.page.wait(dwell)

        result = Result(
            ok=True,
            mode=plan.mode,
            uploaded=len(uploads),
            failed=failed,
            skipped=skipped,
            warnings=list(self.warnings),
        )
        if plan.mode == "editor":
            result.warnings.append("편집기에 넣었습니다 — 탭에서 확인한 뒤 직접 발행하세요")
            return result
        if plan.mode == "draft":
            self.draft()
            result.warnings.append("임시저장을 눌렀습니다 — 네이버 글 관리에서 확인해 주세요")
            return result
        done = self.publish(plan)
        result.missed = done["missed"]
        result.detail = dict(done.get("detail") or {})
        result.verified = bool(done["confirmed"])
        result.url = done["url"]
        result.published = done.get("tags")
        if result.missed:
            missed = [str(tag) for tag in result.detail.get("missed") or []]
            result.warnings.append(
                "태그 %d개를 넣지 못했습니다%s" % (result.missed, (": " + ", ".join(missed)) if missed else "")
            )
        extra = [str(tag) for tag in result.detail.get("extra") or []]
        if extra:
            result.warnings.append(
                "계획에 없는 태그가 붙어 있습니다 — 발행 전에 확인하세요: " + ", ".join(extra)
            )
        if result.verified:
            tags(result, plan)
        return result


def reason(error: Exception) -> str:
    """브라우저 오류에서 사람이 읽을 첫 줄만 — 스크립트 추적은 뺀다."""
    first = (str(error).strip().splitlines() or [""])[0]
    return first.removeprefix("Page.evaluate: ").removeprefix("Error: ")


def heading(document: Mapping[str, Any]) -> str:
    for component in document.get("components") or []:
        if component.get("@ctype") == "documentTitle":
            return "".join(
                str(node.get("value") or "")
                for paragraph in component.get("title") or []
                for node in paragraph.get("nodes") or []
            )
    return ""


def run(
    document: Mapping[str, Any],
    id: str,
    plan: Plan | None = None,
    *,
    images: Mapping[str, Any] | Iterable[Any] | None = None,
    state: str | Path | Mapping[str, Any] | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
    headless: bool = True,
    font: str = FONT,
    align: str = ALIGN,
    title: str = "",
    dwell: int = 0,
) -> Result:
    """한 번에 발행 — 편집기 열기부터 사진·문서·발행까지."""
    with Publisher(
        id,
        state=state,
        cookies=cookies,
        headless=headless,
        font=font,
        align=align,
        dwell=dwell,
    ) as publisher:
        return publisher.run(document, plan, images=images, title=title)


from .verify import tags  # noqa: E402  (공개 재수출)
