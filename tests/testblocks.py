from __future__ import annotations

import pytest

from components.content import blocks


@pytest.mark.parametrize("slot", blocks.SLOTS)
def testeveryslothasshape(slot: str) -> None:
    block = blocks.createblock(slot, "SE-x-1")
    assert block["id"] == "SE-x-1"
    assert "@ctype" in block


def testtextlikeslotsaretextcomponents() -> None:
    for slot in ("text", "hashtags", "newline"):
        assert blocks.createblock(slot, "SE-1")["@ctype"] == "text"


def testquotelayoutandalignsuffix() -> None:
    block = blocks.createblock("quote", "SE-q", "defaultcenter")
    assert block["@ctype"] == "quotation"
    assert block["layout"] == "default"
    assert block["align"] == "center"
    assert block["value"][0]["style"] == {"align": "center"}


def testquotewithoutsuffixkeepsdefaultleft() -> None:
    block = blocks.createblock("quote", "SE-q", "quotationline")
    assert block["layout"] == "quotationline"
    assert block["align"] == "left"
    assert "style" not in block["value"][0]


def testlinelayout() -> None:
    block = blocks.createblock("line", "SE-l", "line2")
    assert block["@ctype"] == "horizontalLine"
    assert block["layout"] == "line2"
    assert block["align"] == "center"


def testunknownslotfallsbacktotext() -> None:
    assert blocks.createblock("nope", "SE-1")["@ctype"] == "text"


def testparseslot() -> None:
    assert blocks.parseslot("line(line5)") == ("line", "line5")
    assert blocks.parseslot("text(head)") == ("text", "head")
    assert blocks.parseslot("image") == ("image", None)
    assert blocks.parseslot("map(12345)") == ("map", "12345")


def testsplitalign() -> None:
    assert blocks.splitalign("defaultcenter") == ("default", "center")
    assert blocks.splitalign("quotationline") == ("quotationline", None)


def teststickerurlhastypeonlywhensized() -> None:
    assert blocks.stickerurl("cafe_004", 3) == "https://storep-phinf.pstatic.net/cafe_004/original_3.png"
    assert blocks.stickerurl("cafe_004", 3, sized=True).endswith("original_3.png?type=p100_100")
    assert blocks.stickerurl("cafe_001", 2).endswith(".gif")


def testheadstyleandnumbering() -> None:
    style = {"headingSize": "fs19", "headingBold": "1", "headingAlign": "center", "headingNumber": "1"}
    shape = blocks.headstyle(style)
    assert shape == {"style": {"fontSizeCode": "fs19", "bold": True, "align": "center"}, "number": True}

    parts = blocks.withhead("1. 소제목\n본문 첫 줄\n본문 둘째 줄", shape["style"], 2)
    assert parts[0]["text"] == "2. 소제목"
    assert parts[0]["style"]["fontSizeCode"] == "fs19"
    assert "".join(part["text"] for part in parts[1:]) == "\n본문 첫 줄\n본문 둘째 줄"


def testsectionstyle() -> None:
    shape = blocks.sectionstyle({"sectionSize": "fs34", "sectionBold": "1"})
    assert shape["style"] == {"fontSizeCode": "fs34", "bold": True}
    assert shape["number"] is False


def testaccentsizeisonestepabovebody() -> None:
    assert blocks.accentsize({"fontSize": "fs15"}) == "fs19"
    assert blocks.accentsize({"fontSize": "fs19"}) == "fs24"
    assert blocks.accentsize({}) == "fs19"


def testparagraphsfrompartssplitslines() -> None:
    paragraphs = blocks.paragraphsfromparts("SE-t", [{"text": "가\n나", "style": {"bold": True, "color": "#111"}}])
    assert [p["nodes"][0]["value"] for p in paragraphs] == ["가", "나"]
    assert paragraphs[0]["nodes"][0]["style"] == {"bold": True, "color": "#111"}


def testparagraphsfrompartskeepsblankline() -> None:
    paragraphs = blocks.paragraphsfromparts("SE-t", "가\n\n나")
    assert len(paragraphs) == 3
    assert paragraphs[1]["nodes"][0]["value"] == ""


def testnotemarks() -> None:
    segments = blocks.notesegments("==형광펜== 그리고 **강조**")
    assert segments[0] == ("형광펜", {"backgroundColor": "#FEF3C7", "bold": True})
    assert segments[1][0] == " 그리고 "
    assert segments[2][1]["color"] == "#2563EB"


def testcustomnotemarkschangehighlight() -> None:
    segments = blocks.notesegments("==형광펜==", marks=(("==", {"backgroundColor": "#dcebfd"}),))
    assert segments[0][1] == {"backgroundColor": "#dcebfd"}


def testlinkparagraphshape() -> None:
    paragraph = blocks.linkparagraph("SE-t", 1, "열기", "https://example.com")
    node = paragraph["nodes"][0]
    assert node["link"] == {"url": "https://example.com", "@ctype": "urlLink"}
    assert node["style"]["fontSizeCode"] == "fs19"


def testdummyblockssharegroup() -> None:
    pieces = blocks.dummyblocks("SE-dummy-1", "photo")
    assert len(pieces) == blocks.DUMMYPIECES
    assert {piece["dummyGroup"] for piece in pieces} == {"SE-dummy-1"}
    assert pieces[0]["id"] == "SE-dummy-1-1"


def testmapcomponent() -> None:
    block = blocks.mapcomponent(
        "SE-map",
        {
            "placeId": 123,
            "name": "가게",
            "address": "서울",
            "latlng": {"latitude": 37.5, "longitude": 127.0},
            "tel": "02-000-0000",
        },
    )
    assert block["@ctype"] == "placesMap"
    assert block["places"][0]["placeId"] == "123"
    assert block["places"][0]["latlng"]["latitude"] == 37.5


def testtitleblock() -> None:
    title = blocks.titleblock("SE-title-1", "제목")
    assert title["@ctype"] == "documentTitle"
    assert title["title"][0]["nodes"][0]["value"] == "제목"
