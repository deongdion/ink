"""블럭 컴포넌트 — 스마트에디터 ONE(SE) 문서 모델 그대로.

네이버 편집기가 저장·발행하는 문서는 블럭(component) 목록이다. 블럭은
``@ctype`` 으로 종류를 밝히고, 종류마다 필요한 열쇠가 정해져 있다. 여기 있는
것은 네이버 스마트에디터 ONE 을 실측해 맞춰 둔 모양을
그대로 옮긴 것이다 — 손으로 만든 글과 자동으로 만든 글이 편집기에서 똑같이
잡히려면 이 모양이어야 한다.

블럭 종류::

    title(documentTitle)  text / head(text(head))  quote(quotation)
    image  hidden(hiddenImage)  dummy(5조각 콜라주)  sticker
    line(horizontalLine)  table  link(oglink)  map(placesMap)
    hashtags  newline

새 블럭을 만들려면 :mod:`components.registry` 에 등록한다. 이 모듈은
기본 블럭의 골격만 만든다.
"""

from __future__ import annotations

import re
from typing import Any

from . import tables

#: 블럭 목록의 슬롯 키 — 템플릿 문자열에서 쓰는 이름
SLOTS = (
    "text",
    "image",
    "sticker",
    "quote",
    "line",
    "link",
    "table",
    "hashtags",
    "newline",
    "hidden",
    "dummy",
    "map",
)

#: AI 가 그리지 않는 사진 자리.
#:   hidden: 사람이 넣은 **네이버 사진 주소** — 올리지 않고 주소를 그대로 가리킨다.
#:   dummy:  사진 한 장을 세로 5조각 내 조각마다 필터를 걸어 콜라주로 붙인다.
FIXEDIMAGESLOTS = ("hidden", "dummy")
#: 사람이 채우지 않는 칸 전부 — 고정 사진 + 지도(장소는 템플릿에 고정)
NONMODELSLOTS = (*FIXEDIMAGESLOTS, "map")
DUMMYSIZE = 500
DUMMYPIECES = 5

#: 본문 칸 첫 줄을 소제목으로 — 뼈대에서 ``text(head)``.
HEADPIN = "head"
HEADTEXT = f"text({HEADPIN})"
#: 본문 칸 첫 줄을 큰 섹션 제목으로 — 뼈대에서 ``text(section)``.
#: (테마의 ``titlesize`` 자리 — 소제목(``headsize``)보다 한 단계 위)
SECTIONPIN = "section"
SECTIONTEXT = f"text({SECTIONPIN})"
#: 첫 줄에 모양을 입히는 칸들
STYLEDLINEPINS = (HEADPIN, SECTIONPIN)

#: 인용구 모양 뒤에 붙이는 정렬 — ``quote(defaultcenter)``.
ALIGNSUFFIXES: tuple[str, ...] = ("center", "right", "left")

#: 글자 크기 코드 — SE 가 받는 값
HEADSIZES = ("fs11", "fs13", "fs15", "fs16", "fs19", "fs24", "fs28", "fs30", "fs34", "fs38")

#: 썸네일 문구를 처음 붙일 때의 값. 편집기가 굽는 규칙(thumbnail.ts)과 같다.
DEFAULTOVERLAY: dict[str, Any] = {
    "align": "center",
    "position": "middle",
    "gradientPosition": "bottom",
    "gradient": 1,
    "gradientSize": 1,
    "gradientSoftness": 0,
}

#: 링크 글자에 얹는 모양 — 본문보다 크게, 기울여서. 색·밑줄은 뷰어가 ``!important`` 로 덮는다.
INLINELINKSTYLE: dict[str, Any] = {"fontSizeCode": "fs19", "italic": True}
ACCENTFLOOR = "fs19"

#: 쿠폰·안내 문구에 직접 적는 강조 표시 — ``++큰제목++`` · ``==형광펜==`` · ``**강조**``
NOTEMARKS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("++", {"fontSizeCode": "fs19", "color": "#DC2626", "bold": True}),
    ("==", {"backgroundColor": "#FEF3C7", "bold": True}),
    ("**", {"color": "#2563EB", "bold": True}),
)
NOTEMARK = re.compile(r"(\+\+[^+]+\+\+|==[^=]+==|\*\*[^*]+\*\*)")

