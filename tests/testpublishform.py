from __future__ import annotations

import pytest

from components.content import blocks
from components.content.publishform import (
    Upload,
    displaysize,
    hiddenimagecomponent,
    imagecomponent,
    ishiddenimage,
    linkednodes,
    paragraphs,
    placesmapcomponent,
    staticmapurl,
    stickersourceurl,
    tonaverstylekeys,
    topublishdocument,
)


def upload(url: str = "https://blogfiles.pstatic.net/a.png", width: int = 1200, height: int = 800) -> Upload:
    return Upload(url=url, path="/x", width=width, height=height, filename="a.png", filesize=1234)


def doc(*components: dict) -> dict:
    return {"components": [{"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")]}, *components]}


def testdisplaysizecapswidth() -> None:
    assert displaysize(800, 600) == (800, 600)
    assert displaysize(1536, 1024) == (936, 624)
    assert displaysize(0, 0) == (0, 0)


def testcolorbecomesfontcolor() -> None:
    assert tonaverstylekeys({"color": "#111111", "bold": True}) == {"bold": True, "fontColor": "#111111"}
    assert tonaverstylekeys({"bold": True}) == {"bold": True}
    assert tonaverstylekeys({"color": ""}) == {}


def testlinkednodesspliturl() -> None:
    nodes = linkednodes("자세히: https://example.com/a?b=1. 끝", {"bold": True})
    assert nodes[0]["value"] == "자세히: "
    assert nodes[1]["value"] == "https://example.com/a?b=1"
    assert nodes[1]["link"] == {"url": "https://example.com/a?b=1", "@ctype": "urlLink"}
    assert "".join(node["value"] for node in nodes[2:]) == ". 끝"
    assert nodes[1]["style"] == {"bold": True}


def testlinkednodeswwwgetsscheme() -> None:
    nodes = linkednodes("www.naver.com", None)
    assert nodes[0]["link"]["url"] == "https://www.naver.com"


def testparagraphsforcefontforquote() -> None:
    paragraphsin = [blocks.paragraph("SE-p", "인용", "center")]
    out = paragraphs(paragraphsin, "nanumsquare", "left", True)
    node = out[0]["nodes"][0]
    assert node["style"]["fontFamily"] == "nanumsquare"
    assert node["style"]["@ctype"] == "nodeStyle"
    assert out[0]["style"] == {"align": "center", "@ctype": "paragraphStyle"}


def testparagraphskeepexistinglinknodes() -> None:
    out = paragraphs([blocks.linkparagraph("SE-p", 0, "열기", "https://example.com")], "nanumgothic", "left")
    node = out[0]["nodes"][0]
    assert node["value"] == "열기"
    assert node["link"]["url"] == "https://example.com"


def testimagecomponentfields() -> None:
    component = imagecomponent(upload(width=1536, height=1024), represent=True, align="center")
    assert component["width"] == 936
    assert component["height"] == 624
    assert component["originalWidth"] == 1536
    assert component["represent"] is True
    assert component["align"] == "center"
    assert component["@ctype"] == "image"
    assert component["domain"] == "https://postfiles.pstatic.net"


def testhiddenimagecomponent() -> None:
    component = hiddenimagecomponent(
        {"src": "https://blogfiles.pstatic.net/x.png?type=w1", "width": 800, "height": 600}
    )
    assert component["internalResource"] is False
    assert component["origin"]["srcFrom"] == "copyUrl"
    assert component["widthPercentage"] == 0
    assert component["domain"] == "https://blogfiles.pstatic.net"
    assert ishiddenimage({"hiddenImage": True, "src": component["src"]}) is True
    assert ishiddenimage({"hiddenImage": True, "src": "https://example.com/x.png"}) is False


def teststaticmapurlencodesmarkers() -> None:
    url = staticmapurl(37.5, 127.0)
    assert url.startswith("https://simg.pstatic.net/static.map/v2/map/staticmap.bin?caller=smarteditor")
    assert "pos%3A127.0%2037.5" in url


