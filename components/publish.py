"""Playwright 발행기 — 사용자 PC도 크롬 확장도 없이 피클/서버에서 발행한다.

네이버 글쓰기 화면(``blog.naver.com/{블로그id}/postwrite``)을 Playwright 로 열고,
편집기가 쓰는 것과 **같은 길**로 문서를 얹는다.

1. 사진을 편집기 캔버스에 ``paste`` 이벤트로 붙여넣는다 → 네이버가 스스로 업로드한다.
2. 올라온 사진의 주소·치수를 읽어 발행 폼 문서를 만든다.
3. 문서 전체를 ``SmartEditor`` 의 ``setComponentList`` 로 갈아 끼운다.
4. 발행 대화상자에서 카테고리·태그·공개설정·예약 시각을 정하고 발행 단추를 누른다.

편집기 안에서 도는 JS 는 :mod:`components.jsbridge` 의 ``window.__NB`` 하나뿐이고,
``chrome.*`` API 는 쓰지 않는다. 로그인은 :mod:`components.session` 의
``storage_state.json``(쿠키)으로 넘긴다.
"""

from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from . import jsbridge, publishform, session
from .publishform import DEFAULT_ALIGN, DEFAULT_FONT, Upload

SEOUL = ZoneInfo("Asia/Seoul")
EDITOR_URL = "https://blog.naver.com/{blog_id}/postwrite"

VISIBILITY = {
    "public": "전체공개",
    "neighbor": "이웃공개",
    "mutual": "서로이웃공개",
    "private": "비공개",
    "전체공개": "전체공개",
    "이웃공개": "이웃공개",
    "서로이웃공개": "서로이웃공개",
    "비공개": "비공개",
}


class PublishError(RuntimeError):
    """발행이 안 됐을 때."""


class NotConfigured(PublishError):
    """playwright·세션이 없어 시작조차 못 할 때."""


class PublishBlocked(PublishError):
    """발행 직전에 멈춘 것 — 누르지 않았으니 다시 걸어도 안전하다."""


@dataclass
class PublishPlan:
    """무엇을 할지 — 편집기에 넣기만 / 임시저장 / 즉시발행 / 예약발행."""

    mode: str = "editor"  # editor | draft | publish | schedule
    category: str = ""
    category_no: str = ""
    category_parent: str = ""
    tags: list[str] = field(default_factory=list)
    visibility: str = ""  # public | neighbor | mutual | private (빈 값이면 건드리지 않음)
    schedule_at: str | datetime | None = None
    dwell_seconds: int | None = None
    allow_missing_images: bool = False

    def __post_init__(self) -> None:
        if self.mode not in ("editor", "draft", "publish", "schedule"):
            raise ValueError(f"mode 는 editor/draft/publish/schedule 중 하나입니다: {self.mode}")
        if self.visibility and self.visibility not in VISIBILITY:
            raise ValueError(f"visibility 는 public/neighbor/mutual/private 중 하나입니다: {self.visibility}")


@dataclass
class PublishResult:
    ok: bool
    mode: str
    url: str | None = None
    uploaded: int = 0
    failed_images: list[str] = field(default_factory=list)
    skipped_blocks: int = 0
    tags_missed: int = 0
    tag_detail: dict[str, Any] = field(default_factory=dict)
    published_tags: list[str] | None = None
    warnings: list[str] = field(default_factory=list)
    verified: bool = False
    screenshot: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mode": self.mode,
            "url": self.url,
            "uploaded": self.uploaded,
            "failedImages": self.failed_images,
            "skippedBlocks": self.skipped_blocks,
            "tagsMissed": self.tags_missed,
            "tagDetail": self.tag_detail,
            "publishedTags": self.published_tags,
            "warnings": self.warnings,
            "verified": self.verified,
            "screenshot": self.screenshot,
        }


def _log_no(url: str) -> str:
    """글 주소에서 logNo 를 꺼낸다."""
    found = re.search(r"(?:logNo=|/)(\d{8,})", str(url))
    return found.group(1) if found else ""


