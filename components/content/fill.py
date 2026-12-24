"""채우기 — 템플릿(빈 문서)에 콘텐츠를 넣어 완성된 SE 문서를 만든다.

네이버 스마트에디터 ONE 실측 구현을 그대로 옮긴 것이다. 규칙은 하나다 — **블럭 순서·id·정렬은
그대로 두고 내용만 바꾼다.** 그래야 편집기에서 열었을 때 블럭 하나하나가 그대로
잡히고, 블럭을 지우거나 옮길 수 있다.

콘텐츠 사전(JSON/YAML)::

    title: "글 제목"
    texts: ["첫 칸 본문", "둘째 칸 본문"]      # text / text(head) / text(section) 순서대로
    quotes: [{text: "인용", style: "defaultcenter"}]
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
from .registry import BlockContext, BlockRegistry, defaultregistry
from .templates import BlockSpec, Template, mergestyles
from .theme import Theme

#: '상단' 링크가 앉는 텍스트 칸 번호 — 몇 칸 읽은 뒤.
HEADSKIP = 1


@dataclass
class Layout:
    """템플릿이 만든 빈 문서 + 블럭 지도. ``document, slotbyid = layout`` 로도 받는다."""

    document: dict[str, Any]
    slotbyid: dict[str, str]
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __iter__(self):
        yield self.document
        yield self.slotbyid


@dataclass
class FillResult:
    """채운 결과."""

    document: dict[str, Any]
    slotbyid: dict[str, str]
    samplesbyid: dict[str, list[str]] = field(default_factory=dict)
    unfilled: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """빈 자리가 하나도 없이 다 찼는가."""
        return not self.unfilled


def headindex(count: int, skip: int = HEADSKIP) -> int:
    """'상단' 링크가 앉는 텍스트 칸 번호 — 가운데보다 앞이어야 셋의 앞뒤가 뒤집히지 않는다."""
    return max(0, min(skip, count // 2 - 1))


# ---------------------------------------------------------------------------
# 템플릿 → 빈 문서
# ---------------------------------------------------------------------------


def documentfromtemplate(
    template: Template | Mapping[str, Any] | str,
    *,
    imageslots: int = 0,
    droplinks: bool = False,
    registry: BlockRegistry | None = None,
    theme: Theme | None = None,
) -> Layout:
    """템플릿 → 빈 문서 + 슬롯 표. 제목은 항상 맨 앞에 있다."""
    item = Template.load(template)
    registry = registry or defaultregistry()
    theme = theme or Theme.default()
    style = mergestyles(theme.textstyle, item.textstyle)

    specs = list(item.blocks)
    if droplinks:
        specs = [spec for spec in specs if spec.type != "link"]
    specs = fitimagespecs(specs, imageslots)

    serial = IdSerial()
    slotbyid: dict[str, str] = {}
    groups: dict[str, dict[str, Any]] = {}
    made: list[dict[str, Any]] = []

    for index, spec in enumerate(specs):
        slot = spec.type
        pinned = theme.pinned(slot, spec.pinned)
        blockid = serial(slot)

        if registry.iscustom(slot):
            ctx = BlockContext(blockid=blockid, pinned=pinned, content={}, textstyle=style, index=index)
            components = registry.create(slot, ctx)
            ids = []
            for component in components:
                ids.append(component["id"])
                slotbyid[component["id"]] = slot
            groups[ids[0]] = {"name": slot, "pinned": pinned, "ids": ids}
            made.extend(components)
            continue

        if slot == "dummy":
            pieces = blocks.dummyblocks(blockid, pinned)
            for piece in pieces:
                slotbyid[piece["id"]] = "dummy"
            made.extend(pieces)
            continue

        component = blocks.createblock(slot, blockid, pinned)
        if slot in ("text", "hashtags", "newline") and spec.text is not None:
            component["value"] = blocks.paragraphsfromparts(blockid, spec.text)
        if slot == "link" and spec.url:
            component["link"] = spec.url
            component["domain"] = hostof(spec.url)
        if slot == "table" and spec.rows:
            normalized = tables.normalizerows(spec.rows)
            if normalized:
                component = tables.component(
                    blockid,
                    normalized,
                    headerbg=theme.tableheaderbg,
                    headercolor=theme.tableheadercolor,
                    cellcolor=theme.tablecellcolor,
                )
        if slot == "map" and pinned:
            component["placeId"] = pinned
        slotbyid[blockid] = blocks.HEADTEXT if pinned == blocks.HEADPIN else (
            blocks.SECTIONTEXT if pinned == blocks.SECTIONPIN else slot
        )
        made.append(component)

    titleid = serial("title")
    document = {
        "version": "2.10.2",
        "theme": "default",
        "language": "ko-KR",
        "id": serial("doc"),
        "components": [blocks.titleblock(titleid, item.title), *made],
    }
    return Layout(document=document, slotbyid=slotbyid, groups=groups)


def fitimagespecs(specs: list[BlockSpec], want: int) -> list[BlockSpec]:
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
class ContentState:
    """채우는 동안 오가는 값 — applycontent 를 작은 단계들로 나누려고 모은 것."""

    document: dict[str, Any]
    slotbyid: Mapping[str, str]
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
    madetables: list[Any]
    tablesafter: dict[int, list[list[list[str]]]]
    linksbyblock: dict[str, list[Mapping[str, Any]]]
    stickers: list[Any]
    links: list[Any]
    fixedimages: dict[str, list[dict[str, Any]]]
    places: Mapping[str, Any]
    mapinputs: list[Any]
    samplesbyid: dict[str, list[str]]
    unfilled: list[dict[str, str]]
    components: list[dict[str, Any]]
    skip: set[str] = field(default_factory=set)
    textno: int = 0
    headno: int = 0
    imageindex: int = 0
    customcount: int = 0


def normalizecontent(
    document: dict[str, Any],
    slotbyid: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Any = None,
    theme: Theme | None = None,
    textstyle: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """콘텐츠 입력을 한 번 정리한다 — 표 분리, 사진 정규화, 링크 자리 배치."""
    theme = theme or Theme.default()
    style = mergestyles(theme.textstyle, textstyle, content.get("textStyle"))
    prepared = preparecontent(content)
    normalizedimages = normalizeimages(images if images is not None else prepared.get("images"))
    tablesafter: dict[int, list[list[list[str]]]] = {}
    for item in prepared.get("inlineTables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("after"), int):
            rows = tables.normalizerows(item.get("rows"))
            if rows:
                tablesafter.setdefault(int(item["after"]), []).append(rows)
    inlinelinks = [
        item
        for item in prepared.get("inlineLinks") or []
        if isinstance(item, Mapping)
        and str(item.get("text") or "").strip()
        and (
            str(item.get("url") or "").strip()
            or (item.get("display") == "box" and isinstance(item.get("box"), Mapping) and item["box"].get("lines"))
        )
    ]
    textids = [
        component.get("id", "")
        for component in document.get("components") or []
        if component.get("@ctype") == "text"
        and slotbyid.get(component.get("id", "")) in (blocks.HEADTEXT, blocks.SECTIONTEXT, "text")
    ]
    return {
        "content": prepared,
        "style": style,
        "images": normalizedimages,
        "tablesafter": tablesafter,
        "linksbyblock": placeinlinelinks(textids, inlinelinks),
        "heads": blocks.headstyle(style),
        "sections": blocks.sectionstyle(style),
        "accent": blocks.accentsize(style),
        "marks": theme.notemarks,
        "texts": list(prepared.get("texts") or []),
        "quotes": list(prepared.get("quotes") or []),
        "madetables": [
            tables.normalizerows(item.get("rows") if isinstance(item, Mapping) else item)
            for item in prepared.get("tables") or []
        ],
        "stickers": list(prepared.get("stickers") or []),
        "links": list(prepared.get("links") or []),
        "fixedimages": {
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
        "mapinputs": [
            place
            for place in prepared.get("mapPlaces") or []
            if isinstance(place, Mapping) and place.get("placeId")
        ],
    }


def newstate(
    document: dict[str, Any],
    slotbyid: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Any,
    theme: Theme | None,
    registry: BlockRegistry | None,
    groups: Mapping[str, Mapping[str, Any]] | None,
    textstyle: Mapping[str, Any] | None,
) -> ContentState:
    prepared = normalizecontent(document, slotbyid, content, images=images, theme=theme, textstyle=textstyle)
    return ContentState(
        document=document,
        slotbyid=slotbyid,
        content=prepared["content"],
        theme=theme or Theme.default(),
        registry=registry or defaultregistry(),
        groups=groups or {},
        style=prepared["style"],
        images=prepared["images"],
        heads=prepared["heads"],
        sections=prepared["sections"],
        accent=prepared["accent"],
        marks=prepared["marks"],
        texts=prepared["texts"],
        quotes=prepared["quotes"],
        madetables=prepared["madetables"],
        tablesafter=prepared["tablesafter"],
        linksbyblock=prepared["linksbyblock"],
        stickers=prepared["stickers"],
        links=prepared["links"],
        fixedimages=prepared["fixedimages"],
        places=prepared["places"],
        mapinputs=prepared["mapinputs"],
        samplesbyid={},
        unfilled=[],
        components=[],
    )


def applygroup(state: ContentState, component: Mapping[str, Any], group: Mapping[str, Any]) -> list[dict[str, Any]]:
    """커스텀 블럭 묶음 — 묶음 정의로 다시 만든다."""
    blockid = str(component.get("id", ""))
    state.customcount += 1
    ctx = BlockContext(
        blockid=blockid,
        pinned=group.get("pinned"),
        content=state.content,
        textstyle=state.style,
        index=state.customcount,
    )
    made = state.registry.create(str(group.get("name")), ctx)
    state.skip.update(group.get("ids", [])[1:])
    return list(made)


def applytitle(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    if state.content.get("title"):
        component = {**component, "title": [blocks.paragraph(blockid, str(state.content["title"]))]}
    return [component]


def applyhashtags(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    tags = hashtags(state.content)
    if tags:
        component = {**component, "value": [blocks.paragraph(blockid, " ".join(tags))]}
    return [component]


def applytext(state: ContentState, component: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    """본문 칸 — 글·링크·표를 채운다. 내용이 없으면 빈 블럭으로 남기고 기록한다."""
    blockid = component.get("id", "")
    extra = state.linksbyblock.get(blockid) or []
    if not (state.texts or extra):
        state.unfilled.append({"id": blockid, "slot": str(slot), "reason": "본문이 없습니다"})
        state.textno += 1
        return [component]
    parts = state.texts.pop(0) if state.texts else None
    if parts is not None and slot in (blocks.HEADTEXT, blocks.SECTIONTEXT):
        state.headno += 1
        shape = state.heads if slot == blocks.HEADTEXT else state.sections
        parts = blocks.withhead(parts, shape["style"], state.headno if shape.get("number") else None)
    value = (
        blocks.paragraphsfromparts(blockid, parts)
        if parts is not None
        else list(component.get("value") or [])
    )
    made = textwithlinks(component, blockid, value, extra, state.accent, state.marks)
    for number, rows in enumerate(state.tablesafter.get(state.textno, [])):
        made.append(
            tables.component(
                f"{blockid}-tbl{number}",
                rows,
                headerbg=state.theme.tableheaderbg,
                headercolor=state.theme.tableheadercolor,
                cellcolor=state.theme.tablecellcolor,
            )
        )
    state.textno += 1
    return made


def applytable(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if state.madetables:
        rows = state.madetables.pop(0)
        if rows:
            return [
                tables.component(
                    component.get("id", ""),
                    rows,
                    headerbg=state.theme.tableheaderbg,
                    headercolor=state.theme.tableheadercolor,
                    cellcolor=state.theme.tablecellcolor,
                )
            ]
    state.unfilled.append({"id": component.get("id", ""), "slot": "table", "reason": "표가 없어 블럭을 뺐습니다"})
    return []


def applyquote(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    if not state.quotes:
        state.unfilled.append({"id": blockid, "slot": "quote", "reason": "인용구가 비었습니다"})
        return [component]
    quote = state.quotes.pop(0)
    if not isinstance(quote, Mapping):
        quote = {"text": str(quote)}
    made = {
        **component,
        "layout": blocks.splitalign(quote.get("style"))[0] or component.get("layout"),
        "value": [
            blocks.paragraph(
                blockid,
                str(quote.get("text") or ""),
                blocks.paragraphalign(component),
            )
        ],
    }
    return [made]


def applysticker(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if not state.stickers:
        state.unfilled.append({"id": component.get("id", ""), "slot": "sticker", "reason": "스티커가 없습니다"})
        return [component]
    sticker = state.stickers.pop(0)
    pack, seq = str(sticker["pack"]), int(sticker["seq"])
    made = {
        **component,
        "packCode": pack,
        "seq": seq,
        "thumbnail": {**component["thumbnail"], "src": blocks.stickerurl(pack, seq)},
    }
    return [made]


def applylink(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    if not state.links:
        state.unfilled.append({"id": component.get("id", ""), "slot": "link", "reason": "링크가 없습니다"})
        return [component]
    link = state.links.pop(0)
    url = str(link.get("url") or "")
    made = {
        **component,
        "layout": link.get("layout") or component.get("layout"),
        "link": url,
        "domain": hostof(url),
        "title": str(link.get("title") or component.get("title") or ""),
        "description": str(link.get("description") or component.get("description") or ""),
    }
    return [made]


def applyfixedimage(state: ContentState, component: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    queue = state.fixedimages[slot]
    if not queue:
        state.unfilled.append({"id": blockid, "slot": str(slot), "reason": f"{slot} 사진이 없어 뺐습니다"})
        return []
    item = queue.pop(0)
    made = {**component, "src": str(item.get("src") or "")}
    if slot == "dummy":
        made = {
            **made,
            "width": int(item.get("width") or blocks.DUMMYSIZE),
            "height": int(item.get("height") or blocks.DUMMYSIZE),
        }
        return [made]
    made = {
        **made,
        "hiddenImage": True,
        "width": int(item.get("width") or component.get("width") or 0),
        "height": int(item.get("height") or component.get("height") or 0),
    }
    return [made]


def applymap(state: ContentState, component: dict[str, Any]) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    pinnedid = str(component.get("placeId") or "")
    if pinnedid:
        place = state.places.get(pinnedid)
    elif state.mapinputs:
        place = state.mapinputs.pop(0)
    elif len(state.places) == 1:
        place = next(iter(state.places.values()))
    else:
        place = None
    if not place:
        state.unfilled.append({"id": blockid, "slot": "map", "reason": "장소를 몰라 지도 블럭을 뺐습니다"})
        return []
    return [blocks.mapcomponent(blockid, place)]


def applyimage(state: ContentState, component: dict[str, Any], hook: str | None, cover: int) -> list[dict[str, Any]]:
    blockid = component.get("id", "")
    slotsamples = [
        str(sample.get("url"))
        for sample in (state.images[state.imageindex] if state.imageindex < len(state.images) else [])
        if isinstance(sample, Mapping) and sample.get("url")
    ]
    state.imageindex += 1
    if not slotsamples:
        state.unfilled.append({"id": blockid, "slot": "image", "reason": "사진이 없습니다"})
        return [component]
    state.samplesbyid[blockid] = slotsamples
    made = {**component, "src": slotsamples[0]}
    if state.imageindex == cover + 1 and (hook or "").strip():
        made["overlay"] = {
            **blocks.DEFAULTOVERLAY,
            "text": hook.strip(),
            "source": slotsamples[0],
        }
    return [made]


def applycomponent(
    state: ContentState,
    component: dict[str, Any],
    *,
    hook: str | None,
    cover: int,
) -> list[dict[str, Any]]:
    """블럭 하나를 알맞은 처리로 넘긴다."""
    ctype = component.get("@ctype")
    blockid = component.get("id", "")
    slot = state.slotbyid.get(blockid)

    if blockid in state.groups:
        return applygroup(state, component, state.groups[blockid])
    if ctype == "documentTitle":
        return applytitle(state, component)
    if slot == "hashtags" and state.content.get("hashtagsAnywhere"):
        return []
    if slot == "hashtags" and ctype == "text":
        return applyhashtags(state, component)
    if slot in ("text", blocks.HEADTEXT, blocks.SECTIONTEXT) and ctype == "text":
        return applytext(state, component, str(slot))
    if slot == "newline" and ctype == "text":
        return [component]
    if slot == "table" and ctype == "table":
        return applytable(state, component)
    if slot == "quote" and ctype == "quotation":
        return applyquote(state, component)
    if slot == "sticker" and ctype == "sticker":
        return applysticker(state, component)
    if slot == "link" and ctype == "oglink":
        return applylink(state, component)
    if slot in blocks.FIXEDIMAGESLOTS and ctype == "image":
        return applyfixedimage(state, component, str(slot))
    if slot == "map" and ctype == "placesMap":
        return applymap(state, component)
    if slot == "image" and ctype == "image":
        return applyimage(state, component, hook, cover)
    return [component]


def applycontent(
    document: dict[str, Any],
    slotbyid: Mapping[str, str],
    content: Mapping[str, Any],
    *,
    images: Iterable[Iterable[Mapping[str, Any]]] | None = None,
    hook: str | None = None,
    cover: int = 0,
    theme: Theme | None = None,
    registry: BlockRegistry | None = None,
    groups: Mapping[str, Mapping[str, Any]] | None = None,
    textstyle: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, list[str]], list[dict[str, str]]]:
    """생성 결과를 문서에 채운다 → ``(문서, 블럭별 사진 후보, 빈 자리)``."""
    state = newstate(
        document,
        slotbyid,
        content,
        images=images,
        theme=theme,
        registry=registry,
        groups=groups,
        textstyle=textstyle,
    )
    for component in document.get("components") or []:
        blockid = component.get("id", "")
        if blockid in state.skip:
            continue
        state.components.extend(applycomponent(state, component, hook=hook, cover=cover))

    if state.content.get("hashtagsAnywhere"):
        tags = hashtags(state.content)
        if tags:
            state.components.append(hashtagblock(" ".join(tags)))

    return {**document, "components": state.components}, state.samplesbyid, state.unfilled


def fill(
    template: Template | Mapping[str, Any] | str,
    content: Mapping[str, Any],
    *,
    images: Iterable[Iterable[Mapping[str, Any]]] | None = None,
    hook: str | None = None,
    cover: int = 0,
    theme: Theme | str | Mapping[str, Any] | None = None,
    registry: BlockRegistry | None = None,
    imageslots: int = 0,
    droplinks: bool = False,
    representid: str | None = None,
    applytheme: bool = True,
) -> FillResult:
    """템플릿 + 콘텐츠 → 완성 문서.

    ``theme`` 을 주면 채우기 전에 템플릿 ``textStyle`` 로 들어가고, 채운 뒤
    색·표·정렬을 입힌다. ``applytheme=False`` 면 문서 모델만 만든다(테스트·수동 편집용).
    """
    themeobj = theme if isinstance(theme, Theme) else Theme.load(theme)
    layout = documentfromtemplate(
        template, imageslots=imageslots, droplinks=droplinks, registry=registry, theme=themeobj
    )
    document, samples, unfilled = applycontent(
        layout.document,
        layout.slotbyid,
        content,
        images=images,
        hook=hook if hook is not None else content.get("hook"),
        cover=cover,
        theme=themeobj,
        registry=registry,
        groups=layout.groups,
    )
    document = withrepresentimage(document, representid)
    if applytheme:
        document = themeobj.apply(document)
    warnings = [f"{item['slot']} 블럭: {item['reason']}" for item in unfilled]
    return FillResult(
        document=document,
        slotbyid=layout.slotbyid,
        samplesbyid=samples,
        unfilled=unfilled,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 안쪽 조각들
# ---------------------------------------------------------------------------


def preparecontent(content: Mapping[str, Any]) -> dict[str, Any]:
    """본문에 섞여 온 마크다운 표를 떼어 ``inlineTables`` 로 옮긴다."""
    out = dict(content)
    texts = list(content.get("texts") or [])
    inline = list(content.get("inlineTables") or [])
    prepared: list[Any] = []
    for index, text in enumerate(texts):
        if isinstance(text, str) and "|" in text:
            rest, found = tables.splitmarkdown(text)
            for rows in found:
                inline.append({"after": index, "rows": rows})
            prepared.append(rest)
        else:
            prepared.append(text)
    out["texts"] = prepared
    out["inlineTables"] = inline
    return out


def normalizeimages(images: Any) -> list[list[Mapping[str, Any]]]:
    if not images:
        return []
    items = list(images)
    if items and isinstance(items[0], Mapping):
        return [items]  # 사진 한 칸의 후보 목록
    return [list(slot) for slot in items]


def hashtags(content: Mapping[str, Any]) -> list[str]:
    tags = []
    for raw in content.get("hashtags") or []:
        tag = str(raw).strip().lstrip("#").strip()
        if tag:
            tags.append(f"#{tag}")
    return tags


def hashtagblock(text: str) -> dict[str, Any]:
    block = blocks.createblock("hashtags", blocks.HASHTAGTAILID)
    return {**block, "value": [blocks.paragraph(blocks.HASHTAGTAILID, text)]}


def hostof(url: str) -> str:
    try:
        return urlparse(url).hostname or url
    except ValueError:
        return url


def aligned(paragraph: dict[str, Any], align: str | None) -> dict[str, Any]:
    if align:
        paragraph["style"] = {**(paragraph.get("style") or {}), "align": align}
    return paragraph


def maketextblock(
    component: dict[str, Any], blockid: str, part: int, paragraphs: list[dict[str, Any]]
) -> dict[str, Any]:
    """본문 칸 조각. 첫 조각은 원래 블럭이고, 그 뒤는 새로 낸 칸이다."""
    if part == 0:
        return {**component, "value": paragraphs or [blocks.paragraph(blockid, "")]}
    return {
        **component,
        "id": f"{blockid}{blocks.LINKTEXTMARK}{part}",
        "value": paragraphs or [blocks.paragraph(blockid, "")],
    }


def linkimage(blockid: str, index: int, image: Mapping[str, Any]) -> dict[str, Any]:
    """링크 줄 바로 위에 까는 고정 사진 블럭 — 모양은 createblock("image") 과 같다."""
    return {
        "id": f"{blockid}{blocks.LINKIMAGEMARK}{index}",
        "layout": "default",
        "align": "center",
        "caption": None,
        "@ctype": "image",
        "src": str(image.get("url") or ""),
        "width": int(image.get("width") or 0) or 240,
        "height": int(image.get("height") or 0) or 320,
        "fileName": "",
    }


def linkcard(blockid: str, index: int, url: str, card: Mapping[str, Any]) -> dict[str, Any]:
    thumb = card.get("thumbnail") if isinstance(card.get("thumbnail"), Mapping) else None
    return {
        "id": f"{blockid}{blocks.LINKCARDMARK}{index}",
        "layout": "largeimage",
        "title": str(card.get("title") or ""),
        "domain": str(card.get("domain") or hostof(url)),
        "link": url,
        "description": str(card.get("description") or ""),
        "align": "left",
        "@ctype": "oglink",
        "thumbnail": {"src": str(thumb.get("src") or ""), "@ctype": "thumbnail"}
        if thumb and thumb.get("src")
        else None,
    }


def textwithlinks(
    component: dict[str, Any],
    blockid: str,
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
            out.append(maketextblock(component, blockid, len(out), current))
            current = []
            out.append(linkimage(blockid, index, image))
        if item.get("note"):
            current.append(blocks.blankparagraph(blockid, index))
            for step, line in enumerate(item.get("note") or []):
                current.append(
                    aligned(
                        blocks.noteparagraph(blockid, index, step, str(line), accent, marks),
                        align,
                    )
                )
        if card:
            out.append(maketextblock(component, blockid, len(out), current))
            current = []
            out.append(linkcard(blockid, index, str(item["url"]).strip(), item.get("card") or {}))
            continue
        box = item.get("box") if item.get("display") == "box" else None
        if isinstance(box, Mapping) and box.get("lines"):
            out.append(maketextblock(component, blockid, len(out), current))
            current = []
            out.append(
                tables.box(
                    f"{blockid}{blocks.LINKBOXMARK}{index}",
                    str(box.get("title") or ""),
                    [
                        {"text": str(line.get("text") if isinstance(line, Mapping) else line),
                         "url": str((line or {}).get("url") or "") if isinstance(line, Mapping) else ""}
                        for line in box["lines"]
                    ],
                )
            )
            continue
        current.append(blocks.blankparagraph(blockid, index, "n" if item.get("note") else ""))
        current.append(
            aligned(
                blocks.linkparagraph(blockid, index, str(item["text"]).strip(), str(item["url"]).strip(), accent),
                align,
            )
        )

    if current or not out:
        out.append(maketextblock(component, blockid, len(out), current))
    return out


def placeinlinelinks(
    textids: list[str],
    links: list[Mapping[str, Any]],
    *,
    headskip: int = HEADSKIP,
) -> dict[str, list[Mapping[str, Any]]]:
    """링크들을 어느 텍스트 칸에 붙일지 정한다.

    * ``at`` 이 있으면 그 자리 — ``first``·``head``·``middle``·``tail``
      (``middle`` 은 ``textIndex`` 로 AI 가 고른 칸을 따를 수 있다).
    * ``at`` 이 없으면 예전 규칙 — 앞의 둘은 첫 칸, 나머지는 끝 칸.
    """
    if not textids or not links:
        return {}
    spots: dict[str, list[Mapping[str, Any]]] = {}

    places = ("first", "head", "middle", "tail")
    if any(str(link.get("at")) in places for link in links):
        middle = len(textids) // 2
        where = {
            "first": 0,
            "head": headindex(len(textids), headskip),
            "middle": middle,
            "tail": len(textids) - 1,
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
            if at == "middle" and isinstance(chosen, int) and floor <= chosen < len(textids):
                index = chosen
            elif at in where:
                index = where[at]
            else:
                index = 0 if auto < 2 else len(textids) - 1
                auto += 1
            spots.setdefault(textids[index], []).append(link)
        return spots

    if all(link.get("at") for link in links):
        middle = len(textids) // 2
        where = {
            "head": headindex(len(textids), headskip),
            "middle": middle,
            "tail": len(textids) - 1,
        }
        for link in links:
            blockid = textids[where.get(str(link.get("at")), 0)]
            spots.setdefault(blockid, []).append(link)
        return spots

    head, tail = links[:2], links[2:]
    if head:
        spots.setdefault(textids[0], []).extend(head)
    if tail:
        spots.setdefault(textids[-1], []).extend(tail)
    return spots


def withrepresentimage(document: dict[str, Any], imageid: str | None = None) -> dict[str, Any]:
    """대표 이미지를 정한다.

    썸네일 문구를 얹은 이미지가 있으면 그것이 **무조건** 대표다.
    링크 줄에 딸린 고정 사진은 후보에서 뺀다.

    제목 배경(커버)은 만들지 않는다 — 네이버가 제목 컴포넌트에 숨은 사진
    (``se-title-cover-exception-image``)을 심고, 블라이가 그것을 '히든'으로 센다
    (2026-12-17 실측). 그래서 예전에 배경으로 쓰던 '그 다음 이미지'도 본문 사진으로만 둔다.
    """
    componentsin = document.get("components") or []
    images = [
        component
        for component in componentsin
        if component.get("@ctype") == "image"
        and blocks.LINKIMAGEMARK not in str(component.get("id") or "")
        and not component.get("hiddenImage")
    ]

    baked = next((item for item in images if item.get("overlay")), None)
    if baked is not None:
        target = baked
    elif imageid:
        target = next((item for item in images if item.get("id") == imageid), None)
    else:
        target = next((item for item in images if item.get("represent")), None) or (images[0] if images else None)

    if not target:
        return {
            **document,
            "components": [
                {**component, "background": None}
                if component.get("@ctype") == "documentTitle" and component.get("background")
                else component
                for component in componentsin
            ],
        }

    targetid = target.get("id")

    components = []
    for component in componentsin:
        if component.get("@ctype") == "image":
            component = {**component, "represent": component.get("id") == targetid}
        elif component.get("@ctype") == "documentTitle" and component.get("background"):
            component = {**component, "background": None}
        components.append(component)

    return {**document, "components": components}