#: 이 블럭이 들어 있는 컴포넌트 id 에 박아 두는 표시들.
LINKIMAGEMARK = "-lkimg"
LINKTEXTMARK = "-lktxt"
LINKCARDMARK = "-lkcard"
LINKBOXMARK = "-lkbox"
HASHTAGTAILID = "SE-hashtagstail"

# 글자 노드에 실리는 스타일 열쇠 — 여기 없는 키는 글자에 실리지 않는다.
# (``align`` 은 글자가 아니라 문단에 단다.)
STYLEKEYS = ("fontSizeCode", "bold", "italic", "underline", "strikeThrough", "color", "backgroundColor")

SLOT = re.compile(r"^([a-z][a-z0-9]*)(?:\(([^()]*)\))?$")

ANIMATEDSTICKERPACKS = frozenset({"motion3d_02", "cafe_001", "cafe_002"})
STICKERHOST = "https://storep-phinf.pstatic.net"


# ---------------------------------------------------------------------------
# 작은 조각들
# ---------------------------------------------------------------------------


def paragraph(blockid: str, value: str, align: str | None = None, suffix: str = "") -> dict[str, Any]:
    """글자 하나짜리 문단. ``align`` 은 문단에 단다 — 네이버가 정렬을 문단에 받는다."""
    out: dict[str, Any] = {
        "id": f"{blockid}-p{suffix}",
        "@ctype": "paragraph",
        "nodes": [{"id": f"{blockid}-n{suffix}", "value": value, "@ctype": "textNode"}],
    }
    if align:
        out["style"] = {"align": align}
    return out


def parseslot(slot: str) -> tuple[str, str | None]:
    """템플릿 슬롯 문법 — ``"line(line5)"`` → ``("line", "line5")``."""
    match = SLOT.match(str(slot).strip())
    if not match:
        return "text", None
    return match.group(1), match.group(2)


def splitalign(style: str | None) -> tuple[str | None, str | None]:
    """``"defaultcenter"`` → ``("default", "center")``. 접미사가 없으면 ``(style, None)``."""
    for suffix in ALIGNSUFFIXES:
        if style and style.endswith(suffix):
            return style[: -len(suffix)] or None, suffix
    return style, None


def stickerurl(pack: str, seq: int, *, sized: bool = False, animated: bool | None = None) -> str:
    """스티커 원본 주소.

    ``sized=True`` 면 ``?type=p100_100`` 을 붙인다 — 우리가 그림을 **받아올** 때
    필요한 꼴이다. 편집기 문서에 싣는 주소에는 붙이지 않는다(편집기가 스스로
    ``?type=…`` 을 이어 붙여 이중 쿼리가 되면 404).
    """
    if animated is None:
        animated = pack in ANIMATEDSTICKERPACKS
    ext = "gif" if animated else "png"
    url = f"{STICKERHOST}/{pack}/original_{int(seq)}.{ext}"
    return f"{url}?type=p100_100" if sized else url


def isanimatedsticker(pack: str) -> bool:
    return pack in ANIMATEDSTICKERPACKS


def paragraphalign(component: dict[str, Any]) -> str | None:
    """인용구 뼈대의 첫 문단에 적힌 정렬 — 칸이 정렬을 명시하지 않았으면 ``None``."""
    paragraphs = component.get("value") or [{}]
    first = paragraphs[0] if isinstance(paragraphs[0], dict) else {}
    return (first.get("style") or {}).get("align")


def headstyle(textstyle: Any) -> dict[str, Any]:
    """템플릿 ``textStyle`` 의 heading* 값 → 소제목 모양."""
    textstyle = textstyle if isinstance(textstyle, dict) else {}
    style: dict[str, Any] = {}
    if textstyle.get("headingSize") in HEADSIZES:
        style["fontSizeCode"] = textstyle["headingSize"]
    if str(textstyle.get("headingBold") or "") in ("1", "true"):
        style["bold"] = True
    if textstyle.get("headingAlign") in ("center", "right"):
        style["align"] = textstyle["headingAlign"]
    return {"style": style, "number": str(textstyle.get("headingNumber") or "") in ("1", "true")}


HEADNUMBER = re.compile(r"^\s*(?:\[\d+\]|\d+\s*[.)]|\d+번)\s*")