def _rss_tags(feed: str, log_no: str) -> list[str] | None:
    """RSS 에서 그 글의 ``<tag>`` 를 읽는다 — 글을 못 찾으면 ``None``."""
    for item in re.findall(r"<item>(.*?)</item>", feed, re.S):
        guid = re.search(r"<guid>(.*?)</guid>", item, re.S)
        if not guid or log_no not in guid.group(1):
            continue
        tag = re.search(r"<tag><!\[CDATA\[(.*?)\]\]></tag>", item, re.S)
        if not tag:
            return []
        return [part.strip() for part in tag.group(1).split(",") if part.strip()]
    return None


def _tag_key(value: str) -> str:
    """편집기는 태그의 띄어쓰기를 지우기도 한다 — 비교는 공백을 걷어내고 한다."""
    return re.sub(r"\s+", "", str(value).replace("#", "")).lower()


def reconcile_tags(result: "PublishResult", plan: "PublishPlan") -> None:
    """발행된 글의 태그와 계획을 맞춰 본다 — 팝업의 칩이 아니라 글에 붙은 값으로.

    2026-12-10 발행은 팝업 단계에서 tagsMissed 10 을 보고했지만 글에는 태그 10개가 다 붙어
    있었다(본문 해시태그가 발행 폼의 태그로 미리 채워져 같은 태그 입력이 중복으로 거절된 것).
    그래서 팝업의 칩이 아니라 글에서 확인한 값(``published_tags``)을 사실로 삼는다.
    """
    planned = [str(tag).replace("#", "").strip() for tag in plan.tags if str(tag).strip()]
    published = result.published_tags
    if published is None:
        if planned:
            result.warnings.append("발행된 글에서 태그 목록을 확인하지 못했습니다 — 글에서 직접 확인해 주세요")
        return
    have = {_tag_key(tag) for tag in published}
    want = {_tag_key(tag) for tag in planned}
    missing = [tag for tag in planned if _tag_key(tag) not in have]
    extra = [tag for tag in published if _tag_key(tag) not in want]
    if planned:
        result.tags_missed = len(missing)
    if missing:
        result.warnings.append("글에 붙지 않은 태그 %d개: %s" % (len(missing), ", ".join(missing)))
    if extra:
        result.warnings.append("계획에 없던 태그가 글에 붙었습니다: " + ", ".join(extra))


def parse_schedule(value: str | datetime, *, now: datetime | None = None) -> datetime:
    """예약 시각 → 서울 시간. 지난 시각이거나 5분 안이면 거부한다."""
    if isinstance(value, datetime):
        at = value
    else:
        text = str(value).strip().replace(" ", "T")
        try:
            at = datetime.fromisoformat(text)
        except ValueError as error:
            raise ValueError(f"예약 시각은 'YYYY-MM-DD HH:MM' 꼴입니다: {value!r}") from error
    if at.tzinfo is None:
        at = at.replace(tzinfo=SEOUL)
    now = now or datetime.now(SEOUL)
    if at < now + timedelta(minutes=5):
        raise ValueError(
            f"예약 시각이 너무 가깝거나 지났습니다: {at.strftime('%Y-%m-%d %H:%M')} "
            "(지금부터 5분 뒤 이후로 잡아 주세요)"
        )
    return at.astimezone(SEOUL)


