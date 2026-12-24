from __future__ import annotations

from components.content import blocks
from components.content.fill import (
    applycontent,
    documentfromtemplate,
    fill,
    headindex,
    placeinlinelinks,
    withrepresentimage,
)
from components.content.theme import Theme


def textsof(component: dict) -> str:
    return " ".join(
        "".join(str(node.get("value") or "") for node in paragraph.get("nodes") or [])
        for paragraph in component.get("value") or []
    )


def testdocumentfromtemplatetitleandslots() -> None:
    layout = documentfromtemplate("simple", theme=Theme.default())
    types = [component["@ctype"] for component in layout.document["components"]]
    assert types[0] == "documentTitle"
    assert types[1:] == ["text", "image", "text", "text"]
    assert set(layout.slotbyid.values()) == {"text", "image", "hashtags"}


def testimageslotsfitting() -> None:
    layout = documentfromtemplate("review", imageslots=4, theme=Theme.default())
    images = [component for component in layout.document["components"] if component["@ctype"] == "image"]
    assert len(images) == 4


def testheadslotmarked() -> None:
    layout = documentfromtemplate("review", theme=Theme.default())
    assert "text(head)" in layout.slotbyid.values()
    assert "text(section)" in layout.slotbyid.values()


def testfillsimple() -> None:
    result = fill(
        "simple",
        {"title": "제목", "texts": ["첫 문단", "둘째 문단"], "hashtags": ["태그"]},
        theme=Theme.default(),
    )
    components = result.document["components"]
    assert components[0]["title"][0]["nodes"][0]["value"] == "제목"
    assert textsof(components[1]) == "첫 문단"
    assert textsof(components[3]) == "둘째 문단"
    assert textsof(components[4]) == "#태그"


def testfillheadwithnumbering() -> None:
    content = {
        "title": "제목",
        "texts": ["1. 소제목\n본문", "본문2", "본문3", "본문4", "본문5", "본문6", "본문7"],
        "textStyle": {"headingNumber": "1"},
    }
    result = fill("review", content, theme=Theme.default())
    firsttext = next(c for c in result.document["components"] if c["@ctype"] == "text")
    assert firsttext["value"][0]["nodes"][0]["value"] == "1. 소제목"
    assert firsttext["value"][0]["nodes"][0]["style"]["fontSizeCode"] == "fs19"


def testmarkdowntablebecomestableblock() -> None:
    content = {
        "title": "제목",
        "texts": [
            "앞\n\n| 항목 | 값 |\n| --- | --- |\n| 무게 | 1kg |\n| 가격 | 1000원 |\n\n뒤",
            "둘째",
        ],
    }
    result = fill("simple", content, theme=Theme.default())
    types = [component["@ctype"] for component in result.document["components"]]
    assert "table" in types
    table = next(component for component in result.document["components"] if component["@ctype"] == "table")
    assert table["rows"][1]["cells"][0]["value"][0]["nodes"][0]["value"] == "무게"


def testtableskeyfillstableslot() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나", "다", "라", "마", "바", "사"],
        "tables": [[["항목", "값"], ["무게", "1kg"]]],
    }
    result = fill("review", content, theme=Theme.default())
    table = next(component for component in result.document["components"] if component["@ctype"] == "table")
    assert table["rows"][1]["cells"][1]["value"][0]["nodes"][0]["value"] == "1kg"


def testquotelayoutfromcontent() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나", "다", "라", "마", "바", "사"],
        "quotes": [{"text": "한 줄", "style": "quotationline"}],
    }
    result = fill("review", content, theme=Theme.default())
    quote = next(component for component in result.document["components"] if component["@ctype"] == "quotation")
    assert quote["layout"] == "quotationline"
    assert textsof(quote) == "한 줄"


def testinlinelinksattail() -> None:
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸", "셋째 칸"],
        "inlineLinks": [{"text": "예약하기", "url": "https://example.com", "at": "tail"}],
    }
    result = fill("simple", content, theme=Theme.default())
    texts = [
        component
        for component in result.document["components"]
        if component["@ctype"] == "text"
        and result.slotbyid.get(component["id"]) in ("text", blocks.HEADTEXT, blocks.SECTIONTEXT)
    ]
    last = texts[-1]
    assert any(
        node.get("link", {}).get("url") == "https://example.com"
        for paragraph in last["value"]
        for node in paragraph.get("nodes") or []
    )
    assert "예약하기" in textsof(last)


def testinlinelinksatfirst() -> None:
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "inlineLinks": [{"text": "열기", "url": "https://example.com", "at": "first"}],
    }
    result = fill("simple", content, theme=Theme.default())
    first = next(component for component in result.document["components"] if component["@ctype"] == "text")
    assert "열기" in textsof(first)


def testinlinelinkwithimagesplitsblock() -> None:
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "inlineLinks": [
            {
                "text": "쿠폰 보기",
                "url": "https://example.com",
                "at": "first",
                "image": {"url": "https://example.com/coupon.png", "width": 300, "height": 400},
            }
        ],
    }
    result = fill("simple", content, theme=Theme.default())
    ids = [component["id"] for component in result.document["components"]]
    assert any(blocks.LINKIMAGEMARK in blockid for blockid in ids)
    assert any(blocks.LINKTEXTMARK in blockid for blockid in ids)


