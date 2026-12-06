"""채우기 — 템플릿(빈 문서)에 콘텐츠를 넣어 완성된 SE 문서를 만든다.

MachineManager ``backend/app/se/build.py`` 의 ``document_from_template`` 과
``apply_generated`` 를 그대로 옮긴 것이다. 규칙은 하나다 — **블럭 순서·id·정렬은
그대로 두고 내용만 바꾼다.** 그래야 편집기에서 열었을 때 블럭 하나하나가 그대로
잡히고, 블럭을 지우거나 옮길 수 있다.

콘텐츠 사전(JSON/YAML)::

    title: "글 제목"
    texts: ["첫 칸 본문", "둘째 칸 본문"]      # text / text(head) / text(section) 순서대로
    quotes: [{text: "인용", style: "default_center"}]
    tables: [[["항목", "값"], ["무게", "1kg"]]]
    links: [{url: "https://..."}]               # 링크 카드
    inlineLinks: [{text: "예약하기", url: "https://...", at: "tail"}]
    hashtags: ["여행", "준비물"]
    images: [[{url: "...", width: 1200, height: 800}]]   # 사진 칸 순서대로 후보들
    hiddenImages: [{src: "https://blogfiles.pstatic.net/...?type=w1", width: 800, height: 600}]
    dummyImages: ["/사진/경로.jpg"]
    places: {"12345": {placeId: "12345", name: "…", address: "…", latlng: {...}}}
    mapPlaces: [{placeId: "12345", ...}]
    hashtagsAnywhere: false
    textStyle: {fontSize: fs16}                 # 테마보다 우선하는 문서별 값
    hook: "썸네일 문구"                          # 대표 이미지에 얹을 문구
    cover: 0                                     # 문구를 얹을 사진 칸(0부터)

문자열 안의 마크다운 표(``| a | b |``)는 자동으로 떼어 그 칸 바로 뒤에 표 블럭으로
넣는다. ``**굵게**`` 같은 효과는 조각 목록으로 넘길 때만 산다
(``texts: [[{text: "굵게", style: {bold: true}}]]``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

from . import blocks, tables
from .ids import IdSerial
from .registry import BlockContext, BlockRegistry, default_registry
from .templates import BlockSpec, Template, merge_styles
from .theme import Theme

#: '상단' 링크가 앉는 텍스트 칸 번호 — 몇 칸 읽은 뒤.
HEAD_SKIP = 1


@dataclass
class Layout:
    """템플릿이 만든 빈 문서 + 블럭 지도. ``document, slot_by_id = layout`` 로도 받는다."""

    document: dict[str, Any]
    slot_by_id: dict[str, str]
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __iter__(self):
        yield self.document
        yield self.slot_by_id


@dataclass
class FillResult:
    """채운 결과."""

    document: dict[str, Any]
    slot_by_id: dict[str, str]
    samples_by_id: dict[str, list[str]] = field(default_factory=dict)
    unfilled: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """빈 자리가 하나도 없이 다 찼는가."""
        return not self.unfilled


def head_index(count: int, skip: int = HEAD_SKIP) -> int:
    """'상단' 링크가 앉는 텍스트 칸 번호 — 가운데보다 앞이어야 셋의 앞뒤가 뒤집히지 않는다."""
    return max(0, min(skip, count // 2 - 1))


# ---------------------------------------------------------------------------
# 템플릿 → 빈 문서
# ---------------------------------------------------------------------------


def document_from_template(
    template: Template | Mapping[str, Any] | str,
    *,
    image_slots: int = 0,
    drop_links: bool = False,
    registry: BlockRegistry | None = None,
    theme: Theme | None = None,
) -> Layout:
    """템플릿 → 빈 문서 + 슬롯 표. 제목은 항상 맨 앞에 있다."""
    item = Template.load(template)
    registry = registry or default_registry()
    theme = theme or Theme.default()
    style = merge_styles(theme.text_style, item.text_style)

    specs = list(item.blocks)
    if drop_links:
        specs = [spec for spec in specs if spec.type != "link"]
    specs = _fit_image_specs(specs, image_slots)

    serial = IdSerial()
    slot_by_id: dict[str, str] = {}
    groups: dict[str, dict[str, Any]] = {}
    made: list[dict[str, Any]] = []

    for index, spec in enumerate(specs):
        slot = spec.type
        pinned = theme.pinned(slot, spec.pinned)
        block_id = serial(slot)

        if registry.is_custom(slot):
            ctx = BlockContext(block_id=block_id, pinned=pinned, content={}, text_style=style, index=index)
            components = registry.create(slot, ctx)
            ids = []
            for component in components:
                ids.append(component["id"])
                slot_by_id[component["id"]] = slot
            groups[ids[0]] = {"name": slot, "pinned": pinned, "ids": ids}
            made.extend(components)
            continue

        if slot == "dummy":
            pieces = blocks.dummy_blocks(block_id, pinned)
            for piece in pieces:
                slot_by_id[piece["id"]] = "dummy"
            made.extend(pieces)
            continue

        component = blocks.create_block(slot, block_id, pinned)
        if slot in ("text", "hashtags", "newline") and spec.text is not None:
            component["value"] = blocks.paragraphs_from_parts(block_id, spec.text)
        if slot == "link" and spec.url:
            component["link"] = spec.url
            component["domain"] = _host_of(spec.url)
        if slot == "table" and spec.rows:
            normalized = tables.normalize_rows(spec.rows)
            if normalized:
                component = tables.component(
                    block_id,
                    normalized,
                    header_bg=theme.table_header_bg,
                    header_color=theme.table_header_color,
                    cell_color=theme.table_cell_color,
                )
        if slot == "map" and pinned:
            component["placeId"] = pinned
        slot_by_id[block_id] = blocks.HEAD_TEXT if pinned == blocks.HEAD_PIN else (
            blocks.SECTION_TEXT if pinned == blocks.SECTION_PIN else slot
        )
        made.append(component)

    title_id = serial("title")
    document = {
        "version": "2.10.2",
        "theme": "default",
        "language": "ko-KR",
        "id": serial("doc"),
        "components": [blocks.title_block(title_id, item.title), *made],
    }
    return Layout(document=document, slot_by_id=slot_by_id, groups=groups)


def _fit_image_specs(specs: list[BlockSpec], want: int) -> list[BlockSpec]:
    """이미지 자리를 정확히 ``want`` 개로 맞춘다. 0 이면 손대지 않는다.

    많으면 고르게 솎고, 모자라면 **텍스트 자리 뒤**에 고르게 끼운다 — 앞에서
    자르면 글 뒷부분이 사진 없이 남고, 뒤에 몰아 끼우면 도입부가 글자만 가득하다.
    """
    if want <= 0:
        return specs
    spots = [i for i, spec in enumerate(specs) if spec.type == "image"]
    have = len(spots)
    if have == want:
        return specs
    if have > want:
        if want == 1:
            keep = {spots[have // 2]}
        else:
            keep = {spots[round(i * (have - 1) / (want - 1))] for i in range(want)}
        return [spec for i, spec in enumerate(specs) if spec.type != "image" or i in keep]

    need = want - have
    prefer = [
        i
        for i, spec in enumerate(specs)
        if spec.type == "text" and not (i + 1 < len(specs) and specs[i + 1].type == "image")
    ]
    used = set(prefer)
    spare = [i for i, spec in enumerate(specs) if spec.type == "text" and i not in used]
    spots = prefer + spare or [len(specs) - 1]
    per: dict[int, int] = {}
    for k in range(need):
        spot = (
            spots[round(k * (len(spots) - 1) / max(1, need - 1))]
            if need > 1
            else spots[len(spots) // 2]
        )
        per[spot] = per.get(spot, 0) + 1
    assigned = sum(per.values())
    for i in spots:
        if assigned >= need:
            break
        if i not in per:
            per[i] = 1
            assigned += 1
    while assigned < need:
        per[spots[-1]] = per.get(spots[-1], 0) + 1
        assigned += 1

    out: list[BlockSpec] = []
    for i, spec in enumerate(specs):
        out.append(spec)
        out.extend([BlockSpec(type="image")] * per.get(i, 0))
    return out


# ---------------------------------------------------------------------------
# 문서에 콘텐츠 채우기
# ---------------------------------------------------------------------------


def apply_content(
    document: dict[str, Any],
    slot_by_id: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Iterable[Iterable[Mapping[str, Any]]] | None = None,
    hook: str | None = None,
    cover: int = 0,
    theme: Theme | None = None,
    registry: BlockRegistry | None = None,
    groups: Mapping[str, Mapping[str, Any]] | None = None,
    text_style: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, list[str]], list[dict[str, str]]]:
    """생성 결과를 문서에 채운다 → ``(문서, 블럭별 사진 후보, 빈 자리)``."""
    theme = theme or Theme.default()
    registry = registry or default_registry()
    style = merge_styles(theme.text_style, text_style, content.get("textStyle"))
    content = _prepare_content(content)
    images = _normalize_images(images if images is not None else content.get("images"))

    texts = list(content.get("texts") or [])
    quotes = list(content.get("quotes") or [])
    made_tables = [
        tables.normalize_rows(item.get("rows") if isinstance(item, Mapping) else item)
        for item in content.get("tables") or []
    ]
    tables_after: dict[int, list[list[list[str]]]] = {}
    for item in content.get("inlineTables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("after"), int):
            rows = tables.normalize_rows(item.get("rows"))
            if rows:
                tables_after.setdefault(int(item["after"]), []).append(rows)

    heads = blocks.head_style(style)
    sections = blocks.section_style(style)
    accent = blocks.accent_size(style)
    marks = theme.note_marks
    text_no = 0
    head_no = 0
    image_index = 0
    stickers = list(content.get("stickers") or [])
    links = list(content.get("links") or [])
    samples_by_id: dict[str, list[str]] = {}
    unfilled: list[dict[str, str]] = []

    fixed_images = {
        "hidden": [item if isinstance(item, Mapping) else {"src": str(item)} for item in content.get("hiddenImages") or [] if item],
        "dummy": [item if isinstance(item, Mapping) else {"src": str(item)} for item in content.get("dummyImages") or [] if item],
    }
    places = content.get("places") or {}
    map_inputs = [place for place in content.get("mapPlaces") or [] if isinstance(place, Mapping) and place.get("placeId")]

    inline_links = [
        item
        for item in content.get("inlineLinks") or []
        if isinstance(item, Mapping)
        and str(item.get("text") or "").strip()
        and (
            str(item.get("url") or "").strip()
            or (item.get("display") == "box" and isinstance(item.get("box"), Mapping) and item["box"].get("lines"))
        )
    ]
    text_ids = [
        component.get("id", "")
        for component in document.get("components") or []
        if component.get("@ctype") == "text" and slot_by_id.get(component.get("id", "")) in (blocks.HEAD_TEXT, blocks.SECTION_TEXT, "text")
    ]
    links_by_block = place_inline_links(text_ids, inline_links)

    groups = groups or {}
    skip: set[str] = set()
    components: list[dict[str, Any]] = []
    custom_count = 0

    for component in document.get("components") or []:
        ctype = component.get("@ctype")
        block_id = component.get("id", "")
        slot = slot_by_id.get(block_id)

        if block_id in skip:
            continue
        if block_id in groups:
            group = groups[block_id]
            custom_count += 1
            ctx = BlockContext(
                block_id=block_id,
                pinned=group.get("pinned"),
                content=content,
                text_style=style,
                index=custom_count,
            )
            components.extend(registry.create(str(group.get("name")), ctx))
            skip.update(group.get("ids", [])[1:])
            continue

        if ctype == "documentTitle":
            if content.get("title"):
                component = {**component, "title": [blocks.paragraph(block_id, str(content["title"]))]}
            components.append(component)
            continue

        if slot == "hashtags" and content.get("hashtagsAnywhere"):
            continue
        if slot == "hashtags" and ctype == "text":
            tags = _hashtags(content)
            if tags:
                component = {**component, "value": [blocks.paragraph(block_id, " ".join(tags))]}
        elif slot in ("text", blocks.HEAD_TEXT, blocks.SECTION_TEXT) and ctype == "text":
            extra = links_by_block.get(block_id) or []
            if texts or extra:
                parts = texts.pop(0) if texts else None
                if parts is not None and slot in (blocks.HEAD_TEXT, blocks.SECTION_TEXT):
                    head_no += 1
                    shape = heads if slot == blocks.HEAD_TEXT else sections
                    parts = blocks.with_head(parts, shape["style"], head_no if shape.get("number") else None)
                value = (
                    blocks.paragraphs_from_parts(block_id, parts)
                    if parts is not None
                    else list(component.get("value") or [])
                )
                components.extend(_text_with_links(component, block_id, value, extra, accent, marks))
                for n, rows in enumerate(tables_after.get(text_no, [])):
                    components.append(
                        tables.component(
                            f"{block_id}-tbl{n}",
                            rows,
                            header_bg=theme.table_header_bg,
                            header_color=theme.table_header_color,
                            cell_color=theme.table_cell_color,
                        )
                    )
                text_no += 1
                continue
            unfilled.append({"id": block_id, "slot": str(slot), "reason": "본문이 없습니다"})
            text_no += 1
        elif slot == "newline" and ctype == "text":
            pass  # 빈 줄은 그대로 둔다(글자 한 칸을 쓰지 않는다)
        elif slot == "table" and ctype == "table":
            rows = made_tables.pop(0) if made_tables else None
            if not rows:
                unfilled.append({"id": block_id, "slot": "table", "reason": "표가 없어 블럭을 뺐습니다"})
                continue
            component = tables.component(
                block_id,
                rows,
                header_bg=theme.table_header_bg,
                header_color=theme.table_header_color,
                cell_color=theme.table_cell_color,
            )
        elif slot == "quote" and ctype == "quotation":
            if quotes:
                quote = quotes.pop(0)
                if not isinstance(quote, Mapping):
                    quote = {"text": str(quote)}
                component = {
                    **component,
                    "layout": blocks.split_align(quote.get("style"))[0] or component.get("layout"),
                    "value": [
                        blocks.paragraph(
                            block_id,
                            str(quote.get("text") or ""),
                            blocks.paragraph_align(component),
                        )
                    ],
                }
            else:
                unfilled.append({"id": block_id, "slot": "quote", "reason": "인용구가 비었습니다"})
        elif slot == "sticker" and ctype == "sticker":
            if stickers:
                sticker = stickers.pop(0)
                pack, seq = str(sticker["pack"]), int(sticker["seq"])
                component = {
                    **component,
                    "packCode": pack,
                    "seq": seq,
                    "thumbnail": {**component["thumbnail"], "src": blocks.sticker_url(pack, seq)},
                }
            else:
                unfilled.append({"id": block_id, "slot": "sticker", "reason": "스티커가 없습니다"})
        elif slot == "link" and ctype == "oglink":
            if links:
                link = links.pop(0)
                url = str(link.get("url") or "")
                component = {
                    **component,
                    "layout": link.get("layout") or component.get("layout"),
                    "link": url,
                    "domain": _host_of(url),
                    "title": str(link.get("title") or component.get("title") or ""),
                    "description": str(link.get("description") or component.get("description") or ""),
                }
            else:
                unfilled.append({"id": block_id, "slot": "link", "reason": "링크가 없습니다"})
        elif slot in blocks.FIXED_IMAGE_SLOTS and ctype == "image":
            if not fixed_images[slot]:
                unfilled.append({"id": block_id, "slot": str(slot), "reason": f"{slot} 사진이 없어 뺐습니다"})
                continue
            item = fixed_images[slot].pop(0)
            component = {**component, "src": str(item.get("src") or "")}
            if slot == "dummy":
                component = {
                    **component,
                    "width": int(item.get("width") or blocks.DUMMY_SIZE),
                    "height": int(item.get("height") or blocks.DUMMY_SIZE),
                }
            else:
                component = {
                    **component,
                    "hiddenImage": True,
                    "width": int(item.get("width") or component.get("width") or 0),
                    "height": int(item.get("height") or component.get("height") or 0),
                }
        elif slot == "map" and ctype == "placesMap":
            pinned_id = str(component.get("placeId") or "")
            if pinned_id:
                place = places.get(pinned_id)
            elif map_inputs:
                place = map_inputs.pop(0)
            elif len(places) == 1:
                place = next(iter(places.values()))
            else:
                place = None
            if not place:
                unfilled.append({"id": block_id, "slot": "map", "reason": "장소를 몰라 지도 블럭을 뺐습니다"})
                continue
            component = blocks.map_component(block_id, place)
        elif slot == "image" and ctype == "image":
            slot_samples = [
                str(sample.get("url"))
                for sample in (images[image_index] if image_index < len(images) else [])
                if isinstance(sample, Mapping) and sample.get("url")
            ]
            image_index += 1
            if slot_samples:
                samples_by_id[block_id] = slot_samples
                component = {**component, "src": slot_samples[0]}
                if image_index == cover + 1 and (hook or "").strip():
                    component["overlay"] = {
                        **blocks.DEFAULT_OVERLAY,
                        "text": hook.strip(),
                        "source": slot_samples[0],
                    }
            else:
                unfilled.append({"id": block_id, "slot": "image", "reason": "사진이 없습니다"})

        components.append(component)

    if content.get("hashtagsAnywhere"):
        tags = _hashtags(content)
        if tags:
            components.append(_hashtag_block(" ".join(tags)))

    return {**document, "components": components}, samples_by_id, unfilled


def fill(
    template: Template | Mapping[str, Any] | str,
    content: Mapping[str, Any],
    *,
    images: Iterable[Iterable[Mapping[str, Any]]] | None = None,
    hook: str | None = None,
    cover: int = 0,
    theme: Theme | str | Mapping[str, Any] | None = None,
    registry: BlockRegistry | None = None,
    image_slots: int = 0,
    drop_links: bool = False,
    represent_id: str | None = None,
    apply_theme: bool = True,
) -> FillResult:
    """템플릿 + 콘텐츠 → 완성 문서.

    ``theme`` 을 주면 채우기 전에 템플릿 ``textStyle`` 로 들어가고, 채운 뒤
    색·표·정렬을 입힌다. ``apply_theme=False`` 면 문서 모델만 만든다(테스트·수동 편집용).
    """
    theme_obj = theme if isinstance(theme, Theme) else Theme.load(theme)
    layout = document_from_template(
        template, image_slots=image_slots, drop_links=drop_links, registry=registry, theme=theme_obj
    )
    document, samples, unfilled = apply_content(
        layout.document,
        layout.slot_by_id,
        content,
        images=images,
        hook=hook if hook is not None else content.get("hook"),
        cover=cover,
        theme=theme_obj,
        registry=registry,
        groups=layout.groups,
    )
    document = with_represent_image(document, represent_id)
    if apply_theme:
        document = theme_obj.apply(document)
    warnings = [f"{item['slot']} 블럭: {item['reason']}" for item in unfilled]
    return FillResult(
        document=document,
        slot_by_id=layout.slot_by_id,
        samples_by_id=samples,
        unfilled=unfilled,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 안쪽 조각들
# ---------------------------------------------------------------------------


def _prepare_content(content: Mapping[str, Any]) -> dict[str, Any]:
    """본문에 섞여 온 마크다운 표를 떼어 ``inlineTables`` 로 옮긴다."""
    out = dict(content)
    texts = list(content.get("texts") or [])
    inline = list(content.get("inlineTables") or [])
    prepared: list[Any] = []
    for index, text in enumerate(texts):
        if isinstance(text, str) and "|" in text:
            rest, found = tables.split_markdown(text)
            for rows in found:
                inline.append({"after": index, "rows": rows})
            prepared.append(rest)
        else:
            prepared.append(text)
    out["texts"] = prepared
    out["inlineTables"] = inline
    return out


def _normalize_images(images: Any) -> list[list[Mapping[str, Any]]]:
    if not images:
        return []
    items = list(images)
    if items and isinstance(items[0], Mapping):
        return [items]  # 사진 한 칸의 후보 목록
    return [list(slot) for slot in items]


def _hashtags(content: Mapping[str, Any]) -> list[str]:
    tags = []
    for raw in content.get("hashtags") or []:
        tag = str(raw).strip().lstrip("#").strip()
        if tag:
            tags.append(f"#{tag}")
    return tags


def _hashtag_block(text: str) -> dict[str, Any]:
    block = blocks.create_block("hashtags", blocks.HASHTAG_TAIL_ID)
    return {**block, "value": [blocks.paragraph(blocks.HASHTAG_TAIL_ID, text)]}


def _host_of(url: str) -> str:
    try:
        return urlparse(url).hostname or url
    except ValueError:
        return url


def _aligned(paragraph: dict[str, Any], align: str | None) -> dict[str, Any]:
    if align:
        paragraph["style"] = {**(paragraph.get("style") or {}), "align": align}
    return paragraph


def _text_block(
    component: dict[str, Any], block_id: str, part: int, paragraphs: list[dict[str, Any]]
) -> dict[str, Any]:
    """본문 칸 조각. 첫 조각은 원래 블럭이고, 그 뒤는 새로 낸 칸이다."""
    if part == 0:
        return {**component, "value": paragraphs or [blocks.paragraph(block_id, "")]}
    return {
        **component,
        "id": f"{block_id}{blocks.LINK_TEXT_MARK}{part}",
        "value": paragraphs or [blocks.paragraph(block_id, "")],
    }


def _link_image(block_id: str, index: int, image: Mapping[str, Any]) -> dict[str, Any]:
    """링크 줄 바로 위에 까는 고정 사진 블럭 — 모양은 create_block("image") 과 같다."""
    return {
        "id": f"{block_id}{blocks.LINK_IMAGE_MARK}{index}",
        "layout": "default",
        "align": "center",
        "caption": None,
        "@ctype": "image",
        "src": str(image.get("url") or ""),
        "width": int(image.get("width") or 0) or 240,
        "height": int(image.get("height") or 0) or 320,
        "fileName": "",
    }


def _link_card(block_id: str, index: int, url: str, card: Mapping[str, Any]) -> dict[str, Any]:
    thumb = card.get("thumbnail") if isinstance(card.get("thumbnail"), Mapping) else None
    return {
        "id": f"{block_id}{blocks.LINK_CARD_MARK}{index}",
        "layout": "large_image",
        "title": str(card.get("title") or ""),
        "domain": str(card.get("domain") or _host_of(url)),
        "link": url,
        "description": str(card.get("description") or ""),
        "align": "left",
        "@ctype": "oglink",
        "thumbnail": {"src": str(thumb.get("src") or ""), "@ctype": "thumbnail"}
        if thumb and thumb.get("src")
        else None,
    }


def _text_with_links(
    component: dict[str, Any],
    block_id: str,
    paragraphs: list[dict[str, Any]],
    extra: list[Mapping[str, Any]],
    accent: str,
    marks: tuple[tuple[str, dict[str, Any]], ...] | None = None,
) -> list[dict[str, Any]]:
    """본문 칸 하나 → 본문 칸 + (사진) + 링크 칸 들.

    사진이 딸린 링크는 칸을 끊고 사진을 먼저 낸 다음, 링크 줄만 담은 칸을 새로
    낸다 — 사진 블럭은 글자 칸 안에 들어가지 않는다. 문구(note)가 실려 오면
    사진과 링크 줄 **사이**에 깐다.
    """
    out: list[dict[str, Any]] = []
    current = list(paragraphs)

    for index, item in enumerate(extra):
        image = item.get("image")
        card = item.get("display") == "card"
        align = item.get("align") if item.get("align") in ("center",) else None
        if isinstance(image, Mapping) and str(image.get("url") or "").strip():
            out.append(_text_block(component, block_id, len(out), current))
            current = []
            out.append(_link_image(block_id, index, image))
        if item.get("note"):
            current.append(blocks.blank_paragraph(block_id, index))
            for step, line in enumerate(item.get("note") or []):
                current.append(
                    _aligned(
                        blocks.note_paragraph(block_id, index, step, str(line), accent, marks),
                        align,
                    )
                )
        if card:
            out.append(_text_block(component, block_id, len(out), current))
            current = []
            out.append(_link_card(block_id, index, str(item["url"]).strip(), item.get("card") or {}))
            continue
        box = item.get("box") if item.get("display") == "box" else None
        if isinstance(box, Mapping) and box.get("lines"):
            out.append(_text_block(component, block_id, len(out), current))
            current = []
            out.append(
                tables.box(
                    f"{block_id}{blocks.LINK_BOX_MARK}{index}",
                    str(box.get("title") or ""),
                    [
                        {"text": str(line.get("text") if isinstance(line, Mapping) else line),
                         "url": str((line or {}).get("url") or "") if isinstance(line, Mapping) else ""}
                        for line in box["lines"]
                    ],
                )
            )
            continue
        current.append(blocks.blank_paragraph(block_id, index, "n" if item.get("note") else ""))
        current.append(
            _aligned(
                blocks.link_paragraph(block_id, index, str(item["text"]).strip(), str(item["url"]).strip(), accent),
                align,
            )
        )

    if current or not out:
        out.append(_text_block(component, block_id, len(out), current))
    return out


def place_inline_links(
    text_ids: list[str],
    links: list[Mapping[str, Any]],
    *,
    head_skip: int = HEAD_SKIP,
) -> dict[str, list[Mapping[str, Any]]]:
    """링크들을 어느 텍스트 칸에 붙일지 정한다.

    * ``at`` 이 있으면 그 자리 — ``first``·``head``·``middle``·``tail``
      (``middle`` 은 ``textIndex`` 로 AI 가 고른 칸을 따를 수 있다).
    * ``at`` 이 없으면 예전 규칙 — 앞의 둘은 첫 칸, 나머지는 끝 칸.
    """
    if not text_ids or not links:
        return {}
    spots: dict[str, list[Mapping[str, Any]]] = {}

    places = ("first", "head", "middle", "tail")
    if any(str(link.get("at")) in places for link in links):
        middle = len(text_ids) // 2
        where = {
            "first": 0,
            "head": head_index(len(text_ids), head_skip),
            "middle": middle,
            "tail": len(text_ids) - 1,
        }
        auto = 0
        floor = (
            where["head"] + 1
            if any(str(link.get("at")) == "head" for link in links)
            else 0
        )
        for link in links:
            at = str(link.get("at") or "")
            chosen = link.get("textIndex")
            if at == "middle" and isinstance(chosen, int) and floor <= chosen < len(text_ids):
                index = chosen
            elif at in where:
                index = where[at]
            else:
                index = 0 if auto < 2 else len(text_ids) - 1
                auto += 1
            spots.setdefault(text_ids[index], []).append(link)
        return spots

    if all(link.get("at") for link in links):
        middle = len(text_ids) // 2
        where = {
            "head": head_index(len(text_ids), head_skip),
            "middle": middle,
            "tail": len(text_ids) - 1,
        }
        for link in links:
            block_id = text_ids[where.get(str(link.get("at")), 0)]
            spots.setdefault(block_id, []).append(link)
        return spots

    head, tail = links[:2], links[2:]
    if head:
        spots.setdefault(text_ids[0], []).extend(head)
    if tail:
        spots.setdefault(text_ids[-1], []).extend(tail)
    return spots


def with_represent_image(document: dict[str, Any], image_id: str | None = None) -> dict[str, Any]:
    """대표 이미지와 제목 배경을 정한다.

    썸네일 문구를 얹은 이미지가 있으면 그것이 **무조건** 대표다. 제목 배경에는
    그 다음 이미지가 들어간다 — 글자가 박힌 정사각을 배너로 늘리면 문구가 잘린다.
    링크 줄에 딸린 고정 사진은 후보에서 뺀다.
    """
    components_in = document.get("components") or []
    images = [
        component
        for component in components_in
        if component.get("@ctype") == "image"
        and blocks.LINK_IMAGE_MARK not in str(component.get("id") or "")
        and not component.get("hiddenImage")
    ]

    baked = next((item for item in images if item.get("overlay")), None)
    if baked is not None:
        target = baked
    elif image_id:
        target = next((item for item in images if item.get("id") == image_id), None)
    else:
        target = next((item for item in images if item.get("represent")), None) or (images[0] if images else None)

    if not target:
        return {
            **document,
            "components": [
                {**component, "background": None}
                if component.get("@ctype") == "documentTitle" and component.get("background")
                else component
                for component in components_in
            ],
        }

    target_id = target.get("id")
    banner = next((item for item in images if item.get("id") != target_id), None)

    components = []
    for component in components_in:
        if component.get("@ctype") == "image":
            component = {**component, "represent": component.get("id") == target_id}
        elif component.get("@ctype") == "documentTitle":
            if banner is None:
                component = {**component, "background": None}
            else:
                background = component.get("background") or {}
                component = {
                    **component,
                    "background": {
                        "image": {**banner, "represent": False},
                        "point": background.get("point") or {"x": 50, "y": 50},
                    },
                }
        components.append(component)

    return {**document, "components": components}