def sectionstyle(textstyle: Any) -> dict[str, Any]:
    """템플릿 ``textStyle`` 의 section* 값 → 큰 섹션 제목 모양."""
    textstyle = textstyle if isinstance(textstyle, dict) else {}
    style: dict[str, Any] = {}
    if textstyle.get("sectionSize") in HEADSIZES:
        style["fontSizeCode"] = textstyle["sectionSize"]
    if str(textstyle.get("sectionBold") or "") in ("1", "true"):
        style["bold"] = True
    if textstyle.get("sectionAlign") in ("center", "right"):
        style["align"] = textstyle["sectionAlign"]
    return {"style": style, "number": False}


def withhead(parts: Any, style: dict[str, Any], number: int | None = None) -> list[dict[str, Any]]:
    """본문 칸 내용 → 첫 줄(소제목)에 템플릿 모양을 입힌 조각들.

    ``number`` 를 주면 모델이 단 번호를 떼고 그 번호를 단다.
    """
    segs = [{"text": parts}] if isinstance(parts, str) else [
        dict(p) for p in parts or [] if isinstance(p, dict)
    ]
    full = "".join(str(s.get("text") or "") for s in segs)
    lead = len(full) - len(full.lstrip())
    end = full.find("\n", lead)
    end = len(full) if end < 0 else end
    line = full[lead:end].strip()
    if not line:
        return segs
    if number is not None:
        line = f"{number}. {HEADNUMBER.sub('', line).strip()}"
    rest: list[dict[str, Any]] = []
    at = 0
    for s in segs:
        text = str(s.get("text") or "")
        if at + len(text) > end:
            rest.append({**s, "text": text[max(end - at, 0):]})
        at += len(text)
    return [{"text": line, "style": dict(style)}, *rest]


def accentsize(textstyle: Any) -> str:
    """템플릿 본문 크기 → 링크 줄·훅 크기(본문보다 한 단계 크게, ``fs19`` 아래로는 안 내린다)."""
    body = (textstyle or {}).get("fontSize") if isinstance(textstyle, dict) else None
    sizes = list(HEADSIZES)
    at = sizes.index(body) if body in sizes else sizes.index("fs15")
    above = sizes[min(at + 1, len(sizes) - 1)]
    return max(above, ACCENTFLOOR, key=sizes.index)


def notesegments(
    text: str,
    size: str = ACCENTFLOOR,
    marks: tuple[tuple[str, dict[str, Any]], ...] | None = None,
) -> list[tuple[str, dict[str, Any] | None]]:
    """문구 한 줄 → ``[(글자, 모양)]`` 조각들. 표시가 없으면 조각 하나.

    ``marks`` 로 강조 표시의 색을 바꿀 수 있다(테마의 형광펜 색).
    """
    segments: list[tuple[str, dict[str, Any] | None]] = []
    for piece in NOTEMARK.split(text):
        if not piece:
            continue
        for mark, style in marks or NOTEMARKS:
            if piece.startswith(mark) and piece.endswith(mark) and len(piece) > len(mark) * 2:
                shape = dict(style)
                if "fontSizeCode" in shape:
                    shape["fontSizeCode"] = size
                segments.append((piece[len(mark):-len(mark)], shape))
                break
        else:
            segments.append((piece, None))
    return segments


def noteparagraph(
    blockid: str,
    index: int,
    step: int,
    text: str,
    size: str = ACCENTFLOOR,
    marks: tuple[tuple[str, dict[str, Any]], ...] | None = None,
) -> dict[str, Any]:
    """링크 줄 위에 까는 문구 한 줄 — ``++`` · ``==`` · ``**`` 표시만 모양을 얹는다."""
    nodeid = f"{blockid}-lk{index}-nt{step}"
    segments = notesegments(text, size, marks)
    if len(segments) <= 1 and not (segments and segments[0][1]):
        value = segments[0][0] if segments else ""
        return {
            "id": f"{nodeid}-p",
            "@ctype": "paragraph",
            "nodes": [{"id": f"{nodeid}-n", "value": value, "@ctype": "textNode"}],
        }
    nodes: list[dict[str, Any]] = []
    for order, (value, style) in enumerate(segments):
        node: dict[str, Any] = {"id": f"{nodeid}-s{order}-n", "value": value, "@ctype": "textNode"}
        if style:
            node["style"] = style
        nodes.append(node)
    return {"id": f"{nodeid}-p", "@ctype": "paragraph", "nodes": nodes}


