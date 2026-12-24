"""발행 폼 — 우리 문서를 네이버 편집기(SE)가 발행에 쓰는 모양으로 옮긴다.

``extension/src/naver/publish-form.ts`` 를 그대로 옮긴 것이다. 우리 문서 모델은
이미 SE 모델과 같은 모양이라 대부분 그대로 쓰지만, 편집기에 얹을 때 필요한
것들을 여기서 채운다.

* **이미지**: 우리 주소 → 편집기가 올려 준 실제 주소·치수(업로드 기록)
* **링크**: ``oglinkSign`` (없으면 발행이 거부되므로 카드를 뺀다)
* **style 에 붙는 ``@ctype``** (nodeStyle / paragraphStyle)
* **서체·정렬**을 노드에 실제로 얹기
* 글자색 ``color`` → 발행 심사가 인정하는 ``fontColor``

이 모듈은 순수 함수만 있다 — 네트워크도 브라우저도 필요 없어 테스트가 쉽다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlparse

from .blocks import LINK_IMAGE_MARK, is_animated_sticker
from ..ids import document_id, se_id

EDITOR_VERSION = "2.10.2"
DEFAULT_FONT = "nanumgothic"
DEFAULT_ALIGN = "left"
#: 본문 최대 폭(px) — 이보다 큰 이미지는 비율을 지켜 줄인다
MAX_DISPLAY_WIDTH = 936

DEFAULT_STICKER_W, DEFAULT_STICKER_H = 185, 160


class _Unset:
    def __repr__(self) -> str:  # pragma: no cover - 디버깅용
        return "UNSET"


UNSET = _Unset()


@dataclass
class Upload:
    """편집기에 올라온 사진 한 장 — 붙여넣기 응답에서 읽은 값."""

    url: str
    path: str = ""
    domain: str = "https://blogfiles.pstatic.net"
    file_name: str = ""
    width: int = 0
    height: int = 0
    original_width: int = 0
    original_height: int = 0
    file_size: int = 0
    align: str | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "Upload":
        return cls(
            url=str(data.get("url") or ""),
            path=str(data.get("path") or ""),
            domain=str(data.get("domain") or "https://blogfiles.pstatic.net"),
            file_name=str(data.get("fileName") or data.get("file_name") or ""),
            width=int(data.get("width") or 0),
            height=int(data.get("height") or 0),
            original_width=int(data.get("originalWidth") or data.get("original_width") or 0),
            original_height=int(data.get("originalHeight") or data.get("original_height") or 0),
            file_size=int(data.get("fileSize") or data.get("file_size") or 0),
            align=data.get("align"),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "path": self.path,
            "domain": self.domain,
            "fileName": self.file_name,
            "width": self.width,
            "height": self.height,
            "originalWidth": self.original_width or self.width,
            "originalHeight": self.original_height or self.height,
            "fileSize": self.file_size,
            "align": self.align,
        }


def display_size(width: Any, height: Any) -> tuple[int, int]:
    """본문 폭(936)을 넘는 사진은 비율을 지켜 줄인다."""
    width, height = int(width or 0), int(height or 0)
    if not width or width <= MAX_DISPLAY_WIDTH:
        return width, height
    return MAX_DISPLAY_WIDTH, round(height * MAX_DISPLAY_WIDTH / width)


def sticker_source_url(pack: str, seq: int) -> str:
    """스티커 컴포넌트에 싣는 주소 — 쿼리 없는 원본(편집기가 ``?type=`` 을 덧붙인다)."""
    ext = "gif" if is_animated_sticker(pack) else "png"
    return f"https://storep-phinf.pstatic.net/{pack}/original_{int(seq)}.{ext}"


def is_hidden_image(component: Mapping[str, Any]) -> bool:
    """네이버 사진 주소를 그대로 가리키는 사진인가(올리지 않는다)."""
    return bool(component.get("hiddenImage")) and bool(
        re.match(r"^https://[a-z0-9-]+\.pstatic\.net/", str(component.get("src") or ""), re.I)
    )


def is_link_image(component: Mapping[str, Any]) -> bool:
    return LINK_IMAGE_MARK in str(component.get("id") or "")


def static_map_url(latitude: Any, longitude: Any) -> str:
    """지도 그림 주소 — 편집기가 staticmap API 로 받는 것과 같은 꼴(못 받았을 때 쓰는 값)."""
    markers = (
        f"type:d|color:0x11cc73|size:mid|pos:{longitude} {latitude}|viewSizeRatio:0.7"
    )
    from urllib.parse import quote

    return (
        "https://simg.pstatic.net/static.map/v2/map/staticmap.bin?caller=smarteditor"
        f"&markers={quote(markers, safe='')}&w=700&h=315&scale=2"
    )


def to_naver_style_keys(style: Mapping[str, Any]) -> dict[str, Any]:
    """글자색은 발행할 때 이름이 바뀐다 — ``color`` → ``fontColor``.

    ``color`` 로 보내면 거부되지도 않고 조용히 무시돼 색만 빠진 채 발행된다.
    빈 색은 키 자체를 두지 않는다.
    """
    if "color" not in style:
        return dict(style)
    out = {key: value for key, value in style.items() if key != "color"}
    color = style.get("color")
    if color:
        out["fontColor"] = color
    return out


def node_style(node: Mapping[str, Any], font: str | None, force_font: bool = False) -> dict[str, Any] | None:
    """툴바에서 정한 서체를 노드에 얹는다. ``force_font`` 면 기본 서체도 얹는다."""
    style = dict(node.get("style") or {})
    if font and (force_font or font != DEFAULT_FONT) and not style.get("fontFamily"):
        style["fontFamily"] = font
    naver = to_naver_style_keys(style)
    if not naver:
        return None
    return {**naver, "@ctype": "nodeStyle"}


def paragraph_style(paragraph: Mapping[str, Any], align: str | None) -> dict[str, Any] | None:
    style = dict(paragraph.get("style") or {})
    if align and align != DEFAULT_ALIGN and not style.get("align"):
        style["align"] = align
    if not style:
        return None
    return {**style, "@ctype": "paragraphStyle"}


URL_PATTERN = re.compile(r"https?://[^\s<>\"']+|www\.[^\s<>\"']+")
_TRAILING = re.compile(r"[.,;:!?)\]}>'\"]+$")


def linked_nodes(value: str, style: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """본문에 그냥 적힌 주소를 진짜 링크로 만든다.

    SE 는 맨 URL 을 알아서 링크로 바꿔 주지 않는다. 글자 노드에
    ``link: {url, "@ctype": "urlLink"}`` 를 달아야 생긴다.
    """
    nodes: list[dict[str, Any]] = []

    def push(text: str, url: str | None = None) -> None:
        if not text:
            return
        node: dict[str, Any] = {"id": se_id(), "value": text, "@ctype": "textNode"}
        if style:
            node["style"] = dict(style)
        if url:
            node["link"] = {"url": url, "@ctype": "urlLink"}
        nodes.append(node)

    cursor = 0
    for match in URL_PATTERN.finditer(value):
        raw = match.group(0)
        tail_match = _TRAILING.search(raw)
        tail = tail_match.group(0) if tail_match else ""
        url = raw[: len(raw) - len(tail)] if tail else raw
        if not url:
            continue
        push(value[cursor:match.start()])
        push(url, url if url.startswith("http") else f"https://{url}")
        push(tail)
        cursor = match.start() + len(raw)
    push(value[cursor:])

    return nodes or [
        {"id": se_id(), "value": value, "@ctype": "textNode", **({"style": dict(style)} if style else {})}
    ]


def paragraphs(
    items: Any,
    font: str | None,
    align: str | None,
    force_font: bool = False,
) -> list[dict[str, Any]]:
    """우리 문단 목록 → 발행 폼 문단 목록."""
    out: list[dict[str, Any]] = []
    for paragraph in items or []:
        style = paragraph_style(paragraph, align)
        nodes: list[dict[str, Any]] = []
        for node in paragraph.get("nodes") or []:
            shape = node_style(node, (font or DEFAULT_FONT) if force_font else font, force_font)
            link = node.get("link") or {}
            if link.get("url"):
                # 글자 자체가 링크인 노드는 주소가 이미 달려 온다 — 그대로 옮긴다.
                item: dict[str, Any] = {"id": se_id(), "value": node.get("value") or "", "@ctype": "textNode"}
                if shape:
                    item["style"] = shape
                item["link"] = {"url": link["url"], "@ctype": "urlLink"}
                nodes.append(item)
                continue
            nodes.extend(linked_nodes(str(node.get("value") or ""), shape))
        item = {"id": se_id(), "nodes": nodes, "@ctype": "paragraph"}
        if style:
            item["style"] = style
        out.append(item)
    return out


def image_component(
    upload: Upload | Mapping[str, Any],
    *,
    represent: bool = False,
    width_percentage: float = 100,
    content_mode: str = "normal",
    align: str | None = None,
) -> dict[str, Any]:
    """업로드 결과 → 이미지 컴포넌트."""
    item = upload if isinstance(upload, Upload) else Upload.from_mapping(upload)
    width, height = display_size(item.width, item.height)
    out: dict[str, Any] = {
        "id": se_id(),
        "layout": "default",
        "src": item.url,
        "internalResource": True,
        "represent": represent,
        "path": item.path,
        "domain": "https://postfiles.pstatic.net",
        "fileSize": item.file_size,
        "width": width,
        "widthPercentage": width_percentage,
        "height": height,
        # 원본 크기는 편집기가 붙여넣을 때 적은 originalWidth 를 그대로 — 편집기의
        # width 는 표시 폭(본문 693)이라 그걸 원본으로 적으면 사진이 작게 나온다.
        "originalWidth": item.original_width or item.width,
        "originalHeight": item.original_height or item.height,
        "fileName": item.file_name,
        "caption": None,
        "format": "normal",
        "displayFormat": "normal",
        "imageLoaded": False,
        "contentMode": content_mode,
        "origin": {"srcFrom": "local", "@ctype": "imageOrigin"},
        "ai": False,
        "@ctype": "image",
    }
    picked = item.align or align
    if picked:
        out["align"] = picked
    return out


def hidden_image_component(component: Mapping[str, Any], *, align: str | None = None) -> dict[str, Any]:
    """히든 사진 → 이미지 컴포넌트. 올리지 않고 네이버 사진 주소를 그대로 가리킨다."""
    parsed = urlparse(str(component.get("src") or ""))
    width = int(component.get("width") or 0)
    height = int(component.get("height") or 0)
    shown_w, shown_h = display_size(width, height)
    out: dict[str, Any] = {
        "id": se_id(),
        "layout": "default",
        "src": parsed.geturl(),
        "internalResource": False,
        "represent": False,
        "domain": f"{parsed.scheme}://{parsed.netloc}",
        "fileSize": 0,
        "width": shown_w,
        "widthPercentage": 0,
        "height": shown_h,
        "originalWidth": width,
        "originalHeight": height,
        "caption": None,
        "format": "normal",
        "displayFormat": "normal",
        "imageLoaded": True,
        "contentMode": "fit",
        "origin": {"srcFrom": "copyUrl", "@ctype": "imageOrigin"},
        "ai": False,
    }
    if align:
        out["align"] = align
    return out


def places_map_component(component: Mapping[str, Any]) -> dict[str, Any] | None:
    """지도 블록 — thumbnail(정적 지도 그림) + places[]. 전화·예약 주소는 싣지 않는다."""
    places = [place for place in component.get("places") or [] if place.get("placeId")]
    if not places:
        return None
    first = places[0]
    latlng = first.get("latlng") or {}
    latitude = latlng.get("latitude", first.get("latitude", 0))
    longitude = latlng.get("longitude", first.get("longitude", 0))
    thumbnail = component.get("thumbnail") or {}
    return {
        "id": se_id(),
        "layout": component.get("layout") or "default",
        "searchEngine": "naver",
        "thumbnail": {"src": thumbnail.get("src") or static_map_url(latitude, longitude), "@ctype": "thumbnail"},
        "places": [
            {
                "placeId": str(place.get("placeId")),
                "name": place.get("name") or "",
                "address": place.get("address") or "",
                "latlng": {
                    "latitude": float((place.get("latlng") or {}).get("latitude", place.get("latitude", 0)) or 0),
                    "longitude": float((place.get("latlng") or {}).get("longitude", place.get("longitude", 0)) or 0),
                    "@ctype": "position",
                },
                "searchType": place.get("searchType") or "s",
                "@ctype": "place",
            }
            for place in places
        ],
        "@ctype": "placesMap",
    }


def _round2(value: float) -> float:
    """JS ``Math.round(x * 100) / 100`` — Python round 의 짝수 반올림을 피한다."""
    return math.floor(value * 100 + 0.5) / 100


def _as_upload(value: Upload | Mapping[str, Any]) -> dict[str, Any]:
    item = value if isinstance(value, Upload) else Upload.from_mapping(value)
    return item.to_mapping()


class _PayloadBuilder:
    """발행 폼 문서를 조립하는 상태 — 사진 묶음(pending)을 타입별 변환과 함께 흘려보낸다."""

    def __init__(
        self,
        document: Mapping[str, Any],
        *,
        font: str | None,
        align: str | None,
        uploads: Mapping[str, dict[str, Any]],
        signs: Mapping[str, Mapping[str, Any]],
        represent_id: str | None,
        allow_url_images: bool,
    ) -> None:
        self.font = font
        self.align = align
        self.uploads = uploads
        self.signs = signs
        self.allow_url_images = allow_url_images
        self.components: list[dict[str, Any]] = []
        self.represent: dict[str, Any] | None = None
        self.pending: list[dict[str, Any]] = []
        self.skipped_url_images: list[str] = []
        self.skipped_no_upload: list[str] = []
        self.components_in = list(document.get("components") or [])
        self.chosen_id = self._choose_represent(represent_id)

    def _choose_represent(self, represent_id: str | None) -> str | None:
        if represent_id is not UNSET:
            return represent_id  # type: ignore[return-value]
        image_blocks = [
            component
            for component in self.components_in
            if component.get("@ctype") == "image"
            and not is_link_image(component)
            and not is_hidden_image(component)
        ]
        picked = next((component for component in image_blocks if component.get("represent")), None)
        return str((picked or (image_blocks[0] if image_blocks else {})).get("id"))

    def image_align(self, item: Mapping[str, Any]) -> str | None:
        picked = item.get("align") or self.align
        return picked if picked and picked != DEFAULT_ALIGN else None

    def take(self, item: Mapping[str, Any]) -> bool:
        """첫 대표 이미지만 대표로 표시한다(본문에서 빼지는 않는다)."""
        if item.get("represent") and self.represent is None:
            self.represent = item
            return True
        return False

    def flush_hidden(self, run: list[dict[str, Any]]) -> None:
        if len(run) == 1:
            self.components.append(
                hidden_image_component(run[0]["hiddenSource"], align=self.image_align(run[0]["hiddenSource"]))
            )
            return
        ratios = [(item["width"] / item["height"]) if item["height"] > 0 else 1 for item in run]
        total = sum(ratios)
        members = []
        for index, item in enumerate(run):
            member = hidden_image_component(item["hiddenSource"])
            for key in ("align", "caption", "imageLoaded"):
                member.pop(key, None)
            member["widthPercentage"] = (ratios[index] / total) * 100
            members.append(member)
        self.components.append(
            {
                "id": se_id(),
                "layout": "default",
                "images": members,
                "contentMode": "extend",
                "@ctype": "imageStrip",
            }
        )

    def flush_uploaded(self, pending: list[dict[str, Any]]) -> None:
        if not pending:
            return
        if len(pending) == 1:
            item = pending[0]
            is_represent = self.take(item)
            self.components.append(
                image_component(
                    item,
                    represent=is_represent,
                    align=self.image_align(item),
                    width_percentage=0,
                )
            )
            pending.clear()
            return
        ratios = [(item["width"] / item["height"]) if item["height"] > 0 else 1 for item in pending]
        total = sum(ratios)
        images = []
        for index, item in enumerate(pending):
            width_percentage = _round2((ratios[index] / total) * 100)
            is_represent = self.take(item)
            bare = {key: value for key, value in item.items() if key != "align"}
            images.append(image_component(bare, represent=is_represent, width_percentage=width_percentage))
        self.components.append(
            {
                "id": se_id(),
                "layout": "slide" if pending[0].get("group") else "collage",
                "contentMode": "fit",
                "caption": None,
                "images": images,
                "@ctype": "imageGroup",
            }
        )
        pending.clear()

    def flush_pending(self) -> None:
        """모아 둔 사진을 올린 사진/히든 사진 묶음으로 흘려보낸다."""
        run: list[dict[str, Any]] = []
        for item in self.pending:
            if run and (
                bool(run[0].get("hiddenSource")) != bool(item.get("hiddenSource"))
                or (run[0].get("group") or "") != (item.get("group") or "")
            ):
                (self.flush_hidden if run[0].get("hiddenSource") else self.flush_uploaded)(run)
                run = []
            run.append(item)
        if run:
            (self.flush_hidden if run[0].get("hiddenSource") else self.flush_uploaded)(run)
        self.pending.clear()

    def add_image(self, component: Mapping[str, Any]) -> None:
        """사진 블럭 하나 — 주소만 있는 사진(히든)은 기본으로 빼고, 아니면 업로드 기록과 잇는다."""
        if is_hidden_image(component):
            if self.allow_url_images:
                self.pending.append(
                    {
                        "hiddenSource": component,
                        "width": int(component.get("width") or 0),
                        "height": int(component.get("height") or 0),
                    }
                )
            else:
                src = str(component.get("src") or "")
                if src and src not in self.skipped_url_images:
                    self.skipped_url_images.append(src)
            return
        uploaded = self.uploads.get(str(component.get("src") or ""))
        if uploaded:
            item = {
                **uploaded,
                "represent": self.chosen_id is not None and component.get("id") == self.chosen_id,
            }
            if is_link_image(component):
                item["linkImage"] = True
            if component.get("dummyGroup"):
                item["group"] = component["dummyGroup"]
            if component.get("align"):
                item["align"] = component["align"]
            self.pending.append(item)
            return
        src = str(component.get("src") or "")
        if src and src not in self.skipped_no_upload:
            self.skipped_no_upload.append(src)

    def handle(self, component: Mapping[str, Any]) -> None:
        ctype = component.get("@ctype")
        if ctype == "documentTitle":
            return
        if ctype == "image":
            self.add_image(component)
            return
        self.flush_pending()
        converter = CONVERTERS.get(str(ctype))
        if converter is not None:
            converter(self, component)

    def build(self) -> dict[str, Any]:
        for component in self.components_in:
            self.handle(component)
        self.flush_pending()
        source = next((c for c in self.components_in if c.get("@ctype") == "documentTitle"), None)
        title: dict[str, Any] = {
            "id": se_id(),
            "layout": "default",
            "title": paragraphs((source or {}).get("title"), self.font, DEFAULT_ALIGN),
            "subTitle": None,
            "align": "left",
            "@ctype": "documentTitle",
        }
        # 제목 배경(커버) 이미지는 넣지 않는다 — 네이버가 제목 컴포넌트에
        # <img class="se-title-cover-exception-image">를 따로 심고, 블라이가 이 숨은 사진을
        # '히든'으로 센다(2026-12-17 30편 실측: 히든 1 = 제목 커버 1, 커버 0인 글은 전부 히든 0).
        return {
            "documentId": "",
            "document": {
                "version": EDITOR_VERSION,
                "theme": "default",
                "language": "ko-KR",
                "id": document_id(),
                "components": [title, *self.components],
                # di: 에디터 체류 통계 — st 는 체류 ms 의 근사치
                "di": {"dif": False, "dio": [{"dis": "N", "dia": {"t": 0, "p": 0, "st": 3000, "sk": 0}}]},
            },
            "warnings": {
                "urlImages": list(self.skipped_url_images),
                "noUpload": list(self.skipped_no_upload),
            },
        }


# ---------------------------------------------------------------------------
# 블럭 타입별 변환
# ---------------------------------------------------------------------------


def convert_text(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    builder.components.append(
        {
            "id": se_id(),
            "layout": "default",
            "value": paragraphs(component.get("value"), builder.font, builder.align),
            "@ctype": "text",
        }
    )


def convert_quotation(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    source = component.get("source")
    builder.components.append(
        {
            "id": se_id(),
            "layout": component.get("layout") or "default",
            "value": paragraphs(component.get("value"), builder.font, builder.align, True),
            "source": paragraphs(source, builder.font, builder.align, True) if source else None,
            "align": component.get("align") or builder.align or DEFAULT_ALIGN,
            "@ctype": "quotation",
        }
    )


def convert_sticker(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    pack = str(component.get("packCode") or "")
    seq = int(component.get("seq") or 0)
    thumbnail = component.get("thumbnail") or {}
    builder.components.append(
        {
            "id": se_id(),
            "layout": "default",
            "align": component.get("align") or builder.align or DEFAULT_ALIGN,
            "packCode": pack,
            "seq": seq,
            "thumbnail": {
                # 쿼리 없는 원본 주소 — 편집기가 ``?type=`` 을 무조건 덧붙인다.
                "src": sticker_source_url(pack, seq),
                "width": thumbnail.get("width", DEFAULT_STICKER_W),
                "height": thumbnail.get("height", DEFAULT_STICKER_H),
                "@ctype": "thumbnail",
            },
            "format": "animated" if is_animated_sticker(pack) else "normal",
            "@ctype": "sticker",
        }
    )


def convert_table(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    builder.components.append(_table_component(component, builder.font))


def convert_map(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    made = places_map_component(component)
    if made:
        builder.components.append(made)


def convert_hline(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    builder.components.append(
        {
            "id": se_id(),
            "layout": component.get("layout") or "default",
            "align": component.get("align") or builder.align or DEFAULT_ALIGN,
            "@ctype": "horizontalLine",
        }
    )


def convert_link(builder: _PayloadBuilder, component: Mapping[str, Any]) -> None:
    found = builder.signs.get(str(component.get("link") or ""))
    sign = (found or {}).get("oglinkSign")
    if not sign:
        return  # 서명이 없으면 발행 자체가 거부된다 — 카드를 빼는 편이 낫다
    summary = ((found or {}).get("oglink") or {}).get("summary") or {}
    image = summary.get("image") or {}
    builder.components.append(
        {
            "id": se_id(),
            "layout": component.get("layout") or "large_image",
            "title": summary.get("title") or component.get("title") or "",
            "domain": summary.get("domain") or component.get("domain") or "",
            "link": component.get("link"),
            "thumbnail": {
                "src": image.get("url"),
                "width": int(image.get("width") or 0),
                "height": int(image.get("height") or 0),
                "@ctype": "thumbnail",
            }
            if image.get("url")
            else None,
            "description": summary.get("description") or component.get("description") or "",
            "video": False,
            "oglinkSign": sign,
            "align": component.get("align") or builder.align or DEFAULT_ALIGN,
            "@ctype": "oglink",
        }
    )


CONVERTERS = {
    "text": convert_text,
    "quotation": convert_quotation,
    "sticker": convert_sticker,
    "table": convert_table,
    "placesMap": convert_map,
    "horizontalLine": convert_hline,
    "oglink": convert_link,
}


def to_publish_document(
    document: Mapping[str, Any],
    *,
    font: str | None = DEFAULT_FONT,
    align: str | None = DEFAULT_ALIGN,
    uploads: Mapping[str, Upload | Mapping[str, Any]] | None = None,
    signs: Mapping[str, Mapping[str, Any]] | None = None,
    represent_id: str | None = UNSET,  # type: ignore[assignment]
    allow_url_images: bool = False,
) -> dict[str, Any]:
    """발행용 문서로 옮겨 담는다.

    ``uploads``: 우리 이미지 주소 → 업로드 결과. 못 채운 이미지 블록은 뺀다.
    ``signs``: 링크 URL → oglink 응답(``oglinkSign`` + ``oglink.summary``).
    ``allow_url_images``: 주소만 있는 사진(``hiddenImage``)을 본문에 주소째 싣는다.
    기본값은 빼는 것 — 그런 사진은 블라이가 '히든'으로 세고, 제목 배경도 같은 이유로 만들지 않는다.
    뺐거나 못 올린 사진은 결과의 ``warnings`` 에 남는다.
    """
    prepared_uploads = {str(key): _as_upload(value) for key, value in (uploads or {}).items()}
    builder = _PayloadBuilder(
        document,
        font=font,
        align=align,
        uploads=prepared_uploads,
        signs=dict(signs or {}),
        represent_id=represent_id,
        allow_url_images=allow_url_images,
    )
    return builder.build()


def _table_component(component: Mapping[str, Any], font: str | None) -> dict[str, Any]:
    """네이버 표 — table → rows(tableRow) → cells(tableCell) → value(paragraph)."""
    rows = []
    for row in component.get("rows") or []:
        cells = []
        for cell in row.get("cells") or []:
            value = cell.get("value") or [{"nodes": [{"value": ""}]}]
            item: dict[str, Any] = {
                "id": se_id(),
                "colSpan": int(cell.get("colSpan") or 1),
                "rowSpan": int(cell.get("rowSpan") or 1),
            }
            if cell.get("width"):
                item["width"] = float(cell["width"])
            if cell.get("height"):
                item["height"] = float(cell["height"])
            if cell.get("backgroundColor"):
                item["backgroundColor"] = str(cell["backgroundColor"]).lower()
            item["value"] = paragraphs(value, font, None)
            item["@ctype"] = "tableCell"
            cells.append(item)
        rows.append({"id": se_id(), "cells": cells, "@ctype": "tableRow"})
    out: dict[str, Any] = {
        "id": se_id(),
        "layout": component.get("layout") or "default",
        "width": 100,
        "rows": rows,
        "@ctype": "table",
    }
    if component.get("align") and component.get("align") != "left":
        out["align"] = component["align"]
    return out
