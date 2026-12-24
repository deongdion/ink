from __future__ import annotations

import pytest

from components.content import blocks


@pytest.mark.parametrize("slot", blocks.SLOTS)
def testshape(slot: str) -> None:
    block = blocks.make(slot, "SE-x-1")
    assert block["id"] == "SE-x-1"
    assert "@ctype" in block


def testcomponent() -> None:
    for slot in ("text", "hashtags", "newline"):
        assert blocks.make(slot, "SE-1")["@ctype"] == "text"


def testinformation() -> None:
    block = blocks.make("quote", "SE-q", "defaultcenter")
    assert block["@ctype"] == "quotation"
    assert block["layout"] == "default"
    assert block["align"] == "center"
    assert block["value"][0]["style"] == {"align": "center"}


def testcontact() -> None:
    block = blocks.make("quote", "SE-q", "quotationline")
    assert block["layout"] == "quotationline"
    assert block["align"] == "left"
    assert "style" not in block["value"][0]


def testlayout() -> None:
    block = blocks.make("line", "SE-l", "line2")
    assert block["@ctype"] == "horizontalLine"
    assert block["layout"] == "line2"
    assert block["align"] == "center"


def testbusiness() -> None:
    assert blocks.make("nope", "SE-1")["@ctype"] == "text"


def testonline() -> None:
    assert blocks.parse("line(line5)") == ("line", "line5")
    assert blocks.parse("text(head)") == ("text", "head")
    assert blocks.parse("image") == ("image", None)
    assert blocks.parse("map(12345)") == ("map", "12345")


def testalign() -> None:
    assert blocks.split("defaultcenter") == ("default", "center")
    assert blocks.split("quotationline") == ("quotationline", None)


def testsized() -> None:
    assert blocks.sticker("cafe_004", 3) == "https://storep-phinf.pstatic.net/cafe_004/original_3.png"
    assert blocks.sticker("cafe_004", 3, sized=True).endswith("original_3.png?type=p100_100")
    assert blocks.sticker("cafe_001", 2).endswith(".gif")


def testnumbering() -> None:
    style = {"head": "fs19", "heavy": "1", "justify": "center", "number": "1"}
    shape = blocks.head(style)
    assert shape == {"style": {"fontSizeCode": "fs19", "bold": True, "align": "center"}, "number": True}

    parts = blocks.lead("1. 소제목\n본문 첫 줄\n본문 둘째 줄", shape["style"], 2)
    assert parts[0]["text"] == "2. 소제목"
    assert parts[0]["style"]["fontSizeCode"] == "fs19"
    assert "".join(part["text"] for part in parts[1:]) == "\n본문 첫 줄\n본문 둘째 줄"


def teststyle() -> None:
    shape = blocks.section({"section": "fs34", "bold": "1"})
    assert shape["style"] == {"fontSizeCode": "fs34", "bold": True}
    assert shape["number"] is False


def testservices() -> None:
    assert blocks.accent({"size": "fs15"}) == "fs19"
    assert blocks.accent({"size": "fs19"}) == "fs24"
    assert blocks.accent({}) == "fs19"


def testline() -> None:
    lines = blocks.parts("SE-t", [{"text": "가\n나", "style": {"bold": True, "color": "#111"}}])
    assert [p["nodes"][0]["value"] for p in lines] == ["가", "나"]
    assert lines[0]["nodes"][0]["style"] == {"bold": True, "color": "#111"}


def testblank() -> None:
    lines = blocks.parts("SE-t", "가\n\n나")
    assert len(lines) == 3
    assert lines[1]["nodes"][0]["value"] == ""


def testmark() -> None:
    segments = blocks.notes("==형광펜== 그리고 **강조**")
    assert segments[0] == ("형광펜", {"backgroundColor": "#FEF3C7", "bold": True})
    assert segments[1][0] == " 그리고 "
    assert segments[2][1]["color"] == "#2563EB"


def testhighlight() -> None:
    segments = blocks.notes("==형광펜==", marks=(("==", {"backgroundColor": "#dcebfd"}),))
    assert segments[0][1] == {"backgroundColor": "#dcebfd"}


def testparagraph() -> None:
    paragraph = blocks.anchor("SE-t", 1, "열기", "https://example.com")
    node = paragraph["nodes"][0]
    assert node["link"] == {"url": "https://example.com", "@ctype": "urlLink"}
    assert node["style"]["fontSizeCode"] == "fs19"


def testsome() -> None:
    pieces = blocks.dummy("SE-dummy-1", "photo")
    assert len(pieces) == blocks.PIECES
    assert {piece["dummyGroup"] for piece in pieces} == {"SE-dummy-1"}
    assert pieces[0]["id"] == "SE-dummy-1-1"


def testmap() -> None:
    block = blocks.map(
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


def testblock() -> None:
    title = blocks.title("SE-title-1", "제목")
    assert title["@ctype"] == "documentTitle"
    assert title["title"][0]["nodes"][0]["value"] == "제목"