def testhashtagsanywhere() -> None:
    content = {"title": "제목", "texts": ["본문"], "hashtags": ["하나", "둘"], "hashtagsAnywhere": True}
    result = fill("simple", content, theme=Theme.default())
    last = result.document["components"][-1]
    assert last["id"] == blocks.HASHTAGTAILID
    assert textsof(last) == "#하나 #둘"
    # 템플릿의 해시태그 칸은 빠진다
    assert sum(1 for component in result.document["components"] if component["id"].startswith("SE-hashtags")) == 1


def testimagesandrepresent() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    result = fill("simple", content, theme=Theme.default())
    image = next(component for component in result.document["components"] if component["@ctype"] == "image")
    assert image["src"] == "https://example.com/a.png"
    assert image["represent"] is True
    assert result.samplesbyid[image["id"]] == ["https://example.com/a.png"]


def testhookaddsoverlayandforcesrepresent() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
        "hook": "썸네일 문구",
    }
    result = fill("simple", content, theme=Theme.default())
    image = next(component for component in result.document["components"] if component["@ctype"] == "image")
    assert image["overlay"]["text"] == "썸네일 문구"
    assert image["overlay"]["align"] == "center"


def testhiddenimagekeptashidden() -> None:
    layout = documentfromtemplate("simple", theme=Theme.default())
    # hidden 슬롯을 직접 넣어 채운다
    document, slotbyid, unused = applycontent(
        {
            **layout.document,
            "components": [
                *layout.document["components"][:-1],
                blocks.createblock("hidden", "SE-hidden9"),
            ],
        },
        {**layout.slotbyid, "SE-hidden9": "hidden"},
        {
            "hiddenImages": [{"src": "https://blogfiles.pstatic.net/x.png?type=w1", "width": 800, "height": 600}],
            "texts": ["가", "나"],
        },
        theme=Theme.default(),
    )
    hidden = next(component for component in document["components"] if component.get("hiddenImage"))
    assert hidden["hiddenImage"] is True
    assert hidden["src"].startswith("https://blogfiles.pstatic.net/")


def testmapplace() -> None:
    layout = documentfromtemplate("place", theme=Theme.default())
    result = fill(
        "place",
        {
            "title": "장소",
            "texts": ["가", "나", "다"],
            "places": {
                "12345": {
                    "placeId": "12345",
                    "name": "가게",
                    "address": "서울",
                    "latlng": {"latitude": 37.5, "longitude": 127.0},
                }
            },
        },
        theme=Theme.default(),
    )
    maps = [component for component in result.document["components"] if component["@ctype"] == "placesMap"]
    assert maps and maps[0]["places"][0]["placeId"] == "12345"


def testmapwithoutplaceisremoved() -> None:
    result = fill("place", {"title": "장소", "texts": ["가", "나", "다"]}, theme=Theme.default())
    assert not [component for component in result.document["components"] if component["@ctype"] == "placesMap"]
    assert any(item["slot"] == "map" for item in result.unfilled)


def testunfilledreport() -> None:
    result = fill("simple", {"title": "제목", "texts": ["하나"]}, theme=Theme.default())
    assert [item["slot"] for item in result.unfilled] == ["image", "text"]
    assert result.complete is False


def testcustompresetgroupisrebuiltwithcontent() -> None:
    from components.content.registry import defaultregistry

    result = fill(
        ["text", "cta", "hashtags"],
        {"title": "제목", "texts": ["본문"], "url": "https://example.com", "text": "확인하세요"},
        theme=Theme.default(),
        registry=defaultregistry(),
    )
    links = [component for component in result.document["components"] if component["@ctype"] == "oglink"]
    assert links and links[0]["link"] == "https://example.com"
    text = next(component for component in result.document["components"] if component["@ctype"] == "text")
    assert textsof(text) == "본문"


def testthemeappliedbydefault() -> None:
    result = fill("simple", {"title": "제목", "texts": ["본문", "둘"]}, theme=Theme.default())
    body = result.document["components"][1]["value"][0]["nodes"][0]
    assert body["style"]["color"] == Theme.default().textcolor
    assert body["style"]["fontFamily"] == Theme.default().fontfamily

    raw = fill("simple", {"title": "제목", "texts": ["본문", "둘"]}, theme=Theme.default(), applytheme=False)
    node = raw.document["components"][1]["value"][0]["nodes"][0]
    assert "style" not in node


def testwithrepresentimagenotitlecover() -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")], "background": None},
            {"@ctype": "image", "id": "a", "src": "a.png"},
            {"@ctype": "image", "id": "b", "src": "b.png"},
        ]
    }
    out = withrepresentimage(document)
    assert out["components"][1]["represent"] is True
    # 제목 배경은 만들지 않는다 — 숨은 이미지(히든)가 생긴다
    assert out["components"][0]["background"] is None


def testwithrepresentimagenoimagesclearsbanner() -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")], "background": {"image": {"src": "x"}}},
        ]
    }
    assert withrepresentimage(document)["components"][0]["background"] is None


def testplaceinlinelinksmiddlefloor() -> None:
    spots = placeinlinelinks(
        ["a", "b", "c", "d"],
        [
            {"text": "상단", "url": "u1", "at": "head"},
            {"text": "가운데", "url": "u2", "at": "middle", "textIndex": 0},
        ],
    )
    assert any(link["text"] == "상단" for links in spots.values() for link in links)
    assert any(link["text"] == "가운데" for links in spots.values() for link in links)


def testheadindex() -> None:
    assert headindex(1) == 0
    assert headindex(6) == 1
    assert headindex(2) == 0