def testplacesmapcomponent() -> None:
    component = placesmapcomponent(
        {
            "places": [
                {"placeId": "123", "name": "가게", "address": "서울", "latlng": {"latitude": 37.5, "longitude": 127.0}}
            ]
        }
    )
    assert component["places"][0]["@ctype"] == "place"
    assert component["thumbnail"]["src"].startswith("https://simg.pstatic.net/")


def testpublishdocumentbasic() -> None:
    payload = topublishdocument(
        doc(blocks.textblock("SE-a", "본문")),
        uploads={},
        signs={},
    )
    document = payload["document"]
    assert document["components"][0]["@ctype"] == "documentTitle"
    assert document["components"][1]["@ctype"] == "text"
    assert document["components"][1]["value"][0]["nodes"][0]["value"] == "본문"
    assert document["di"]["dio"][0]["dia"]["t"] == 0


def testpublishdocumentdropsunuploadedimages() -> None:
    payload = topublishdocument(
        doc({"@ctype": "image", "id": "i1", "src": "local.png", "width": 100, "height": 100}),
        uploads={},
        signs={},
    )
    assert [component["@ctype"] for component in payload["document"]["components"]] == ["documentTitle"]


def testpublishdocumentsingleimagenotitlecover() -> None:
    """대표 이미지·두 번째 이미지가 모두 본문에 남고, 제목 배경(히든 사진)은 만들지 않는다."""
    payload = topublishdocument(
        doc(
            {"@ctype": "image", "id": "i1", "src": "a.png", "represent": True},
            {"@ctype": "image", "id": "i2", "src": "b.png"},
        ),
        uploads={"a.png": upload("https://blogfiles.pstatic.net/a.png"), "b.png": upload("https://blogfiles.pstatic.net/b.png")},
        signs={},
    )
    components = payload["document"]["components"]
    title, group = components[0], components[1]
    assert group["@ctype"] == "imageGroup"
    assert [image["represent"] for image in group["images"]] == [True, False]
    # 제목 커버를 넣으면 네이버가 숨은 <img class="se-title-cover-exception-image">를 심고
    # 블라이가 그것을 '히든'으로 센다 — 배경은 비어 있어야 한다.
    assert "background" not in title or title["background"] is None


def testpublishdocumentskipsurlonlyimage() -> None:
    payload = topublishdocument(
        doc({"@ctype": "image", "id": "h1", "src": "https://postfiles.pstatic.net/x.png", "hiddenImage": True}),
        uploads={},
        signs={},
    )
    assert [c["@ctype"] for c in payload["document"]["components"]] == ["documentTitle"]
    assert payload["warnings"]["urlImages"] == ["https://postfiles.pstatic.net/x.png"]


def testpublishdocumentcollage() -> None:
    payload = topublishdocument(
        doc(
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
            {"@ctype": "image", "id": "i2", "src": "b.png", "width": 100, "height": 200},
            blocks.textblock("SE-t", "뒤"),
        ),
        uploads={
            "a.png": upload("https://blogfiles.pstatic.net/a.png", 100, 100),
            "b.png": upload("https://blogfiles.pstatic.net/b.png", 100, 200),
        },
        signs={},
    )
    group = payload["document"]["components"][1]
    assert group["@ctype"] == "imageGroup"
    assert group["layout"] == "collage"
    assert [image["widthPercentage"] for image in group["images"]] == [66.67, 33.33]


def testpublishdocumentdummyslide() -> None:
    payload = topublishdocument(
        doc(
            {"@ctype": "image", "id": "i1", "src": "a.png", "dummyGroup": "g", "width": 100, "height": 100},
            {"@ctype": "image", "id": "i2", "src": "b.png", "dummyGroup": "g", "width": 100, "height": 100},
        ),
        uploads={
            "a.png": upload("https://blogfiles.pstatic.net/a.png", 100, 100),
            "b.png": upload("https://blogfiles.pstatic.net/b.png", 100, 100),
        },
        signs={},
    )
    group = payload["document"]["components"][1]
    assert group["layout"] == "slide"


