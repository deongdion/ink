"""Playwright 발행기 — 사용자 PC도 크롬 확장도 없이 피클/서버에서 발행한다.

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
from ..content.publishform import DEFAULTALIGN, DEFAULTFONT, Upload
from ..editor import jsbridge
from . import editor as editormod
from . import images as imagesmod
from . import verify
from .plan import (
    EDITORURL,
    VISIBILITY,
    NotConfigured,
    PublishBlocked,
    PublishError,
    PublishPlan,
    PublishResult,
    postno,
    blockedcodefor,
    dialogplan,
    parseschedule,
)

__all__ = [
    "EDITORURL",
    "VISIBILITY",
    "NaverBlogPublisher",
    "NotConfigured",
    "PlaywrightPage",
    "PublishBlocked",
    "PublishError",
    "PublishPlan",
    "PublishResult",
    "postno",
    "dialogplan",
    "parseschedule",
    "publishdocument",
    "reconciletags",
]


class PlaywrightPage:
    """``page.evaluate`` 만 쓰는 얇은 껍데기 — 테스트에서 갈아 끼울 수 있게."""

    def __init__(self, page: Any) -> None:
        self.rawpage = page

    def goto(self, url: str, timeoutms: int = 60000) -> None:
        self.rawpage.goto(url, wait_until="domcontentloaded", timeout=timeoutms)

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


class NaverBlogPublisher:
    """네이버 블로그 발행기.

    ``page`` 를 주면 브라우저를 열지 않는다(테스트·이미 열린 세션) — 이때 ``open``
    은 주소 이동만 한다.
    """

    def __init__(
        self,
        blogid: str,
        *,
        storagestate: str | Path | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        slowmo: int = 0,
        font: str = DEFAULTFONT,
        align: str = DEFAULTALIGN,
        timeoutms: int = 60000,
        dwellseconds: int = 0,
        page: Any = None,
        screenshotdir: str | Path | None = None,
        channel: str | None = None,
        stealth: bool = True,
        locale: str = "ko-KR",
        timezoneid: str = "Asia/Seoul",
        viewport: tuple[int, int] | None = None,
        stageoptions: Mapping[str, Any] | None = None,
    ) -> None:
        self.blogid = blogid
        self.storagestate = storagestate
        self.cookies = cookies
        self.headless = headless
        self.slowmo = slowmo
        self.font = font
        self.align = align
        self.timeoutms = timeoutms
        self.dwellseconds = dwellseconds
        self.screenshotdir = Path(screenshotdir) if screenshotdir else None
        self.channel = channel
        self.stealth = stealth
        self.locale = locale
        self.timezoneid = timezoneid
        self.viewport = viewport
        self.stageoptions = dict(stageoptions or {})
        self.laststage: dict[str, Any] = {}
        self.page: Any = PlaywrightPage(page) if page is not None and not isinstance(page, PlaywrightPage) else page
        self.owned = page is None
        self.play = None
        self.browser = None
        self.context = None
        self.ready = False
        self.warnings: list[str] = []

    # -- 수명 --------------------------------------------------------------
    def __enter__(self) -> "NaverBlogPublisher":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def start(self) -> "NaverBlogPublisher":
        if self.page is not None:
            return self
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:  # pragma: no cover - 선택 의존성
            raise NotConfigured(
                "playwright 가 필요합니다 — `pip install 'nbcomponents[publish]'` 뒤 "
                "`playwright install chromium`",
                code="PLAYWRIGHTMISSING",
            ) from error
        if isinstance(self.storagestate, Mapping):
            state: Mapping[str, Any] | None = self.storagestate
        else:
            state = session.loadstoragestate(self.storagestate, self.cookies)
        if not state:
            raise NotConfigured(
                "네이버 로그인 세션이 없습니다 — 브라우저 확장으로 세션을 전달하거나 "
                "`components.session.save()` 로 state.json 을 만들어 주세요",
                code="SESSIONMISSING",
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
            "slow_mo": self.slowmo,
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
            timezone_id=self.timezoneid,
            viewport=viewport,
        )
        if self.stealth:
            # 자동화 표시를 지우고, 플러그인·언어·크롬 객체를 실제 브라우저처럼 둔다
            self.context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
        self.page = PlaywrightPage(self.context.new_page())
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
    def openeditor(self, *, wait: bool = True) -> None:
        if self.page is None:
            self.start()
        url = EDITORURL.format(blogid=self.blogid)
        self.page.goto(url, timeoutms=self.timeoutms)
        self.installbridge()
        if wait:
            self.waitready()

    def installbridge(self) -> str:
        version = self.page.evaluate(jsbridge.installscript())
        if version != jsbridge.VERSION:
            raise PublishError(f"브릿지 버전이 맞지 않습니다: {version}")
        return version

    def ensurebridge(self) -> None:
        try:
            version = self.page.evaluate("window.nbBridge && window.nbBridge.version")
        except Exception:  # noqa: BLE001
            version = None
        if version != jsbridge.VERSION:
            self.installbridge()

    def call(self, script: str, arg: Any = None) -> Any:
        self.ensurebridge()
        return self.page.evaluate(script, arg)

    def waitready(self, *, timeoutseconds: int | None = None) -> dict[str, Any]:
        """편집기(mainFrame 또는 최상위 SmartEditor → 문서 서비스)가 준비될 때까지 본다."""
        deadline = time.time() + (timeoutseconds or max(120, self.timeoutms // 1000))
        last: dict[str, Any] = {"ready": False, "stage": "start"}
        while time.time() < deadline:
            self.call(jsbridge.dismissscript())
            last = self.call(jsbridge.probescript()) or {}
            if last.get("ready"):
                self.ready = True
                return last
            self.page.wait(0.5)
        raise PublishError(
            f"네이버 글쓰기 화면이 준비되지 않았습니다 (마지막 단계: {last.get('stage')})"
        )

    def dismiss(self) -> dict[str, Any]:
        return self.call(jsbridge.dismissscript())

    # -- 사진 --------------------------------------------------------------
    def uploadimages(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, Any] | Iterable[Any] | None = None,
    ) -> tuple[dict[str, Upload], list[str]]:
        """문서의 사진 자리 → 붙여넣기 업로드. ``(src→업로드기록, 실패한 src)``."""
        return imagesmod.uploadimages(self.call, document, images)

    # -- 네이버 읽기 (블로그 id·카테고리·링크 서명·지도) ---------------------
    def fetchblogid(self) -> dict[str, Any]:
        return editormod.fetchblogid(self.call)

    def fetchcategories(self) -> list[dict[str, str]]:
        return editormod.fetchcategories(self.call, self.blogid)

    def fetchoglink(self, link: str) -> dict[str, Any]:
        return editormod.fetchoglink(self.call, self.blogid, link)

    def fetchstaticmap(self, latitude: float, longitude: float) -> str:
        return editormod.fetchstaticmap(self.call, self.blogid, latitude, longitude)

    def prepareforpublish(self, document: dict[str, Any]) -> dict[str, Any]:
        """링크 서명·지도 그림을 채운다. 실패해도 나머지는 발행한다."""
        return editormod.prepareforpublish(self.call, self.blogid, document, self.warnings)

    # -- 문서 얹기 ----------------------------------------------------------
    def replacedocument(
        self,
        document: Mapping[str, Any],
        uploads: Mapping[str, Upload | Mapping[str, Any]],
        *,
        title: str = "",
        representid: str | None = None,
        signs: Mapping[str, Any] | None = None,
    ) -> int:
        payload = publishform.topublishdocument(
            document,
            font=self.font,
            align=self.align,
            uploads=uploads,
            signs=signs or {},
            representid=representid if representid is not None else publishform.UNSET,
        )
        script = jsbridge.replacescript(payload["document"]["components"], title or titleof(document),
                                         self.font, self.stageoptions or None)
        shot = self.call(script) or {}
        if shot.get("error"):
            raise PublishError(str(shot["error"]))
        self.laststage = shot
        return int(shot.get("skipped") or 0)

    def savedraft(self) -> dict[str, Any]:
        result = self.call(jsbridge.savedraftscript()) or {}
        if result.get("error"):
            raise PublishError(f"임시저장을 못 눌렀습니다: {result['error']}")
        self.page.wait(1.5)
        return result

    def publish(self, plan: PublishPlan, *, starturl: str | None = None) -> dict[str, Any]:
        """발행 대화상자를 몰아 발행(또는 예약)한다."""
        dialog = dialogplan(plan)
        start = starturl or self.page.url
        try:
            result = self.call(jsbridge.rundialogscript(dialog))
        except Exception as error:  # noqa: BLE001 — 대화상자 어느 단계든 여기로 온다
            message = str(error)
            raise PublishBlocked(
                f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {message}",
                code=blockedcodefor(message),
            ) from error
        if not isinstance(result, Mapping) or result.get("error"):
            message = str((result or {}).get("error") if isinstance(result, Mapping) else result)
            raise PublishBlocked(
                f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {message}",
                code=blockedcodefor(message),
            )
        confirmed = self.confirmpublished(start, plan)
        url = self.page.url if confirmed else None
        publishedtags = self.publishedtags(url) if (confirmed and url and plan.tags) else None
        return {
            "confirmed": confirmed,
            "url": url,
            "tagsMissed": int(result.get("tagsMissed") or 0),
            "tagDetail": result.get("tagDetail") or {},
            "publishedTags": publishedtags,
            "steps": result.get("steps") or [],
        }

    def publishedtags(self, url: str, *, tries: int = 4, pause: float = 4.0) -> list[str] | None:
        """발행된 글에 실제로 붙은 태그 — RSS 의 ``<tag>`` 로 확인한다."""
        return verify.publishedtags(self.rss, url, tries=tries, pause=pause, wait=self.page.wait)

    def rss(self) -> str | None:
        """블로그 RSS 원문 — 같은 PC(한국 IP)에서 받는다."""
        return verify.fetchrss(self.blogid)

    def confirmpublished(self, starturl: str, plan: PublishPlan) -> bool:
        return verify.waitpublished(self, starturl, plan)

    # -- 한 번에 ------------------------------------------------------------
    def run(
        self,
        document: Mapping[str, Any],
        plan: PublishPlan | None = None,
        *,
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        title: str = "",
        representid: str | None = None,
        dwellseconds: int | None = None,
        prepare: bool = True,
    ) -> PublishResult:
        """편집기 열기 → 사진 → 링크/지도 → 문서 → (머무름) → 발행까지."""
        plan = plan or PublishPlan()
        self.openeditor()
        working = json.loads(json.dumps(document))  # 원본을 건드리지 않는다
        uploads, failed = self.uploadimages(working, images)
        if failed:
            self.warnings.extend(failed)
            if plan.mode != "editor" and not plan.allowmissingimages:
                raise PublishBlocked(
                    f"사진 {len(failed)}장을 올리지 못해 발행하지 않았습니다 — {failed[0]}",
                    code="IMAGEMISSING",
                    details={"failed": failed},
                )
        signs = self.prepareforpublish(working) if prepare else {}
        skipped = self.replacedocument(working, uploads, title=title, representid=representid, signs=signs)
        dwell = plan.dwellseconds if plan.dwellseconds is not None else self.dwellseconds
        if dwell and plan.mode in ("publish", "schedule"):
            self.page.wait(dwell)

        result = PublishResult(
            ok=True,
            mode=plan.mode,
            uploaded=len(uploads),
            failedimages=failed,
            skippedblocks=skipped,
            warnings=list(self.warnings),
        )
        if plan.mode == "editor":
            result.warnings.append("편집기에 넣었습니다 — 탭에서 확인한 뒤 직접 발행하세요")
            return result
        if plan.mode == "draft":
            self.savedraft()
            result.warnings.append("임시저장을 눌렀습니다 — 네이버 글 관리에서 확인해 주세요")
            return result
        done = self.publish(plan)
        result.tagsmissed = done["tagsMissed"]
        result.tagdetail = dict(done.get("tagDetail") or {})
        result.verified = bool(done["confirmed"])
        result.url = done["url"]
        result.publishedtags = done.get("publishedTags")
        if result.tagsmissed:
            missed = [str(tag) for tag in result.tagdetail.get("missed") or []]
            result.warnings.append(
                "태그 %d개를 넣지 못했습니다%s" % (result.tagsmissed, (": " + ", ".join(missed)) if missed else "")
            )
        extra = [str(tag) for tag in result.tagdetail.get("extra") or []]
        if extra:
            result.warnings.append(
                "계획에 없는 태그가 붙어 있습니다 — 발행 전에 확인하세요: " + ", ".join(extra)
            )
        if result.verified:
            reconciletags(result, plan)
        return result


def titleof(document: Mapping[str, Any]) -> str:
    for component in document.get("components") or []:
        if component.get("@ctype") == "documentTitle":
            return "".join(
                str(node.get("value") or "")
                for paragraph in component.get("title") or []
                for node in paragraph.get("nodes") or []
            )
    return ""


def publishdocument(
    document: Mapping[str, Any],
    blogid: str,
    plan: PublishPlan | None = None,
    *,
    images: Mapping[str, Any] | Iterable[Any] | None = None,
    storagestate: str | Path | Mapping[str, Any] | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
    headless: bool = True,
    font: str = DEFAULTFONT,
    align: str = DEFAULTALIGN,
    title: str = "",
    dwellseconds: int = 0,
) -> PublishResult:
    """한 번에 발행 — 편집기 열기부터 사진·문서·발행까지."""
    with NaverBlogPublisher(
        blogid,
        storagestate=storagestate,
        cookies=cookies,
        headless=headless,
        font=font,
        align=align,
        dwellseconds=dwellseconds,
    ) as publisher:
        return publisher.run(document, plan, images=images, title=title)


from .verify import reconciletags  # noqa: E402  (공개 재수출)
