from __future__ import annotations

import pytest

from components.content import blocks


@pytest.mark.parametrize("slot", blocks.SLOTS)
def test_every_slot_has_shape(slot: str) -> None:
    block = blocks.create_block(slot, "SE-x-1")
    assert block["id"] == "SE-x-1"
    assert "@ctype" in block


def test_text_like_slots_are_text_components() -> None:
    for slot in ("text", "hashtags", "newline"):
        assert blocks.create_block(slot, "SE-1")["@ctype"] == "text"


def test_quote_layout_and_align_suffix() -> None:
    block = blocks.create_block("quote", "SE-q", "default_center")
    assert block["@ctype"] == "quotation"
    assert block["layout"] == "default"
    assert block["align"] == "center"
    assert block["value"][0]["style"] == {"align": "center"}


def test_quote_without_suffix_keeps_default_left() -> None:
    block = blocks.create_block("quote", "SE-q", "quotation_line")
    assert block["layout"] == "quotation_line"
    assert block["align"] == "left"
    assert "style" not in block["value"][0]


def test_line_layout() -> None:
    block = blocks.create_block("line", "SE-l", "line2")
    assert block["@ctype"] == "horizontalLine"
    assert block["layout"] == "line2"
    assert block["align"] == "center"


def test_unknown_slot_falls_back_to_text() -> None:
    assert blocks.create_block("nope", "SE-1")["@ctype"] == "text"


def test_parse_slot() -> None:
    assert blocks.parse_slot("line(line5)") == ("line", "line5")
    assert blocks.parse_slot("text(head)") == ("text", "head")
    assert blocks.parse_slot("image") == ("image", None)
    assert blocks.parse_slot("map(12345)") == ("map", "12345")


def test_split_align() -> None:
    assert blocks.split_align("default_center") == ("default", "center")
    assert blocks.split_align("quotation_line") == ("quotation_line", None)


def test_sticker_url_has_type_only_when_sized() -> None:
    assert blocks.sticker_url("cafe_004", 3) == "https://storep-phinf.pstatic.net/cafe_004/original_3.png"
    assert blocks.sticker_url("cafe_004", 3, sized=True).endswith("original_3.png?type=p100_100")
    assert blocks.sticker_url("cafe_001", 2).endswith(".gif")


def test_head_style_and_numbering() -> None:
    style = {"headingSize": "fs19", "headingBold": "1", "headingAlign": "center", "headingNumber": "1"}
    shape = blocks.head_style(style)
    assert shape == {"style": {"fontSizeCode": "fs19", "bold": True, "align": "center"}, "number": True}

    parts = blocks.with_head("1. 소제목\n본문 첫 줄\n본문 둘째 줄", shape["style"], 2)
    assert parts[0]["text"] == "2. 소제목"
    assert parts[0]["style"]["fontSizeCode"] == "fs19"
    assert "".join(part["text"] for part in parts[1:]) == "\n본문 첫 줄\n본문 둘째 줄"


def test_section_style() -> None:
    shape = blocks.section_style({"sectionSize": "fs34", "sectionBold": "1"})
    assert shape["style"] == {"fontSizeCode": "fs34", "bold": True}
    assert shape["number"] is False


def test_accent_size_is_one_step_above_body() -> None:
    assert blocks.accent_size({"fontSize": "fs15"}) == "fs19"
    assert blocks.accent_size({"fontSize": "fs19"}) == "fs24"
    assert blocks.accent_size({}) == "fs19"


def test_paragraphs_from_parts_splits_lines() -> None:
    paragraphs = blocks.paragraphs_from_parts("SE-t", [{"text": "가\n나", "style": {"bold": True, "color": "#111"}}])
    assert [p["nodes"][0]["value"] for p in paragraphs] == ["가", "나"]
    assert paragraphs[0]["nodes"][0]["style"] == {"bold": True, "color": "#111"}


def test_paragraphs_from_parts_keeps_blank_line() -> None:
    paragraphs = blocks.paragraphs_from_parts("SE-t", "가\n\n나")
    assert len(paragraphs) == 3
    assert paragraphs[1]["nodes"][0]["value"] == ""


def test_note_marks() -> None:
    segments = blocks.note_segments("==형광펜== 그리고 **강조**")
    assert segments[0] == ("형광펜", {"backgroundColor": "#FEF3C7", "bold": True})
    assert segments[1][0] == " 그리고 "
    assert segments[2][1]["color"] == "#2563EB"


def test_custom_note_marks_change_highlight() -> None:
    segments = blocks.note_segments("==형광펜==", marks=(("==", {"backgroundColor": "#dcebfd"}),))
    assert segments[0][1] == {"backgroundColor": "#dcebfd"}


def test_link_paragraph_shape() -> None:
    paragraph = blocks.link_paragraph("SE-t", 1, "열기", "https://example.com")
    node = paragraph["nodes"][0]
    assert node["link"] == {"url": "https://example.com", "@ctype": "urlLink"}
    assert node["style"]["fontSizeCode"] == "fs19"


def test_dummy_blocks_share_group() -> None:
    pieces = blocks.dummy_blocks("SE-dummy-1", "photo")
    assert len(pieces) == blocks.DUMMY_PIECES
    assert {piece["dummyGroup"] for piece in pieces} == {"SE-dummy-1"}
    assert pieces[0]["id"] == "SE-dummy-1-1"


def test_map_component() -> None:
    block = blocks.map_component(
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


def test_title_block() -> None:
    title = blocks.title_block("SE-title-1", "제목")
    assert title["@ctype"] == "documentTitle"
    assert title["title"][0]["nodes"][0]["value"] == "제목"
