"""블로그 검색과 글 분석 — 남의 글을 읽어 이 레포의 템플릿으로 바꾼다.

세 가지 일을 한다.

1. **검색** — ``section.blog.naver.com/ajax/SearchList.naver`` 가 1순위다.
   제목·주소·블로그·작성일·요약·썸네일을 JSON 으로 준다. 이 주소가 막히면
   ``search.naver.com`` 통합검색 HTML 에서 블로그 글 링크를 걷어내는 길로
   넘어간다(``mode="auto"``).
2. **글 하나 분석** — ``m.blog.naver.com/{blogId}/{logNo}`` 의 HTML 을 읽어
   메타데이터(제목·작성일·카테고리·태그), 본문 통계(글자수·문단·사진·표·인용구·
   구분선·스티커·지도·링크), 디자인(서체·글자 크기·색), 그리고 블럭 순서를 낸다.
   블럭 순서는 그대로 :mod:`components.templates` 의 슬롯 문자열
   (``text(head)`` · ``image`` · ``table`` …)이라 곧바로 템플릿으로 저장할 수 있다.
3. **검색 묶음 분석** — 검색 결과 여러 글을 한꺼번에 분석해 평균 글자수·사진수,
   가장 흔한 슬롯 순서, 공통 앞부분을 요약한다.

    nbblog search "여행 준비" --count 5
    nbblog analyze https://blog.naver.com/deongdion/224506194118
    nbblog analyze --keyword "여행 준비" --limit 3
"""

from __future__ import annotations

import html as html_module
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import parse_qsl, unquote, urlparse
from zoneinfo import ZoneInfo

from . import net

SEOUL = ZoneInfo("Asia/Seoul")
SECTION_API = "https://section.blog.naver.com/ajax/SearchList.naver"
SECTION_REFERER = "https://section.blog.naver.com/Search/Post.naver"
NAVER_SEARCH = "https://search.naver.com/search.naver"
POST_TEMPLATE = "https://m.blog.naver.com/{blog_id}/{log_no}"
SOURCE_SECTION = "section.blog.naver.com"
SOURCE_NAVER = "search.naver.com"
FETCH = Callable[..., str]

#: 본문 안에서 지도로 이어지는 링크 — 텍스트가 아니라 마크업에만 있는 경우가 많다.
MAP_LINK = re.compile(
    r"https?://(?:naver\.me/[\w-]+"
    r"|map\.naver\.com/\S*?(?=[\"'<>\s]|$)"
    r"|m?\.?place\.naver\.com/\S*?(?=[\"'<>\s]|$)"
    r"|maps\.app\.goo\.gl/[\w-]+"
    r"|goo\.gl/maps/[\w-]+"
    r"|(?:www\.)?google\.[a-z.]+/maps\S*?(?=[\"'<>\s]|$))"
)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200d\ufeff]")
_HREF = re.compile(r'href="([^"]+)"', re.I)

#: SE 블럭 클래스 → 템플릿 슬롯
SLOT_OF_TYPE: dict[str, str] = {
    "text": "text",
    "image": "image",
    "imageGroup": "image",
    "imageStrip": "image",
    "table": "table",
    "quotation": "quote",
    "horizontalLine": "line",
    "sticker": "sticker",
    "oglink": "link",
    "link": "link",
    "map": "map",
    "placesMap": "map",
    "placeMap": "map",
}
#: 글 제목 블럭 — 뼈대(slots)에서는 뺀다(문서 제목은 따로 온다).
TITLE_TYPES = {"documentTitle"}
KNOWN_TYPES = set(SLOT_OF_TYPE) | TITLE_TYPES | {"video", "videoGroup", "code", "material", "file", "emoji"}


