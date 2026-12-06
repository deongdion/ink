from __future__ import annotations

from components import blocks
from components.fill import (
    apply_content,
    document_from_template,
    fill,
    head_index,
    place_inline_links,
    with_represent_image,
)
from components.theme import Theme


def texts_of(component: dict) -> str:
    return " ".join(
        "".join(str(node.get("value") or "") for node in paragraph.get("nodes") or [])
        for paragraph in component.get("value") or []
    )


def test_document_from_template_title_and_slots() -> None:
    layout = document_from_template("simple", theme=Theme.default())
    types = [component["@ctype"] for component in layout.document["components"]]
    assert types[0] == "documentTitle"
    assert types[1:] == ["text", "image", "text", "text"]
    assert set(layout.slot_by_id.values()) == {"text", "image", "hashtags"}


def test_image_slots_fitting() -> None:
    layout = document_from_template("review", image_slots=4, theme=Theme.default())
    images = [component for component in layout.document["components"] if component["@ctype"] == "image"]
    assert len(images) == 4


def test_head_slot_marked() -> None:
    layout = document_from_template("review", theme=Theme.default())
    assert "text(head)" in layout.slot_by_id.values()
    assert "text(section)" in layout.slot_by_id.values()


def test_fill_simple() -> None:
    result = fill(
        "simple",
        {"title": "제목", "texts": ["첫 문단", "둘째 문단"], "hashtags": ["태그"]},
        theme=Theme.default(),
    )
    components = result.document["components"]
    assert components[0]["title"][0]["nodes"][0]["value"] == "제목"
    assert texts_of(components[1]) == "첫 문단"
    assert texts_of(components[3]) == "둘째 문단"
    assert texts_of(components[4]) == "#태그"


def test_fill_head_with_numbering() -> None:
    content = {
        "title": "제목",
        "texts": ["1. 소제목\n본문", "본문2", "본문3", "본문4", "본문5", "본문6", "본문7"],
        "textStyle": {"headingNumber": "1"},
    }
    result = fill("review", content, theme=Theme.default())
    first_text = next(c for c in result.document["components"] if c["@ctype"] == "text")
    assert first_text["value"][0]["nodes"][0]["value"] == "1. 소제목"
    assert first_text["value"][0]["nodes"][0]["style"]["fontSizeCode"] == "fs19"


def test_markdown_table_becomes_table_block() -> None:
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


def test_tables_key_fills_table_slot() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나", "다", "라", "마", "바", "사"],
        "tables": [[["항목", "값"], ["무게", "1kg"]]],
    }
    result = fill("review", content, theme=Theme.default())
    table = next(component for component in result.document["components"] if component["@ctype"] == "table")
    assert table["rows"][1]["cells"][1]["value"][0]["nodes"][0]["value"] == "1kg"


def test_quote_layout_from_content() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나", "다", "라", "마", "바", "사"],
        "quotes": [{"text": "한 줄", "style": "quotation_line"}],
    }
    result = fill("review", content, theme=Theme.default())
    quote = next(component for component in result.document["components"] if component["@ctype"] == "quotation")
    assert quote["layout"] == "quotation_line"
    assert texts_of(quote) == "한 줄"


def test_inline_links_at_tail() -> None:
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
        and result.slot_by_id.get(component["id"]) in ("text", blocks.HEAD_TEXT, blocks.SECTION_TEXT)
    ]
    last = texts[-1]
    assert any(
        node.get("link", {}).get("url") == "https://example.com"
        for paragraph in last["value"]
        for node in paragraph.get("nodes") or []
    )
    assert "예약하기" in texts_of(last)


def test_inline_links_at_first() -> None:
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "inlineLinks": [{"text": "열기", "url": "https://example.com", "at": "first"}],
    }
    result = fill("simple", content, theme=Theme.default())
    first = next(component for component in result.document["components"] if component["@ctype"] == "text")
    assert "열기" in texts_of(first)


def test_inline_link_with_image_splits_block() -> None:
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
    assert any(blocks.LINK_IMAGE_MARK in block_id for block_id in ids)
    assert any(blocks.LINK_TEXT_MARK in block_id for block_id in ids)


def test_hashtags_anywhere() -> None:
    content = {"title": "제목", "texts": ["본문"], "hashtags": ["하나", "둘"], "hashtagsAnywhere": True}
    result = fill("simple", content, theme=Theme.default())
    last = result.document["components"][-1]
    assert last["id"] == blocks.HASHTAG_TAIL_ID
    assert texts_of(last) == "#하나 #둘"
    # 템플릿의 해시태그 칸은 빠진다
    assert sum(1 for component in result.document["components"] if component["id"].startswith("SE-hashtags-")) == 1