def linkparagraph(
    blockid: str, index: int, text: str, url: str, size: str = ACCENTFLOOR
) -> dict[str, Any]:
    """글자 하나가 통째로 링크인 문단.

    네이버가 받는 형태는 글자 노드의 ``link: {url, "@ctype": "urlLink"}`` 하나뿐이다.
    문자열 link 나 ``@ctype: "textLink"`` 는 발행에서 ``parse fail`` 로 거부된다.
    """
    nodeid = f"{blockid}-lk{index}"
    return {
        "id": f"{nodeid}-p",
        "@ctype": "paragraph",
        "nodes": [
            {
                "id": f"{nodeid}-n",
                "value": text,
                "@ctype": "textNode",
                "style": {**INLINELINKSTYLE, "fontSizeCode": size},
                "link": {"url": url, "@ctype": "urlLink"},
            }
        ],
    }


def blankparagraph(blockid: str, index: int, tag: str = "") -> dict[str, Any]:
    """본문과 링크 줄 사이를 띄우는 빈 문단."""
    nodeid = f"{blockid}-lk{index}-b{tag}"
    return {
        "id": f"{nodeid}-p",
        "@ctype": "paragraph",
        "nodes": [{"id": f"{nodeid}-n", "value": "", "@ctype": "textNode"}],
    }


def aligned(component: dict[str, Any], align: str | None) -> dict[str, Any]:
    """문단에 정렬을 단다(없으면 그대로 — 본문 정렬을 따른다)."""
    if align:
        component["style"] = {**(component.get("style") or {}), "align": align}
    return component


# ---------------------------------------------------------------------------
# 글자 조각 → 문단
# ---------------------------------------------------------------------------