class SearchError(RuntimeError):
    """검색이 안 됐을 때."""

    def __init__(self, message: str, *, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class PostError(RuntimeError):
    """글을 읽지 못했을 때."""

    def __init__(self, message: str, *, status: int = 0, url: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.url = url


# ---------------------------------------------------------------------------
# 작은 조각
# ---------------------------------------------------------------------------


def clean_text(value: Any, limit: int = 0) -> str:
    """HTML 조각 → 한 줄 글자. 검색 결과의 ``<strong>`` 강조도 걷어낸다."""
    text = html_module.unescape(_TAG.sub(" ", str(value or "")))
    text = _SPACE.sub(" ", _ZERO_WIDTH.sub("", text)).strip()
    if limit and len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def iso_time(value: Any) -> str | None:
    """epoch 밀리초 → ``YYYY-MM-DD HH:MM`` (서울)."""
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    if stamp > 10_000_000_000:  # 밀리초
        stamp /= 1000
    return datetime.fromtimestamp(stamp, tz=SEOUL).strftime("%Y-%m-%d %H:%M")


def parse_blog_target(value: str | None = None, *, blog_id: str | None = None, log_no: str | None = None) -> tuple[str, str]:
    """주소·``blogId/logNo``·``PostView`` 쿼리 → ``(blog_id, log_no)``."""
    if blog_id and log_no:
        return str(blog_id).strip(), str(log_no).strip()
    raw = str(value or "").strip()
    if not raw:
        raise PostError("글 주소나 blogId/logNo 가 필요합니다")
    if "PostView" in raw:
        query = dict(parse_qsl(urlparse(raw).query))
        found_id, found_no = query.get("blogId"), query.get("logNo")
        if found_id and found_no:
            return found_id, found_no
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[-1].isdigit():
        return parts[-2], parts[-1]
    match = re.search(r"([\w.-]+)[/?#]+(\d{3,})", raw)
    if match:
        return match.group(1), match.group(2)
    raise PostError(f"주소에서 blogId·logNo 를 찾지 못했습니다: {raw}")


def _json_text(fetch: FETCH, url: str, *, headers: Mapping[str, str], cookie: str, timeout: float) -> Any:
    text = fetch(url, headers=headers, cookie=cookie, timeout=timeout)
    data = net.parse_json(text)
    if not isinstance(data, Mapping):
        raise SearchError("검색 응답이 사전이 아닙니다")
    return data


# ---------------------------------------------------------------------------
# 검색 1 — section.blog.naver.com (JSON)
# ---------------------------------------------------------------------------


def search_section(
    keyword: str,
    *,
    page: int = 1,
    count: int = 10,
    order: str = "sim",
    start_date: str = "",
    end_date: str = "",
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """블로그 탭 검색 — 제목·주소·블로그·작성일·요약·썸네일."""
    keyword = str(keyword or "").strip()
    if not keyword:
        raise SearchError("검색어가 비었습니다")
    url = net.with_params(
        SECTION_API,
        {
            "countPerPage": max(1, min(int(count), 30)),
            "currentPage": max(1, int(page)),
            "keyword": keyword,
            "orderBy": "recentdate" if str(order).lower().startswith("recent") else "sim",
            "startDate": start_date or "",
            "endDate": end_date or "",
            "type": "post",
        },
    )
    headers = {
        "Referer": SECTION_REFERER,
        "Accept": net.ACCEPT_JSON,
        "User-Agent": net.UA_PC,
    }
    fetch = fetcher or net.fetch_text
    try:
        data = _json_text(fetch, url, headers=headers, cookie="", timeout=timeout)
    except net.NetError as error:
        raise SearchError(str(error), status=error.status) from error
    result = data.get("result")
    if not isinstance(result, Mapping):
        raise SearchError("검색 응답에 result 가 없습니다 — 네이버가 모양을 바꿨을 수 있어요")
    items = [_section_item(raw) for raw in result.get("searchList") or [] if isinstance(raw, Mapping)]
    return {
        "source": SOURCE_SECTION,
        "keyword": keyword,
        "page": int(page),
        "count": len(items),
        "total": result.get("totalCount"),
        "items": items,
    }


def _section_item(raw: Mapping[str, Any]) -> dict[str, Any]:
    blog_id = str(raw.get("domainIdOrBlogId") or "")
    log_no = str(raw.get("logNo") or "")
    thumbnails = raw.get("thumbnails") or []
    thumbnail = thumbnails[0].get("url") if thumbnails and isinstance(thumbnails[0], Mapping) else None
    return {
        "title": clean_text(raw.get("title")),
        "url": str(raw.get("postUrl") or f"https://blog.naver.com/{blog_id}/{log_no}"),
        "blogId": blog_id,
        "logNo": log_no,
        "blogName": str(raw.get("blogName") or ""),
        "nickName": str(raw.get("nickName") or ""),
        "summary": clean_text(raw.get("contents"), limit=300),
        "publishedAt": iso_time(raw.get("addDate")),
        "publishedTs": raw.get("addDate"),
        "thumbnail": thumbnail,
    }


# ---------------------------------------------------------------------------
# 검색 2 — search.naver.com 통합검색 (폴백)
# ---------------------------------------------------------------------------

_ANCHOR = re.compile(
    r'<a[^>]+href="https?://(?:m\.)?blog\.naver\.com/([\w.-]+)/(\d+)[^"]*"[^>]*>(.*?)</a>',
    re.S,
)


def search_naver(
    keyword: str,
    *,
    page: int = 1,
    count: int = 10,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """통합검색 HTML 폴백 — 블로그 글 링크만 걷어낸다(제목·주소·블로그)."""
    keyword = str(keyword or "").strip()
    if not keyword:
        raise SearchError("검색어가 비었습니다")
    url = net.with_params(
        NAVER_SEARCH,
        {
            "query": keyword,
            "ssc": "tab.blog.all",
            "sm": "tab_jum",
            "start": (max(1, int(page)) - 1) * 20 + 1,
        },
    )
    headers = {
        "Referer": "https://www.naver.com/",
        "Accept": net.ACCEPT_HTML,
        "User-Agent": net.UA_PC,
        "Accept-Language": "ko-KR,ko;q=0.9",
    }
    fetch = fetcher or net.fetch_text
    try:
        body = fetch(url, headers=headers, cookie="", timeout=timeout)
    except net.NetError as error:
        raise SearchError(str(error), status=error.status) from error
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for match in _ANCHOR.finditer(body):
        blog_id, log_no = match.group(1), match.group(2)
        title = clean_text(match.group(3)).replace("새 창 열림", "").strip()
        key = (blog_id, log_no)
        if key in seen or not title:
            continue
        seen.add(key)
        items.append(
            {
                "title": title,
                "url": f"https://blog.naver.com/{blog_id}/{log_no}",
                "blogId": blog_id,
                "logNo": log_no,
                "blogName": "",
                "nickName": "",
                "summary": "",
                "publishedAt": None,
                "publishedTs": None,
                "thumbnail": None,
            }
        )
        if len(items) >= max(1, int(count)):
            break
    return {
        "source": SOURCE_NAVER,
        "keyword": keyword,
        "page": int(page),
        "count": len(items),
        "total": None,
        "items": items,
    }


def search_blogs(
    keyword: str,
    *,
    page: int = 1,
    count: int = 10,
    order: str = "sim",
    start_date: str = "",
    end_date: str = "",
    mode: str = "auto",
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """블로그 글 검색 — ``mode``: section | naver | auto(기본)."""
    mode = (mode or "auto").lower()
    if mode == "naver":
        return {**search_naver(keyword, page=page, count=count, timeout=timeout, fetcher=fetcher), "fallback": False}
    if mode == "section":
        return {**search_section(
            keyword,
            page=page,
            count=count,
            order=order,
            start_date=start_date,
            end_date=end_date,
            timeout=timeout,
            fetcher=fetcher,
        ), "fallback": False}
    try:
        result = search_section(
            keyword,
            page=page,
            count=count,
            order=order,
            start_date=start_date,
            end_date=end_date,
            timeout=timeout,
            fetcher=fetcher,
        )
        if result["items"]:
            return {**result, "fallback": False}
        note = "section 검색이 0건이라 통합검색으로 넘어갔습니다"
    except SearchError as error:
        note = f"section 검색이 안 돼 통합검색으로 넘어갔습니다: {error}"
    result = search_naver(keyword, page=page, count=count, timeout=timeout, fetcher=fetcher)
    return {**result, "fallback": True, "note": note}


# ---------------------------------------------------------------------------
# 글 하나 — HTML 파서
# ---------------------------------------------------------------------------


@dataclass
class Scan:
    """블럭 하나를 읽는 동안 모으는 값."""

    kind: str
    classes: set[str]
    text: list[str] = field(default_factory=list)
    fonts: Counter = field(default_factory=Counter)
    sizes: Counter = field(default_factory=Counter)
    colors: Counter = field(default_factory=Counter)
    images: list[str] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    rows: int = 0
    cells: int = 0
    paragraphs: int = 0
    bold: bool = False

    def add_text(self, chunk: str) -> None:
        if chunk:
            self.text.append(chunk)

    def joined(self) -> str:
        return clean_text(" ".join(self.text))


class PostParser(HTMLParser):
    """SE3(``se-main-container``) 글 HTML → 구성요소·글자·디자인.

    SE2(옛 에디터, ``post_ct``) 글은 구성요소 구분이 없어 본문 전체를 글 하나로
    보고 태그 수(사진·표·문단)만 센다.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.property: dict[str, str] = {}
        self.depth = 0
        self.in_body = False
        self.body_depth = 0
        self.skip = 0
        self.components: list[Scan] = []
        self.cur: Scan | None = None
        self.cur_depth = 0
        self.body_chunks: list[str] = []
        self.body_images: list[str] = []
        self.body_hrefs: list[str] = []
        self.body_paragraphs = 0
        self.hashtags: list[str] = []
        self.para_open = False
        self.para_depth = 0
        self.para_buf: list[str] = []
        self.hashtag_open = 0
        self.hashtag_buf: list[str] = []
        self.title_chunks: list[str] = []
        self.page_title: list[str] = []
        self.in_title_tag = False
        self.bold = 0

    # -- 태그 -------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag in ("script", "style"):
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            content = values.get("content")
            if name and content:
                self.meta.setdefault(name, content)
            return
        if tag == "title":
            self.in_title_tag = True
            return
        if tag in ("b", "strong"):
            self.bold += 1
            if self.cur is not None:
                self.cur.bold = True
        if tag in ("div", "p"):
            self._open_block(tag, values)
            return
        if not self.in_body:
            return
        if self.cur is not None:
            if tag == "tr":
                self.cur.rows += 1
            elif tag in ("td", "th"):
                self.cur.cells += 1
        if tag == "img":
            src = values.get("data-lazy-src") or values.get("src") or ""
            if src and not src.startswith("data:image/gif"):
                self._add_image(src)
            return
        if tag == "a":
            href = values.get("href") or ""
            if href.startswith("http") and href not in self.body_hrefs:
                self.body_hrefs.append(href)
            return
        if tag in ("span", "b", "strong", "em"):
            self._read_style(values)

    handle_startendtag = handle_starttag  # type: ignore[assignment]

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title_tag = False
            return
        if tag == "p":
            if self.para_open and self.para_depth == -1:
                self._flush_para()
            return
        if tag in ("b", "strong"):
            self.bold = max(0, self.bold - 1)
        if tag == "span" and self.hashtag_open:
            self.hashtag_open -= 1
            if not self.hashtag_open:
                value = clean_text(" ".join(self.hashtag_buf))
                if value.startswith("#"):
                    self.hashtags.append(value)
                    if self.cur is not None:
                        self.cur.hashtags.append(value)
                self.hashtag_buf = []
        if tag != "div":
            return
        if self.in_body:
            if self.cur is not None and self.depth == self.cur_depth:
                self._flush_para()
                self.components.append(self.cur)
                self.cur = None
            elif self.cur is None and self.depth == self.body_depth:
                self._flush_para()
                self.in_body = False
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        if self.in_title_tag:
            self.page_title.append(data)
            return
        if not self.in_body:
            return
        if self.hashtag_open:
            self.hashtag_buf.append(data)
        if self.para_open:
            self.para_buf.append(data)
        if self.cur is not None:
            if self.cur.kind not in TITLE_TYPES:
                self.cur.add_text(data)
        else:
            self.body_chunks.append(data)

    # -- 안쪽 -------------------------------------------------------------
    def _open_block(self, tag: str, values: Mapping[str, str]) -> None:
        classes = set((values.get("class") or "").split())
        if tag == "div":
            self.depth += 1
            if values.get("id") == "_post_property":
                self.property = dict(values)
        if not self.in_body:
            if tag == "div" and ("se-main-container" in classes or "post_ct" in " ".join(classes)):
                self.in_body = True
                self.body_depth = self.depth
            return
        if tag == "div" and self.cur is None and "se-component" in classes:
            kind = next((name for name in KNOWN_TYPES if f"se-{name}" in classes), "")
            self.cur = Scan(kind=kind or "unknown", classes=classes)
            self.cur_depth = self.depth
        if "se-text-paragraph" in classes or "se_text_paragraph" in classes:
            self._flush_para()
            self.para_open = True
            self.para_depth = self.depth if tag == "div" else -1
        if self.cur is not None:
            if "se-tr" in classes or "se-table-row" in classes:
                self.cur.rows += 1
            if "se-cell" in classes or "se-td" in classes or "se-th" in classes:
                self.cur.cells += 1

    def _read_style(self, values: Mapping[str, str]) -> None:
        classes = (values.get("class") or "").split()
        style = values.get("style") or ""
        target = self.cur
        fonts = sizes = colors = None
        if target is not None:
            fonts, sizes, colors = target.fonts, target.sizes, target.colors
        for name in classes:
            if name.startswith("se-fs-") and len(name) > 6:
                if sizes is not None:
                    sizes[name[6:]] += 1
            elif name.startswith("se-ff-") and len(name) > 6:
                if fonts is not None:
                    fonts[name[6:]] += 1
            elif name == "__se-hash-tag":
                self.hashtag_open += 1
                self.hashtag_buf = []
        for color in re.findall(r"(?<!background-)color:\s*(#[0-9a-fA-F]{3,8})", style):
            if colors is not None:
                colors[color.lower()] += 1
        if "font-weight:bold" in style.replace(" ", "").lower() or "font-weight:700" in style.replace(" ", ""):
            if target is not None:
                target.bold = True
        if "se-bold" in classes and target is not None:
            target.bold = True

    def _add_image(self, src: str) -> None:
        src = html_module.unescape(src).strip()
        if not src:
            return
        if self.cur is not None:
            if src not in self.cur.images:
                self.cur.images.append(src)
        elif src not in self.body_images:
            self.body_images.append(src)

    def _flush_para(self) -> None:
        if not self.para_open:
            return
        text = clean_text(" ".join(self.para_buf))
        if text:
            if self.cur is None or self.cur.kind not in TITLE_TYPES:
                self.body_paragraphs += 1
            if self.cur is not None and self.cur.kind not in TITLE_TYPES:
                self.cur.paragraphs += 1
        self.para_buf = []
        self.para_open = False


# ---------------------------------------------------------------------------
# 글 하나 — 분석
# ---------------------------------------------------------------------------


def parse_post_html(html: str, *, blog_id: str = "", log_no: str = "") -> dict[str, Any]:
    """글 HTML → 메타·통계·디자인·슬롯. (네트워크 없이 테스트하는 자리)"""
    parser = PostParser()
    parser.feed(html)
    parser.close()
    parser._flush_para()

    title = (
        parser.meta.get("og:title")
        or clean_text(" ".join(parser.title_chunks))
        or re.sub(r"\s*:\s*네이버 블로그\s*$", "", clean_text(" ".join(parser.page_title)))
    )
    property_ = parser.property
    blog_name = property_.get("blogname") or parser.meta.get("naverblog:nickname") or ""
    category_no = property_.get("categoryno") or ""
    category = unquote(property_.get("directoryname") or "").strip()
    published = iso_time(property_.get("adddate"))
    nickname = parser.meta.get("naverblog:nickname") or ""

    components = [scan for scan in parser.components if scan.kind not in TITLE_TYPES]
    body_text = clean_text(
        " ".join(
            [scan.joined() for scan in components] + [clean_text(" ".join(parser.body_chunks))]
        )
    )
    chars = len(body_text)
    chars_no_space = len(_SPACE.sub("", body_text))

    images: list[str] = []
    for scan in components:
        if SLOT_OF_TYPE.get(scan.kind) != "image":
            continue
        for src in scan.images:
            if src not in images:
                images.append(src)
    for src in parser.body_images:
        if src not in images:
            images.append(src)

    fonts: Counter = Counter()
    sizes: Counter = Counter()
    colors: Counter = Counter()
    for scan in components:
        fonts.update(scan.fonts)
        sizes.update(scan.sizes)
        colors.update(scan.colors)

    counts = Counter(scan.kind for scan in components)
    tables = [scan for scan in components if SLOT_OF_TYPE.get(scan.kind) == "table"]
    links = [scan for scan in components if SLOT_OF_TYPE.get(scan.kind) == "link"]
    maps = [scan for scan in components if SLOT_OF_TYPE.get(scan.kind) == "map"]
    map_links = [href for href in parser.body_hrefs if MAP_LINK.match(href)]

    slots: list[str] = []
    details: list[dict[str, Any]] = []
    for index, scan in enumerate(components):
        slot = _slot_of(scan)
        if slot:
            slots.append(slot)
        details.append(
            {
                "index": index,
                "type": scan.kind,
                "slot": slot,
                "chars": len(scan.joined()),
                "paragraphs": scan.paragraphs,
                "images": len(scan.images),
                "rows": scan.rows,
                "tags": scan.hashtags,
            }
        )

    design = {
        "fonts": _counter_list(fonts),
        "sizes": _counter_list(sizes),
        "colors": _counter_list(colors),
        "dominantFont": fonts.most_common(1)[0][0] if fonts else None,
        "dominantSize": sizes.most_common(1)[0][0] if sizes else None,
        "boldBlocks": sum(1 for scan in components if scan.bold),
    }

    stats = {
        "chars": chars,
        "charsWithoutSpace": chars_no_space,
        "paragraphs": parser.body_paragraphs,
        "blocks": len(components),
        "textBlocks": counts.get("text", 0),
        "headings": sum(1 for slot in slots if slot in ("text(head)", "text(section)")),
        "images": len(images),
        "imageBlocks": counts.get("image", 0) + counts.get("imageGroup", 0) + counts.get("imageStrip", 0),
        "tables": len(tables),
        "tableRows": sum(scan.rows for scan in tables),
        "tableCells": sum(scan.cells for scan in tables),
        "quotes": counts.get("quotation", 0),
        "lines": counts.get("horizontalLine", 0),
        "stickers": counts.get("sticker", 0),
        "links": len(links),
        "maps": len(maps),
        "videos": counts.get("video", 0) + counts.get("videoGroup", 0),
        "codes": counts.get("code", 0),
        "hashtags": len(parser.hashtags),
    }

    return {
        "url": f"https://blog.naver.com/{blog_id}/{log_no}" if blog_id and log_no else "",
        "blogId": blog_id or None,
        "logNo": log_no or None,
        "title": title,
        "author": nickname or blog_id or None,
        "blogName": blog_name,
        "category": category or None,
        "categoryNo": category_no or None,
        "publishedAt": published,
        "tags": parser.hashtags,
        "excerpt": body_text[:300],
        "bodyText": body_text,
        "stats": stats,
        "design": design,
        "components": details,
        "inferredSlots": slots,
        "template": {
            "name": f"{blog_id or 'blog'}-{log_no or 'post'}",
            "description": f"{title or '글'} — 분석으로 뽑은 뼈대",
            "blocks": slots,
        },
        "urls": parser.body_hrefs,
        "mapLinks": map_links,
        "imageUrls": images,
    }


def _slot_of(scan: Scan) -> str | None:
    slot = SLOT_OF_TYPE.get(scan.kind)
    if slot is None:
        return None
    if slot == "text":
        text = scan.joined()
        tags = scan.hashtags or re.findall(r"#[\w가-힣]+", text)
        if len(tags) >= 2 and len(text) <= 300:
            return "hashtags"
        size = _max_size(scan.sizes)
        if size >= 28:
            return "text(section)"
        if size >= 19 and len(text) <= 90:
            return "text(head)"
    return slot


def _max_size(sizes: Counter) -> int:
    best = 0
    for name in sizes:
        match = re.match(r"fs(\d+)", str(name))
        if match:
            best = max(best, int(match.group(1)))
    return best


def _counter_list(counter: Counter, limit: int = 8) -> list[dict[str, Any]]:
    return [{"name": name, "count": count} for name, count in counter.most_common(limit)]


def analyze_post(
    url: str | None = None,
    *,
    blog_id: str | None = None,
    log_no: str | None = None,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 20.0,
    include_text: bool = False,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """글 하나를 읽어 구조·디자인·슬롯 순서까지 낸다."""
    found_id, found_no = parse_blog_target(url, blog_id=blog_id, log_no=log_no)
    address = POST_TEMPLATE.format(blog_id=net.quote(found_id), log_no=net.quote(found_no))
    headers = {
        "Referer": f"https://blog.naver.com/{found_id}/{found_no}",
        "Accept": net.ACCEPT_HTML,
        "User-Agent": net.UA_MOBILE,
        "Accept-Language": "ko-KR,ko;q=0.9",
    }
    cookie_value = net.cookie_header(cookie=cookie, storage_state=storage_state)
    if not cookie_value:
        from .session import cookies_from_env

        cookie_value = net.cookie_header(cookies=cookies_from_env())
    fetch = fetcher or net.fetch_text
    try:
        html = fetch(address, headers=headers, cookie=cookie_value, timeout=timeout)
    except net.NetError as error:
        if error.status in (401, 403):
            raise PostError(
                "회원 전용·비공개 글이라 로그인 없이 못 읽습니다 — --storage-state 또는 --cookie 로 세션을 주세요",
                status=error.status,
                url=address,
            ) from error
        if error.status == 404:
            raise PostError("없는 글입니다(삭제·비공개·잘못된 주소)", status=error.status, url=address) from error
        raise PostError(str(error), status=error.status, url=address) from error
    data = parse_post_html(html, blog_id=found_id, log_no=found_no)
    if not data["stats"]["blocks"] and not data["stats"]["chars"]:
        raise PostError("본문을 찾지 못했습니다(삭제·비공개 글이거나 마크업이 바뀜)", url=address)
    if not include_text:
        data.pop("bodyText", None)
    return data


def analyze_posts(
    targets: Iterable[str],
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 20.0,
    delay: float = 0.4,
    include_text: bool = False,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """글 여러 개 — 하나가 실패해도 나머지는 계속 읽는다."""
    posts: list[dict[str, Any]] = []
    for index, target in enumerate(targets):
        if index and delay:
            time.sleep(delay)
        try:
            post = analyze_post(
                target,
                storage_state=storage_state,
                cookie=cookie,
                timeout=timeout,
                include_text=include_text,
                fetcher=fetcher,
            )
            posts.append({"ok": True, **post})
        except PostError as error:
            posts.append({"ok": False, "url": str(target), "error": str(error), "status": error.status})
    return {
        "ok": True,
        "count": len(posts),
        "analyzed": sum(1 for post in posts if post.get("ok")),
        "posts": posts,
    }


# ---------------------------------------------------------------------------
# 검색 묶음 분석
# ---------------------------------------------------------------------------


def summarize(posts: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """여러 글의 평균·공통 슬롯 패턴·디자인 경향."""
    good = [post for post in posts if post.get("ok") and post.get("stats")]
    if not good:
        return {"count": 0}
    count = len(good)
    stats = [post["stats"] for post in good]
    sequences = [list(post.get("inferredSlots") or []) for post in good]
    slot_counter: Counter = Counter(slot for sequence in sequences for slot in sequence)
    sequence_counter: Counter = Counter(tuple(sequence) for sequence in sequences)
    prefix = os.path.commonprefix(sequences) if sequences else []
    fonts: Counter = Counter()
    sizes: Counter = Counter()
    colors: Counter = Counter()
    tags: Counter = Counter()
    categories: Counter = Counter()
    for post in good:
        for item in (post.get("design") or {}).get("fonts") or []:
            fonts[item["name"]] += item["count"]
        for item in (post.get("design") or {}).get("sizes") or []:
            sizes[item["name"]] += item["count"]
        for item in (post.get("design") or {}).get("colors") or []:
            colors[item["name"]] += item["count"]
        tags.update(post.get("tags") or [])
        if post.get("category"):
            categories[post["category"]] += 1
    top_sequence, top_count = sequence_counter.most_common(1)[0] if sequence_counter else ((), 0)

    def average(key: str) -> float:
        return round(sum(float(item.get(key) or 0) for item in stats) / count, 1)

    return {
        "count": count,
        "avgChars": average("chars"),
        "avgCharsWithoutSpace": average("charsWithoutSpace"),
        "avgParagraphs": average("paragraphs"),
        "avgImages": average("images"),
        "avgTables": average("tables"),
        "avgBlocks": average("blocks"),
        "commonSlots": _counter_list(slot_counter, limit=20),
        "commonPattern": {"slots": list(top_sequence), "count": top_count, "ratio": round(top_count / count, 2)},
        "commonPrefix": prefix,
        "topFonts": _counter_list(fonts),
        "topSizes": _counter_list(sizes),
        "topColors": _counter_list(colors),
        "topTags": _counter_list(tags, limit=15),
        "categories": _counter_list(categories, limit=10),
    }


def analyze_search(
    keyword: str,
    *,
    limit: int = 5,
    page: int = 1,
    order: str = "sim",
    start_date: str = "",
    end_date: str = "",
    mode: str = "auto",
    timeout: float = 20.0,
    delay: float = 0.4,
    include_text: bool = False,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """검색 → 상위 글들을 읽어 평균·공통 슬롯 패턴을 낸다."""
    found = search_blogs(
        keyword,
        page=page,
        count=max(1, int(limit)),
        order=order,
        start_date=start_date,
        end_date=end_date,
        mode=mode,
        timeout=timeout,
        fetcher=fetcher,
    )
    posts: list[dict[str, Any]] = []
    for index, item in enumerate(found["items"][: max(1, int(limit))]):
        if index and delay:
            time.sleep(delay)
        try:
            post = analyze_post(
                item["url"],
                storage_state=storage_state,
                cookie=cookie,
                timeout=timeout,
                include_text=include_text,
                fetcher=fetcher,
            )
            posts.append({"ok": True, **post})
        except PostError as error:
            posts.append(
                {
                    "ok": False,
                    "url": item.get("url"),
                    "title": item.get("title"),
                    "error": str(error),
                    "status": error.status,
                }
            )
    return {
        "ok": True,
        "keyword": found["keyword"],
        "source": found["source"],
        "fallback": found.get("fallback", False),
        "note": found.get("note"),
        "search": {key: found.get(key) for key in ("page", "count", "total")},
        "summary": summarize(posts),
        "posts": posts,
    }


def summary_lines(report: Mapping[str, Any]) -> str:
    """CLI·MCP 가 곁들이는 한눈 요약."""
    summary = report.get("summary") or {}
    lines = [
        f"{report.get('keyword') or '검색'} · 글 {summary.get('count', 0)}개 분석",
        f"평균 {summary.get('avgChars', 0)}자 · 문단 {summary.get('avgParagraphs', 0)} · "
        f"사진 {summary.get('avgImages', 0)} · 표 {summary.get('avgTables', 0)}",
    ]
    pattern = summary.get("commonPattern") or {}
    if pattern.get("slots"):
        lines.append(f"가장 흔한 뼈대({pattern.get('ratio', 0):.0%}): " + " → ".join(pattern["slots"]))
    if summary.get("commonPrefix"):
        lines.append("공통 앞부분: " + " → ".join(summary["commonPrefix"]))
    return "\n".join(lines)