def test_images_and_represent() -> None:
    content = {
        "title": "제목",
        "texts": ["가", "나"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    result = fill("simple", content, theme=Theme.default())
    image = next(component for component in result.document["components"] if component["@ctype"] == "image")
    assert image["src"] == "https://example.com/a.png"
    assert image["represent"] is True
    assert result.samples_by_id[image["id"]] == ["https://example.com/a.png"]


def test_hook_adds_overlay_and_forces_represent() -> None:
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


def test_hidden_image_kept_as_hidden() -> None:
    layout = document_from_template("simple", theme=Theme.default())
    # hidden 슬롯을 직접 넣어 채운다
    document, slot_by_id, _ = apply_content(
        {
            **layout.document,
            "components": [
                *layout.document["components"][:-1],
                blocks.create_block("hidden", "SE-hidden-9"),
            ],
        },
        {**layout.slot_by_id, "SE-hidden-9": "hidden"},
        {
            "hiddenImages": [{"src": "https://blogfiles.pstatic.net/x.png?type=w1", "width": 800, "height": 600}],
            "texts": ["가", "나"],
        },
        theme=Theme.default(),
    )
    hidden = next(component for component in document["components"] if component.get("hiddenImage"))
    assert hidden["hiddenImage"] is True
    assert hidden["src"].startswith("https://blogfiles.pstatic.net/")


def test_map_place() -> None:
    layout = document_from_template("place", theme=Theme.default())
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


def test_map_without_place_is_removed() -> None:
    result = fill("place", {"title": "장소", "texts": ["가", "나", "다"]}, theme=Theme.default())
    assert not [component for component in result.document["components"] if component["@ctype"] == "placesMap"]
    assert any(item["slot"] == "map" for item in result.unfilled)


def test_unfilled_report() -> None:
    result = fill("simple", {"title": "제목", "texts": ["하나"]}, theme=Theme.default())
    assert [item["slot"] for item in result.unfilled] == ["image", "text"]
    assert result.complete is False


def test_custom_preset_group_is_rebuilt_with_content() -> None:
    from components.registry import default_registry

    result = fill(
        ["text", "cta", "hashtags"],
        {"title": "제목", "texts": ["본문"], "url": "https://example.com", "text": "확인하세요"},
        theme=Theme.default(),
        registry=default_registry(),
    )
    links = [component for component in result.document["components"] if component["@ctype"] == "oglink"]
    assert links and links[0]["link"] == "https://example.com"
    text = next(component for component in result.document["components"] if component["@ctype"] == "text")
    assert texts_of(text) == "본문"


def test_theme_applied_by_default() -> None:
    result = fill("simple", {"title": "제목", "texts": ["본문", "둘"]}, theme=Theme.default())
    body = result.document["components"][1]["value"][0]["nodes"][0]
    assert body["style"]["color"] == Theme.default().text_color
    assert body["style"]["fontFamily"] == Theme.default().font_family

    raw = fill("simple", {"title": "제목", "texts": ["본문", "둘"]}, theme=Theme.default(), apply_theme=False)
    node = raw.document["components"][1]["value"][0]["nodes"][0]
    assert "style" not in node


def test_with_represent_image_banner() -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")], "background": None},
            {"@ctype": "image", "id": "a", "src": "a.png"},
            {"@ctype": "image", "id": "b", "src": "b.png"},
        ]
    }
    out = with_represent_image(document)
    assert out["components"][1]["represent"] is True
    assert out["components"][0]["background"]["image"]["src"] == "b.png"
    assert out["components"][0]["background"]["image"]["represent"] is False


def test_with_represent_image_no_images_clears_banner() -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")], "background": {"image": {"src": "x"}}},
        ]
    }
    assert with_represent_image(document)["components"][0]["background"] is None


def test_place_inline_links_middle_floor() -> None:
    spots = place_inline_links(
        ["a", "b", "c", "d"],
        [
            {"text": "상단", "url": "u1", "at": "head"},
            {"text": "가운데", "url": "u2", "at": "middle", "textIndex": 0},
        ],
    )
    assert any(link["text"] == "상단" for links in spots.values() for link in links)
    assert any(link["text"] == "가운데" for links in spots.values() for link in links)


def test_head_index() -> None:
    assert head_index(1) == 0
    assert head_index(6) == 1
    assert head_index(2) == 0
