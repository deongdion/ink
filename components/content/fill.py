"""채우기 — 템플릿(빈 문서)에 콘텐츠를 넣어 완성된 SE 문서를 만든다.

네이버 스마트에디터 ONE 실측 구현의 ``document_from_template`` 과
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
from ..ids import IdSerial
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


@dataclass
class _ContentState:
    """채우는 동안 오가는 값 — apply_content 를 작은 단계들로 나누려고 모은 것."""

    document: dict[str, Any]
    slot_by_id: Mapping[str, str]
    content: dict[str, Any]
    theme: Theme
    registry: BlockRegistry
    groups: Mapping[str, Mapping[str, Any]]
    style: dict[str, Any]
    images: list[list[Mapping[str, Any]]]
    heads: dict[str, Any]
    sections: dict[str, Any]
    accent: str
    marks: Any
    texts: list[Any]
    quotes: list[Any]
    made_tables: list[Any]
    tables_after: dict[int, list[list[list[str]]]]
    links_by_block: dict[str, list[Mapping[str, Any]]]
    stickers: list[Any]
    links: list[Any]
    fixed_images: dict[str, list[dict[str, Any]]]
    places: Mapping[str, Any]
    map_inputs: list[Any]
    samples_by_id: dict[str, list[str]]
    unfilled: list[dict[str, str]]
    components: list[dict[str, Any]]
    skip: set[str] = field(default_factory=set)
    text_no: int = 0
    head_no: int = 0
    image_index: int = 0
    custom_count: int = 0


def normalize_content(
    document: dict[str, Any],
    slot_by_id: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Any = None,
    theme: Theme | None = None,
    text_style: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """콘텐츠 입력을 한 번 정리한다 — 표 분리, 사진 정규화, 링크 자리 배치."""
    theme = theme or Theme.default()
    style = merge_styles(theme.text_style, text_style, content.get("textStyle"))
    prepared = _prepare_content(content)
    normalized_images = _normalize_images(images if images is not None else prepared.get("images"))
    tables_after: dict[int, list[list[list[str]]]] = {}
    for item in prepared.get("inlineTables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("after"), int):
            rows = tables.normalize_rows(item.get("rows"))
            if rows:
                tables_after.setdefault(int(item["after"]), []).append(rows)
    inline_links = [
        item
        for item in prepared.get("inlineLinks") or []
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
        if component.get("@ctype") == "text"
        and slot_by_id.get(component.get("id", "")) in (blocks.HEAD_TEXT, blocks.SECTION_TEXT, "text")
    ]
    return {
        "content": prepared,
        "style": style,
        "images": normalized_images,
        "tables_after": tables_after,
        "links_by_block": place_inline_links(text_ids, inline_links),
        "heads": blocks.head_style(style),
        "sections": blocks.section_style(style),
        "accent": blocks.accent_size(style),
        "marks": theme.note_marks,
        "texts": list(prepared.get("texts") or []),
        "quotes": list(prepared.get("quotes") or []),
        "made_tables": [
            tables.normalize_rows(item.get("rows") if isinstance(item, Mapping) else item)
            for item in prepared.get("tables") or []
        ],
        "stickers": list(prepared.get("stickers") or []),
        "links": list(prepared.get("links") or []),
        "fixed_images": {
            "hidden": [
                item if isinstance(item, Mapping) else {"src": str(item)}
                for item in prepared.get("hiddenImages") or []
                if item
            ],
            "dummy": [
                item if isinstance(item, Mapping) else {"src": str(item)}
                for item in prepared.get("dummyImages") or []
                if item
            ],
        },
        "places": prepared.get("places") or {},
        "map_inputs": [
            place
            for place in prepared.get("mapPlaces") or []
            if isinstance(place, Mapping) and place.get("placeId")
        ],
    }


def _make_state(
    document: dict[str, Any],
    slot_by_id: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Any,
    theme: Theme | None,
    registry: BlockRegistry | None,
    groups: Mapping[str, Mapping[str, Any]] | None,
    text_style: Mapping[str, Any] | None,
) -> _ContentState:
    prepared = normalize_content(document, slot_by_id, content, images=images, theme=theme, text_style=text_style)
    return _ContentState(
        document=document,
        slot_by_id=slot_by_id,
        content=prepared["content"],
        theme=theme or Theme.default(),
        registry=registry or default_registry(),
        groups=groups or {},
        style=prepared["style"],
        images=prepared["images"],
        heads=prepared["heads"],
        sections=prepared["sections"],
        accent=prepared["accent"],
        marks=prepared["marks"],
        texts=prepared["texts"],
        quotes=prepared["quotes"],
        made_tables=prepared["made_tables"],
        tables_after=prepared["tables_after"],
        links_by_block=prepared["links_by_block"],
        stickers=prepared["stickers"],
        links=prepared["links"],
        fixed_images=prepared["fixed_images"],
        places=prepared["places"],
        map_inputs=prepared["map_inputs"],
        samples_by_id={},
        unfilled=[],
        components=[],
    )


def _apply_group(state: _ContentState, component: Mapping[str, Any], group: Mapping[str, Any]) -> list[dict[str, Any]]:
    """커스텀 블럭 묶음 — 묶음 정의로 다시 만든다."""
    block_id = str(component.get("id", ""))
    state.custom_count += 1
    ctx = BlockContext(
        block_id=block_id,
        pinned=group.get("pinned"),
        content=state.content,
        text_style=state.style,
        index=state.custom_count,
    )
    made = state.registry.create(str(group.get("name")), ctx)
    state.skip.update(group.get("ids", [])[1:])
    return list(made)


def _apply_title(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    if state.content.get("title"):
        component = {**component, "title": [blocks.paragraph(block_id, str(state.content["title"]))]}
    return [component]


def _apply_hashtags(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    tags = _hashtags(state.content)
    if tags:
        component = {**component, "value": [blocks.paragraph(block_id, " ".join(tags))]}
    return [component]


def _apply_text(state: _ContentState, component: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    """본문 칸 — 글·링크·표를 채운다. 내용이 없으면 빈 블럭으로 남기고 기록한다."""
    block_id = component.get("id", "")
    extra = state.links_by_block.get(block_id) or []
    if not (state.texts or extra):
        state.unfilled.append({"id": block_id, "slot": str(slot), "reason": "본문이 없습니다"})
        state.text_no += 1
        return [component]
    parts = state.texts.pop(0) if state.texts else None
    if parts is not None and slot in (blocks.HEAD_TEXT, blocks.SECTION_TEXT):
        state.head_no += 1
        shape = state.heads if slot == blocks.HEAD_TEXT else state.sections
        parts = blocks.with_head(parts, shape["style"], state.head_no if shape.get("number") else None)
    value = (
        blocks.paragraphs_from_parts(block_id, parts)
        if parts is not None
        else list(component.get("value") or [])
    )
    made = _text_with_links(component, block_id, value, extra, state.accent, state.marks)
    for number, rows in enumerate(state.tables_after.get(state.text_no, [])):
        made.append(
            tables.component(
                f"{block_id}-tbl{number}",
                rows,
                header_bg=state.theme.table_header_bg,
                header_color=state.theme.table_header_color,
                cell_color=state.theme.table_cell_color,
            )
        )
    state.text_no += 1
    return made


def _apply_table(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if state.made_tables:
        rows = state.made_tables.pop(0)
        if rows:
            return [
                tables.component(
                    component.get("id", ""),
                    rows,
                    header_bg=state.theme.table_header_bg,
                    header_color=state.theme.table_header_color,
                    cell_color=state.theme.table_cell_color,
                )
            ]
    state.unfilled.append({"id": component.get("id", ""), "slot": "table", "reason": "표가 없어 블럭을 뺐습니다"})
    return []


def _apply_quote(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    if not state.quotes:
        state.unfilled.append({"id": block_id, "slot": "quote", "reason": "인용구가 비었습니다"})
        return [component]
    quote = state.quotes.pop(0)
    if not isinstance(quote, Mapping):
        quote = {"text": str(quote)}
    made = {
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
    return [made]


def _apply_sticker(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if not state.stickers:
        state.unfilled.append({"id": component.get("id", ""), "slot": "sticker", "reason": "스티커가 없습니다"})
        return [component]
    sticker = state.stickers.pop(0)
    pack, seq = str(sticker["pack"]), int(sticker["seq"])
    made = {
        **component,
        "packCode": pack,
        "seq": seq,
        "thumbnail": {**component["thumbnail"], "src": blocks.sticker_url(pack, seq)},
    }
    return [made]


def _apply_link(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if not state.links:
        state.unfilled.append({"id": component.get("id", ""), "slot": "link", "reason": "링크가 없습니다"})
        return [component]
    link = state.links.pop(0)
    url = str(link.get("url") or "")
    made = {
        **component,
        "layout": link.get("layout") or component.get("layout"),
        "link": url,
        "domain": _host_of(url),
        "title": str(link.get("title") or component.get("title") or ""),
        "description": str(link.get("description") or component.get("description") or ""),
    }
    return [made]


def _apply_fixed_image(state: _ContentState, component: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    queue = state.fixed_images[slot]
    if not queue:
        state.unfilled.append({"id": block_id, "slot": str(slot), "reason": f"{slot} 사진이 없어 뺐습니다"})
        return []
    item = queue.pop(0)
    made = {**component, "src": str(item.get("src") or "")}
    if slot == "dummy":
        made = {
            **made,
            "width": int(item.get("width") or blocks.DUMMY_SIZE),
            "height": int(item.get("height") or blocks.DUMMY_SIZE),
        }
        return [made]
    made = {
        **made,
        "hiddenImage": True,
        "width": int(item.get("width") or component.get("width") or 0),
        "height": int(item.get("height") or component.get("height") or 0),
    }
    return [made]


def _apply_map(state: _ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    pinned_id = str(component.get("placeId") or "")
    if pinned_id:
        place = state.places.get(pinned_id)
    elif state.map_inputs:
        place = state.map_inputs.pop(0)
    elif len(state.places) == 1:
        place = next(iter(state.places.values()))
    else:
        place = None
    if not place:
        state.unfilled.append({"id": block_id, "slot": "map", "reason": "장소를 몰라 지도 블럭을 뺐습니다"})
        return []
    return [blocks.map_component(block_id, place)]


def _apply_image(state: _ContentState, component: dict[str, Any], hook: str | None, cover: int) -> list[dict[str, Any]]:
    block_id = component.get("id", "")
    slot_samples = [
        str(sample.get("url"))
        for sample in (state.images[state.image_index] if state.image_index < len(state.images) else [])
        if isinstance(sample, Mapping) and sample.get("url")
    ]
    state.image_index += 1
    if not slot_samples:
        state.unfilled.append({"id": block_id, "slot": "image", "reason": "사진이 없습니다"})
        return [component]
    state.samples_by_id[block_id] = slot_samples
    made = {**component, "src": slot_samples[0]}
    if state.image_index == cover + 1 and (hook or "").strip():
        made["overlay"] = {
            **blocks.DEFAULT_OVERLAY,
            "text": hook.strip(),
            "source": slot_samples[0],
        }
    return [made]


def _apply_component(
    state: _ContentState,
    component: dict[str, Any],
    *,
    hook: str | None,
    cover: int,
) -> list[dict[str, Any]]:
    """블럭 하나를 알맞은 처리로 넘긴다."""
    ctype = component.get("@ctype")
    block_id = component.get("id", "")
    slot = state.slot_by_id.get(block_id)

    if block_id in state.groups:
        return _apply_group(state, component, state.groups[block_id])
    if ctype == "documentTitle":
        return _apply_title(state, component)
    if slot == "hashtags" and state.content.get("hashtagsAnywhere"):
        return []
    if slot == "hashtags" and ctype == "text":
        return _apply_hashtags(state, component)
    if slot in ("text", blocks.HEAD_TEXT, blocks.SECTION_TEXT) and ctype == "text":
        return _apply_text(state, component, str(slot))
    if slot == "newline" and ctype == "text":
        return [component]
    if slot == "table" and ctype == "table":
        return _apply_table(state, component)
    if slot == "quote" and ctype == "quotation":
        return _apply_quote(state, component)
    if slot == "sticker" and ctype == "sticker":
        return _apply_sticker(state, component)
    if slot == "link" and ctype == "oglink":
        return _apply_link(state, component)
    if slot in blocks.FIXED_IMAGE_SLOTS and ctype == "image":
        return _apply_fixed_image(state, component, str(slot))
    if slot == "map" and ctype == "placesMap":
        return _apply_map(state, component)
    if slot == "image" and ctype == "image":
        return _apply_image(state, component, hook, cover)
    return [component]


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
    state = _make_state(
        document,
        slot_by_id,
        content,
        images=images,
        theme=theme,
        registry=registry,
        groups=groups,
        text_style=text_style,
    )
    for component in document.get("components") or []:
        block_id = component.get("id", "")
        if block_id in state.skip:
            continue
        state.components.extend(_apply_component(state, component, hook=hook, cover=cover))

    if state.content.get("hashtagsAnywhere"):
        tags = _hashtags(state.content)
        if tags:
            state.components.append(_hashtag_block(" ".join(tags)))

    return {**document, "components": state.components}, state.samples_by_id, state.unfilled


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
    """대표 이미지를 정한다.

    썸네일 문구를 얹은 이미지가 있으면 그것이 **무조건** 대표다.
    링크 줄에 딸린 고정 사진은 후보에서 뺀다.

    제목 배경(커버)은 만들지 않는다 — 네이버가 제목 컴포넌트에 숨은 사진
    (``se-title-cover-exception-image``)을 심고, 블라이가 그것을 '히든'으로 센다
    (2026-12-17 실측). 그래서 예전에 배경으로 쓰던 '그 다음 이미지'도 본문 사진으로만 둔다.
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

    components = []
    for component in components_in:
        if component.get("@ctype") == "image":
            component = {**component, "represent": component.get("id") == target_id}
        elif component.get("@ctype") == "documentTitle" and component.get("background"):
            component = {**component, "background": None}
        components.append(component)

    return {**document, "components": components}