def paragraphsfromparts(blockid: str, value: Any) -> list[dict[str, Any]]:
    """생성 결과 한 칸 → 문단 모델 여럿.

    **줄바꿈 하나가 문단 하나다.** 네이버 문서 모델에는 문단 안의 줄이라는 것이
    없다 — 한 문단에 ``\\n`` 을 남기면 발행 결과가 보장되지 않는다.

    문자열은 한 노드. 효과를 얹은 조각 목록(list)은 노드 여럿으로 — 굵은 글씨와
    형광펜이 여기서 살아난다. 조각 하나가 줄 여럿에 걸쳐 있으면 줄마다 같은
    모양의 노드로 나뉜다.
    """
    pieces = value if isinstance(value, list) else [{"text": str(value or "")}]

    lines: list[list[dict[str, Any]]] = [[]]
    aligns: dict[int, str] = {}
    for piece in pieces:
        if not isinstance(piece, dict):
            continue
        text = piece.get("text")
        if not isinstance(text, str) or not text:
            continue
        raw = piece.get("style")
        style = {key: raw[key] for key in STYLEKEYS if key in raw} if isinstance(raw, dict) else {}
        align = raw.get("align") if isinstance(raw, dict) else None
        for index, part in enumerate(text.split("\n")):
            if index:
                lines.append([])
            if part:
                lines[-1].append({"text": part, "style": style})
                if align in ("center", "right"):
                    aligns.setdefault(len(lines) - 1, align)

    out: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        nodes: list[dict[str, Any]] = []
        for piece in line:
            node: dict[str, Any] = {
                "id": f"{blockid}-p{index}-n{len(nodes)}",
                "value": piece["text"],
                "@ctype": "textNode",
            }
            if piece["style"]:
                node["style"] = dict(piece["style"])
            nodes.append(node)
        if not nodes:
            nodes = [{"id": f"{blockid}-p{index}-n0", "value": "", "@ctype": "textNode"}]
        out.append(
            {
                "id": f"{blockid}-p{index}",
                "@ctype": "paragraph",
                "nodes": nodes,
                **({"style": {"align": aligns[index]}} if index in aligns else {}),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 블럭 골격
# ---------------------------------------------------------------------------


def mapcomponent(blockid: str, place: dict[str, Any]) -> dict[str, Any]:
    """네이버 지도 블록 — 원문 v2_map 모듈 데이터와 같은 모양(places 한 개)."""
    latlng = place.get("latlng") or {}
    return {
        "id": blockid,
        "layout": "default",
        "searchEngine": "naver",
        **({"thumbnail": {"src": place["thumbnail"], "@ctype": "thumbnail"}} if place.get("thumbnail") else {}),
        "places": [
            {
                "placeId": str(place.get("placeId") or ""),
                "name": str(place.get("name") or ""),
                "address": str(place.get("address") or ""),
                "latlng": {
                    "@ctype": "position",
                    "latitude": float(latlng.get("latitude") or place.get("latitude") or 0),
                    "longitude": float(latlng.get("longitude") or place.get("longitude") or 0),
                },
                "searchType": str(place.get("searchType") or "s"),
                "tel": str(place.get("tel") or ""),
                "bookingUrl": str(place.get("bookingUrl") or ""),
            }
        ],
        "@ctype": "placesMap",
    }


def createblock(slot: str, blockid: str, pinned: str | None = None) -> dict[str, Any]:
    """블럭 하나의 골격 — 내용은 비어 있고 기본 스타일만 확정한다."""
    if slot in ("text", "hashtags", "newline"):
        return {
            "id": blockid,
            "layout": "default",
            "@ctype": "text",
            "value": [paragraph(blockid, "")],
        }
    if slot == "image" or slot in FIXEDIMAGESLOTS:
        return {
            "id": blockid,
            "layout": "default",
            "align": "center",
            "caption": None,
            "@ctype": "image",
            "src": "",
            "width": 240,
            "height": 320,
            "fileName": "",
        }
    if slot == "sticker":
        return {
            "id": blockid,
            "layout": "default",
            "align": "center",
            "packCode": "cafe_004",
            "seq": 3,
            "@ctype": "sticker",
            "thumbnail": {
                "src": stickerurl("cafe_004", 3),
                "width": 185,
                "height": 160,
                "@ctype": "thumbnail",
            },
        }
    if slot == "table":
        return tables.blank(blockid)
    if slot == "quote":
        layout, align = splitalign(pinned)
        return {
            "id": blockid,
            "layout": layout or "quotationline",
            "source": None,
            "align": align or "left",
            "@ctype": "quotation",
            "value": [paragraph(blockid, "", align)],
        }
    if slot == "line":
        return {
            "id": blockid,
            "layout": pinned or "line5",
            "align": "center",
            "@ctype": "horizontalLine",
        }
    if slot == "map":
        return {
            "id": blockid,
            "layout": "default",
            "searchEngine": "naver",
            "places": [],
            "placeId": pinned or "",
            "@ctype": "placesMap",
        }
    if slot == "link":
        return {
            "id": blockid,
            "layout": "largeimage",
            "title": "",
            "domain": "",
            "link": "",
            "description": "",
            "align": "left",
            "@ctype": "oglink",
            "thumbnail": None,
        }
    # 모르는 슬롯은 빈 본문으로 — 자리를 잃는 것보다 낫다
    return createblock("text", blockid)


def dummyblocks(blockid: str, pinned: str | None = None, pieces: int = DUMMYPIECES) -> list[dict[str, Any]]:
    """더미 한 칸 = 사진 한 장을 세로 ``pieces`` 조각으로 — 나란히 콜라주가 되어 한 장처럼 보인다.

    ``dummyGroup`` 이 같은 조각끼리만 묶이게 한다(발행 폼의 flushImages) — 옆
    사진·옆 더미와 섞이면 한 장처럼 안 보인다.
    """
    out = []
    for piece in range(pieces):
        pieceid = f"{blockid}-{piece + 1}"
        block = createblock("dummy", pieceid)
        block["dummyGroup"] = blockid
        block["dummyPin"] = pinned or ""
        out.append(block)
    return out


def titleblock(blockid: str, text: str = "") -> dict[str, Any]:
    """제목 블럭 — 문서 맨 앞에 하나."""
    return {
        "id": blockid,
        "layout": "default",
        "align": "left",
        "subTitle": None,
        "background": None,
        "@ctype": "documentTitle",
        "title": [paragraph(blockid, text)],
    }


def textblock(blockid: str, value: Any, align: str | None = None) -> dict[str, Any]:
    """본문 블럭 — 문자열이나 조각 목록을 문단들로."""
    paragraphs = paragraphsfromparts(blockid, value)
    if align:
        for item in paragraphs:
            item["style"] = {**(item.get("style") or {}), "align": align}
    return {"id": blockid, "layout": "default", "@ctype": "text", "value": paragraphs}