def dialog_plan(
    plan: PublishPlan,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """발행 대화상자에 넘길 값 — 편집기는 분을 10분 단위로만 고른다."""
    tags = [str(tag).replace("#", "").strip() for tag in plan.tags]
    tags = [tag for tag in tags if tag][:30]
    out: dict[str, Any] = {
        "category": plan.category or "",
        "categoryNo": plan.category_no or "",
        "categoryParent": plan.category_parent or "",
        "tags": tags,
        "visibility": plan.visibility or "",
    }
    if plan.mode == "schedule":
        if not plan.schedule_at:
            raise ValueError("예약발행에는 schedule_at 이 필요합니다")
        at = parse_schedule(plan.schedule_at, now=now)
        minute = (at.minute // 10) * 10
        out.update(
            {
                "date": f"{at.year}. {at.month:02d}. {at.day:02d}",
                "hour": f"{at.hour:02d}",
                "minute": f"{minute:02d}",
            }
        )
    return out


class PlaywrightPage:
    """``page.evaluate`` 만 쓰는 얇은 껍데기 — 테스트에서 갈아 끼울 수 있게."""

    def __init__(self, page: Any) -> None:
        self._page = page

    def goto(self, url: str, timeout_ms: int = 60000) -> None:
        self._page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if arg is None:
            return self._page.evaluate(script)
        return self._page.evaluate(script, arg)

    def screenshot(self, path: str) -> str:
        self._page.screenshot(path=path, full_page=False)
        return path

    def wait(self, seconds: float) -> None:
        try:
            self._page.wait_for_timeout(seconds * 1000)
        except AttributeError:
            time.sleep(seconds)

    @property
    def url(self) -> str:
        return str(getattr(self._page, "url", ""))


class NaverBlogPublisher:
    """네이버 블로그 발행기.

    ``page`` 를 주면 브라우저를 열지 않는다(테스트·이미 열린 세션) — 이때 ``open``
    은 주소 이동만 한다.
    """

    def __init__(
        self,
        blog_id: str,
        *,
        storage_state: str | Path | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        slow_mo: int = 0,
        font: str = DEFAULT_FONT,
        align: str = DEFAULT_ALIGN,
        timeout_ms: int = 60000,
        dwell_seconds: int = 0,
        page: Any = None,
        screenshot_dir: str | Path | None = None,
        channel: str | None = None,
        stealth: bool = True,
        locale: str = "ko-KR",
        timezone_id: str = "Asia/Seoul",
        viewport: tuple[int, int] | None = None,
        stage_options: Mapping[str, Any] | None = None,
    ) -> None:
        self.blog_id = blog_id
        self.storage_state = storage_state
        self.cookies = cookies
        self.headless = headless
        self.slow_mo = slow_mo
        self.font = font
        self.align = align
        self.timeout_ms = timeout_ms
        self.dwell_seconds = dwell_seconds
        self.screenshot_dir = Path(screenshot_dir) if screenshot_dir else None
        self.channel = channel
        self.stealth = stealth
        self.locale = locale
        self.timezone_id = timezone_id
        self.viewport = viewport
        self.stage_options = dict(stage_options or {})
        self.last_stage: dict[str, Any] = {}
        self.page: Any = PlaywrightPage(page) if page is not None and not isinstance(page, PlaywrightPage) else page
        self._owned = page is None
        self._play = None
        self._browser = None
        self._context = None
        self._ready = False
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
                "`playwright install chromium`"
            ) from error
        state = (
            self.storage_state
            if isinstance(self.storage_state, Mapping)
            else session.load_storage_state(self.storage_state, self.cookies)
        )
        if not state:
            raise NotConfigured(
                "네이버 로그인 세션이 없습니다 — `nbblog session import --cookie \"NID_AUT=...; NID_SES=...\"` "
                "또는 `nbblog login --headed` 로 storage_state.json 을 만들어 주세요"
            )
        self._play = sync_playwright().start()
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if self.stealth and not self.headless:
            args.append("--start-maximized" if not self.viewport else "--window-size=1280,900")
        launch: dict[str, Any] = {
            "headless": self.headless,
            "slow_mo": self.slow_mo,
            "args": args,
            "ignore_default_args": ["--enable-automation"],
        }
        if self.channel:
            try:
                self._browser = self._play.chromium.launch(channel=self.channel, **launch)
            except Exception as error:  # noqa: BLE001 — 크롬이 없으면 번들 크로미움
                self.warnings.append(f"{self.channel} 채널로 못 띄워 번들 크로미움을 씁니다: {error}")
                self._browser = self._play.chromium.launch(**launch)
        else:
            self._browser = self._play.chromium.launch(**launch)
        viewport = {"width": self.viewport[0], "height": self.viewport[1]} if self.viewport else None
        self._context = self._browser.new_context(
            storage_state=state,
            locale=self.locale,
            timezone_id=self.timezone_id,
            viewport=viewport,
        )
        if self.stealth:
            # 자동화 표시를 지우고, 플러그인·언어·크롬 객체를 실제 브라우저처럼 둔다
            self._context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
        self.page = PlaywrightPage(self._context.new_page())
        return self

    def close(self) -> None:
        self._ready = False
        if not self._owned:
            return
        for closer in (self._context, self._browser):
            try:
                closer.close()  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
        try:
            self._play.stop()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        self._play = self._browser = self._context = None
        self.page = None

    # -- 편집기 열기 --------------------------------------------------------
    def open_editor(self, *, wait: bool = True) -> None:
        if self.page is None:
            self.start()
        url = EDITOR_URL.format(blog_id=self.blog_id)
        self.page.goto(url, timeout_ms=self.timeout_ms)
        self._install_bridge()
        if wait:
            self.wait_ready()

    def _install_bridge(self) -> str:
        version = self.page.evaluate(jsbridge.install_script())
        if version != jsbridge.VERSION:
            raise PublishError(f"브릿지 버전이 맞지 않습니다: {version}")
        return version

    def _ensure_bridge(self) -> None:
        try:
            version = self.page.evaluate("window.__NB && window.__NB.version")
        except Exception:  # noqa: BLE001
            version = None
        if version != jsbridge.VERSION:
            self._install_bridge()

    def call(self, script: str, arg: Any = None) -> Any:
        self._ensure_bridge()
        return self.page.evaluate(script, arg)

    def wait_ready(self, *, timeout_seconds: int | None = None) -> dict[str, Any]:
        """편집기(mainFrame 또는 최상위 SmartEditor → 문서 서비스)가 준비될 때까지 본다."""
        deadline = time.time() + (timeout_seconds or max(120, self.timeout_ms // 1000))
        last: dict[str, Any] = {"ready": False, "stage": "start"}
        while time.time() < deadline:
            self.call(jsbridge.dismiss_script())
            last = self.call(jsbridge.probe_script()) or {}
            if last.get("ready"):
                self._ready = True
                return last
            self.page.wait(0.5)
        raise PublishError(
            f"네이버 글쓰기 화면이 준비되지 않았습니다 (마지막 단계: {last.get('stage')})"
        )

    def dismiss(self) -> dict[str, Any]:
        return self.call(jsbridge.dismiss_script())

    # -- 사진 --------------------------------------------------------------
    def upload_images(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, Any] | Iterable[Any] | None = None,
    ) -> tuple[dict[str, Upload], list[str]]:
        """문서의 사진 자리 → 붙여넣기 업로드. ``(src→업로드기록, 실패한 src)``.

        ``images`` 는 ``{문서 src: 경로·URL·bytes·{path|url|base64}}`` 이거나,
        문서 사진 순서대로 놓은 목록이다.
        """
        items, missing = self._image_items(document, images)
        if missing:
            return {}, missing
        if not items:
            return {}, []
        try:
            records = self.call(jsbridge.upload_batch_script(items))
        except Exception as error:  # noqa: BLE001
            raise PublishError(f"사진 업로드 중 오류: {error}") from error
        uploads: dict[str, Upload] = {}
        failed: list[str] = []
        for record in records or []:
            key = str(record.get("src") or "")
            if record.get("error") or not record.get("url"):
                failed.append(f"{key}: {record.get('error') or '주소를 못 받았어요'}")
                continue
            uploads[key] = Upload.from_mapping(record)
        return uploads, failed

    def _image_items(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, Any] | Iterable[Any] | None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image"
            and not component.get("hiddenImage")
            and not publishform.is_hidden_image(component)
        ]
        sources = list(dict.fromkeys(src for src in sources if src))
        given: dict[str, Any] = {}
        if isinstance(images, Mapping):
            given = {str(key): value for key, value in images.items()}
        elif images is not None:
            values = list(images)
            if len(values) != len(sources):
                raise PublishError(
                    f"사진 {len(sources)}자리에 값 {len(values)}개를 받았습니다 — 개수를 맞춰 주세요"
                )
            given = dict(zip(sources, values))

        items: list[dict[str, Any]] = []
        missing: list[str] = []
        for src in sources:
            if src in given:
                items.append(_item(src, given[src]))
            elif src.startswith("data:"):
                header = src[5:].split(";")[0] or "image/png"
                items.append({"key": src, "base64": src.partition(",")[2], "mime": header})
            elif src.startswith("http://") or src.startswith("https://"):
                items.append({"key": src, "url": src})
            elif Path(src).expanduser().exists():
                items.append({"key": src, "path": str(Path(src).expanduser())})
            elif src.startswith("https://") and "pstatic.net" in src:
                items.append({"key": src, "url": src})
            else:
                missing.append(f"{src}: 사진 파일을 찾을 수 없습니다")
        return items, missing

    # -- 네이버 읽기 (블로그 id·카테고리·링크 서명·지도) ---------------------
    def fetch_blog_id(self) -> dict[str, Any]:
        script = """async () => {
          const r = await fetch('https://section.blog.naver.com/ajax/BlogUserInfo.naver',
            {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
          const t = await r.text(); const i = t.indexOf('{');
          if (i < 0) return {error: t.slice(0, 200)};
          try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
        }"""
        data = self.call(script) or {}
        result = data.get("result") or {}
        if not result.get("isLoggedIn") or not result.get("domainIdOrUserId"):
            raise NotConfigured("네이버에 로그인돼 있지 않습니다 — 세션 쿠키를 확인해 주세요")
        return {"blogId": result["domainIdOrUserId"], "nickName": result.get("nickName") or ""}

    def fetch_categories(self) -> list[dict[str, str]]:
        script = """async (blogId) => {
          const r = await fetch('https://m.blog.naver.com/api/blogs/' + encodeURIComponent(blogId) + '/category-list',
            {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
          const t = await r.text(); const i = t.indexOf('{');
          if (i < 0) return {isSuccess: false, error: t.slice(0, 200)};
          try { return JSON.parse(t.slice(i)); } catch (e) { return {isSuccess: false, error: String(e)}; }
        }"""
        data = self.call(script, self.blog_id) or {}
        if not data.get("isSuccess"):
            raise PublishError(f"카테고리를 읽지 못했습니다: {data.get('error') or '응답 거부'}")
        out = []
        for item in (data.get("result") or {}).get("mylogCategoryList") or []:
            if item.get("categoryType") == "S" or item.get("categoryNo") is None:
                continue
            out.append(
                {
                    "no": str(item["categoryNo"]),
                    "name": str(item.get("categoryName") or "").strip() or f"카테고리 {item['categoryNo']}",
                    "parentNo": "" if item.get("parentCategoryNo") is None else str(item["parentCategoryNo"]),
                }
            )
        return out

    def _token_script(self) -> str:
        return """async (args) => {
          const uid = args.blogId;
          const r = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
            + encodeURIComponent(uid) + '&t=' + Date.now(),
            {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': 'SE-' + crypto.randomUUID()}});
          const t = await r.text(); const i = t.indexOf('{');
          if (i < 0) return {error: t.slice(0, 200)};
          try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
        }"""

    def fetch_oglink(self, link: str) -> dict[str, Any]:
        script = """async (args) => {
          const mk = () => 'SE-' + crypto.randomUUID();
          const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
            + encodeURIComponent(args.blogId) + '&t=' + Date.now(),
            {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk()}});
          const tt = await tr.text(); const ti = tt.indexOf('{');
          const token = ti >= 0 ? (JSON.parse(tt.slice(ti)).token || '') : '';
          const r = await fetch('https://platform.editor.naver.com/api/blogpc001/v1/oglink?url=' + encodeURIComponent(args.link),
            {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk(), 'se-authorization': token}});
          const t = await r.text(); const i = t.indexOf('{');
          if (i < 0) return {error: t.slice(0, 200)};
          try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
        }"""
        data = self.call(script, {"blogId": self.blog_id, "link": link}) or {}
        if data.get("error"):
            raise PublishError(f"링크 정보를 못 받았습니다: {data['error']}")
        return data

    def fetch_static_map(self, latitude: float, longitude: float) -> str:
        script = """async (args) => {
          const mk = () => 'SE-' + crypto.randomUUID();
          const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
            + encodeURIComponent(args.blogId) + '&t=' + Date.now(),
            {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk()}});
          const tt = await tr.text(); const ti = tt.indexOf('{');
          const token = ti >= 0 ? (JSON.parse(tt.slice(ti)).token || '') : '';
          const q = new URLSearchParams({
            viewSizeRatio: '0.7', width: '700', height: '315',
            markers: args.lat + ',' + args.lng,
            iconUrls: 'https://editor-static.pstatic.net/c/resources/common/img/common-icon-places-marker-x2-20180920.png',
            zoom: '17'
          });
          const r = await fetch('https://platform.editor.naver.com/api/blogpc001/v2/map/naver/staticmap?' + q,
            {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk(), 'se-authorization': token}});
          const t = await r.text(); const i = t.indexOf('{');
          if (i < 0) return {error: t.slice(0, 200)};
          try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
        }"""
        data = self.call(script, {"blogId": self.blog_id, "lat": latitude, "lng": longitude}) or {}
        if not data.get("url"):
            raise PublishError(f"지도 그림 주소를 못 받았습니다: {data.get('error') or '주소 없음'}")
        return str(data["url"])

    def prepare_for_publish(self, document: dict[str, Any]) -> dict[str, Any]:
        """링크 서명·지도 그림을 채운다. 실패해도 나머지는 발행한다."""
        signs: dict[str, Any] = {}
        links = {
            str(component.get("link") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "oglink" and component.get("link")
        }
        for link in links:
            try:
                signs[link] = self.fetch_oglink(link)
            except Exception as error:  # noqa: BLE001
                self.warnings.append(f"링크 카드를 뺐습니다 ({link}): {error}")
        for component in document.get("components") or []:
            if component.get("@ctype") != "placesMap" or (component.get("thumbnail") or {}).get("src"):
                continue
            places = component.get("places") or []
            if not places:
                continue
            latlng = places[0].get("latlng") or {}
            try:
                component["thumbnail"] = {
                    "src": self.fetch_static_map(latlng.get("latitude", 0), latlng.get("longitude", 0)),
                    "@ctype": "thumbnail",
                }
            except Exception as error:  # noqa: BLE001
                self.warnings.append(f"지도 그림을 못 받았습니다: {error}")
        return signs

    # -- 문서 얹기 ----------------------------------------------------------
    def replace_document(
        self,
        document: Mapping[str, Any],
        uploads: Mapping[str, Upload | Mapping[str, Any]],
        *,
        title: str = "",
        represent_id: str | None = None,
        signs: Mapping[str, Any] | None = None,
    ) -> int:
        payload = publishform.to_publish_document(
            document,
            font=self.font,
            align=self.align,
            uploads=uploads,
            signs=signs or {},
            represent_id=represent_id if represent_id is not None else publishform.UNSET,
        )
        script = jsbridge.replace_script(payload["document"]["components"], title or _title_of(document),
                                         self.font, self.stage_options or None)
        shot = self.call(script) or {}
        if shot.get("error"):
            raise PublishError(str(shot["error"]))
        self.last_stage = shot
        return int(shot.get("skipped") or 0)

    def save_draft(self) -> dict[str, Any]:
        result = self.call(jsbridge.save_draft_script()) or {}
        if result.get("error"):
            raise PublishError(f"임시저장을 못 눌렀습니다: {result['error']}")
        self.page.wait(1.5)
        return result

    def publish(self, plan: PublishPlan, *, start_url: str | None = None) -> dict[str, Any]:
        """발행 대화상자를 몰아 발행(또는 예약)한다."""
        dialog = dialog_plan(plan)
        start = start_url or self.page.url
        try:
            result = self.call(jsbridge.run_dialog_script(dialog))
        except Exception as error:  # noqa: BLE001 — 대화상자 어느 단계든 여기로 온다
            raise PublishBlocked(f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {error}") from error
        if not isinstance(result, Mapping) or result.get("error"):
            raise PublishBlocked(
                f"발행 대화상자에서 멈췄습니다 — 발행하지 않았어요: {(result or {}).get('error') if isinstance(result, Mapping) else result}"
            )
        confirmed = self._wait_published(start, plan)
        url = self.page.url if confirmed else None
        published_tags = self.published_tags(url) if (confirmed and url and plan.tags) else None
        return {
            "confirmed": confirmed,
            "url": url,
            "tagsMissed": int(result.get("tagsMissed") or 0),
            "tagDetail": result.get("tagDetail") or {},
            "publishedTags": published_tags,
            "steps": result.get("steps") or [],
        }

    def published_tags(self, url: str, *, tries: int = 4, pause: float = 4.0) -> list[str] | None:
        """발행된 글에 실제로 붙은 태그 — RSS 의 ``<tag>`` 로 확인한다.

        2026-12-10 실측: 태그 10개가 붙은 글에서도 글 HTML 의 ``tagNames``·``tagList_`` 는
        비어 있었다. 믿을 수 있는 곳은 RSS 다 — 글마다 ``<tag>가,나</tag>`` 를 싣는다.
        글이 아직 RSS 에 안 올라왔으면 ``None``(모름).
        """
        log_no = _log_no(url)
        if not log_no:
            return None
        for attempt in range(max(1, tries)):
            feed = self._rss()
            if feed:
                parsed = _rss_tags(feed, log_no)
                if parsed is not None:
                    return parsed
            if attempt + 1 < tries:
                self.page.wait(pause)
        return None

    def _rss(self) -> str | None:
        """블로그 RSS 원문 — 같은 PC(한국 IP)에서 받는다."""
        import urllib.request

        url = "https://rss.blog.naver.com/%s.xml" % self.blog_id
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 — 확인은 덤이다
            return None

    def _wait_published(self, start_url: str, plan: PublishPlan) -> bool:
        """발행 단추를 누른 뒤 — 편집기 주소를 떠나 블로그 글로 갔는가."""
        deadline = time.time() + 60
        while time.time() < deadline:
            self.page.wait(0.5)
            url = self.page.url
            if url != start_url and "/postwrite" not in url and "GoBlogWrite" not in url:
                return True
            try:
                state = self.call(jsbridge.dialog_step_script("dialog?", {}))
                if isinstance(state, Mapping) and state.get("done") is False:
                    # 대화상자가 닫혔다 — 받아들여진 쪽이지만 주소 이동이 늦을 수 있다
                    pass
            except Exception:  # noqa: BLE001
                pass
        if plan.mode == "schedule":
            self.warnings.append(
                "예약 창은 닫혔지만 블로그로 넘어가는 것을 보지 못했습니다 — 네이버 글 관리 › 예약 글에서 확인해 주세요"
            )
        else:
            self.warnings.append("발행 단추를 눌렀지만 글로 넘어가는 것을 보지 못했습니다 — 블로그에서 확인해 주세요")
        return False

    # -- 한 번에 ------------------------------------------------------------
    def run(
        self,
        document: Mapping[str, Any],
        plan: PublishPlan | None = None,
        *,
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        title: str = "",
        represent_id: str | None = None,
        dwell_seconds: int | None = None,
        prepare: bool = True,
    ) -> PublishResult:
        """편집기 열기 → 사진 → 링크/지도 → 문서 → (머무름) → 발행까지."""
        plan = plan or PublishPlan()
        self.open_editor()
        working = json.loads(json.dumps(document))  # 원본을 건드리지 않는다
        uploads, failed = self.upload_images(working, images)
        if failed:
            self.warnings.extend(failed)
            if plan.mode != "editor" and not plan.allow_missing_images:
                raise PublishBlocked(
                    f"사진 {len(failed)}장을 올리지 못해 발행하지 않았습니다 — {failed[0]}"
                )
        signs = self.prepare_for_publish(working) if prepare else {}
        skipped = self.replace_document(working, uploads, title=title, represent_id=represent_id, signs=signs)
        dwell = plan.dwell_seconds if plan.dwell_seconds is not None else self.dwell_seconds
        if dwell and plan.mode in ("publish", "schedule"):
            self.page.wait(dwell)

        result = PublishResult(
            ok=True,
            mode=plan.mode,
            uploaded=len(uploads),
            failed_images=failed,
            skipped_blocks=skipped,
            warnings=list(self.warnings),
        )
        if plan.mode == "editor":
            result.warnings.append("편집기에 넣었습니다 — 탭에서 확인한 뒤 직접 발행하세요")
            return result
        if plan.mode == "draft":
            self.save_draft()
            result.warnings.append("임시저장을 눌렀습니다 — 네이버 글 관리에서 확인해 주세요")
            return result
        done = self.publish(plan)
        result.tags_missed = done["tagsMissed"]
        result.tag_detail = dict(done.get("tagDetail") or {})
        result.verified = bool(done["confirmed"])
        result.url = done["url"]
        result.published_tags = done.get("publishedTags")
        if result.tags_missed:
            missed = [str(tag) for tag in result.tag_detail.get("missed") or []]
            result.warnings.append(
                "태그 %d개를 넣지 못했습니다%s" % (result.tags_missed, (": " + ", ".join(missed)) if missed else "")
            )
        extra = [str(tag) for tag in result.tag_detail.get("extra") or []]
        if extra:
            result.warnings.append(
                "계획에 없는 태그가 붙어 있습니다 — 발행 전에 확인하세요: " + ", ".join(extra)
            )
        if result.verified:
            reconcile_tags(result, plan)
        return result


def _item(key: str, value: Any) -> dict[str, Any]:
    """사진 하나를 붙여넣기 항목으로 — 경로·URL·bytes·{path|url|base64}."""
    if isinstance(value, (bytes, bytearray)):
        data = bytes(value)
        name = Path(key).name or "image"
        return {
            "key": key,
            "base64": base64.b64encode(data).decode("ascii"),
            "mime": jsbridge.guess_mime(data, name),
            "name": name,
        }
    if isinstance(value, Mapping):
        item = dict(value)
        item.setdefault("key", key)
        return item
    text = str(value)
    if text.startswith("data:"):
        header, _, payload = text.partition(",")
        return {"key": key, "base64": payload, "mime": header[5:].split(";")[0] or "image/png", "name": Path(key).name}
    if text.startswith("http://") or text.startswith("https://"):
        return {"key": key, "url": text}
    return {"key": key, "path": str(Path(text).expanduser())}


def _title_of(document: Mapping[str, Any]) -> str:
    for component in document.get("components") or []:
        if component.get("@ctype") == "documentTitle":
            return "".join(
                str(node.get("value") or "")
                for paragraph in component.get("title") or []
                for node in paragraph.get("nodes") or []
            )
    return ""


def publish_document(
    document: Mapping[str, Any],
    blog_id: str,
    plan: PublishPlan | None = None,
    *,
    images: Mapping[str, Any] | Iterable[Any] | None = None,
    storage_state: str | Path | Mapping[str, Any] | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
    headless: bool = True,
    font: str = DEFAULT_FONT,
    align: str = DEFAULT_ALIGN,
    title: str = "",
    dwell_seconds: int = 0,
) -> PublishResult:
    """한 번에 발행 — CLI·MCP 가 부르는 함수."""
    with NaverBlogPublisher(
        blog_id,
        storage_state=storage_state,
        cookies=cookies,
        headless=headless,
        font=font,
        align=align,
        dwell_seconds=dwell_seconds,
    ) as publisher:
        return publisher.run(document, plan, images=images, title=title)