def testpublishdocumenthiddenstrip() -> None:
    # 주소만 있는 사진은 기본으로 빼고, 켤 때(allowurlimages=True)만 묶어서 싣는다.
    components = (
        {
            "@ctype": "image",
            "id": "h1",
            "src": "https://blogfiles.pstatic.net/a.png?type=w1",
            "hiddenImage": True,
            "width": 100,
            "height": 100,
        },
        {
            "@ctype": "image",
            "id": "h2",
            "src": "https://blogfiles.pstatic.net/b.png?type=w1",
            "hiddenImage": True,
            "width": 100,
            "height": 200,
        },
    )
    dropped = topublishdocument(doc(*components), uploads={}, signs={})
    assert [c["@ctype"] for c in dropped["document"]["components"]] == ["documentTitle"]
    assert dropped["warnings"]["urlImages"]

    payload = topublishdocument(doc(*components), uploads={}, signs={}, allowurlimages=True)
    strip = payload["document"]["components"][1]
    assert strip["@ctype"] == "imageStrip"
    assert len(strip["images"]) == 2
    assert round(sum(image["widthPercentage"] for image in strip["images"])) == 100


def testpublishdocumentoglinkrequiressign() -> None:
    component = blocks.createblock("link", "SE-l")
    component["link"] = "https://example.com"
    dropped = topublishdocument(doc(component), uploads={}, signs={})
    assert "oglink" not in [item["@ctype"] for item in dropped["document"]["components"]]

    kept = topublishdocument(
        doc(component),
        uploads={},
        signs={"https://example.com": {"oglinkSign": "sig", "oglink": {"summary": {"title": "제목"}}}},
    )
    card = kept["document"]["components"][1]
    assert card["@ctype"] == "oglink"
    assert card["oglinkSign"] == "sig"
    assert card["title"] == "제목"


def testpublishdocumenttable() -> None:
    table = {
        "@ctype": "table",
        "rows": [
            {
                "@ctype": "tableRow",
                "cells": [
                    {
                        "@ctype": "tableCell",
                        "colSpan": 1,
                        "rowSpan": 1,
                        "width": 50,
                        "backgroundColor": "#F0F2F3",
                        "value": [blocks.paragraph("SE-h", "항목")],
                    }
                ],
            }
        ],
    }
    payload = topublishdocument(doc(table), uploads={}, signs={})
    made = payload["document"]["components"][1]
    cell = made["rows"][0]["cells"][0]
    assert cell["backgroundColor"] == "#f0f2f3"
    assert cell["@ctype"] == "tableCell"


def testpublishdocumentquotationforcefont() -> None:
    quote = blocks.createblock("quote", "SE-q", "defaultcenter")
    quote["value"] = [blocks.paragraph("SE-q", "인용")]
    payload = topublishdocument(doc(quote), uploads={}, signs={}, font="nanumsquare")
    node = payload["document"]["components"][1]["value"][0]["nodes"][0]
    assert node["style"]["fontFamily"] == "nanumsquare"


def testpublishdocumentsticker() -> None:
    sticker = blocks.createblock("sticker", "SE-s")
    payload = topublishdocument(doc(sticker), uploads={}, signs={})
    made = payload["document"]["components"][1]
    assert made["thumbnail"]["src"] == stickersourceurl("cafe_004", 3)
    assert made["format"] == "normal"


def testrepresentidoverride() -> None:
    payload = topublishdocument(
        doc(
            {"@ctype": "image", "id": "i1", "src": "a.png"},
            {"@ctype": "image", "id": "i2", "src": "b.png"},
        ),
        uploads={"a.png": upload("https://blogfiles.pstatic.net/a.png"), "b.png": upload("https://blogfiles.pstatic.net/b.png")},
        signs={},
        representid="i2",
    )
    images = [item for item in payload["document"]["components"] if item["@ctype"] == "image"]
    # 두 장이 붙어 있으면 콜라주 하나 — 대표는 그 안 i2
    group = next(item for item in payload["document"]["components"] if item["@ctype"] == "imageGroup")
    assert [image["represent"] for image in group["images"]] == [False, True]
