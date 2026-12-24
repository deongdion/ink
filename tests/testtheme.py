from __future__ import annotations

import pytest

from components.content import blocks
from components.content.theme import PRESETS, Theme, ThemeError, load_theme, parse_override


def test_default_is_a_neutral_editor_style() -> None:
    theme = Theme.default()
    assert theme.font_family == "nanumsquare"
    assert (theme.title_size, theme.head_size, theme.body_size, theme.note_size) == ("fs24", "fs19", "fs15", "fs13")
    assert theme.text_color == "#000000"
    assert theme.muted_color == "#666666"
    assert theme.highlight_bg == "#fff3c4"
    assert theme.strong_color == "#2563eb"
    assert theme.table_border_color == "#e5e5e5"
    assert theme.table_header_bg == "#f2f2f2"
    assert theme.table_header_color == "#000000"
    assert theme.table_cell_color == "#333333"

    style = theme.text_style
    assert style["headingSize"] == "fs19"
    assert style["sectionSize"] == "fs24"
    assert style["headingBold"] == "1"
    assert style["fontFamily"] == "nanumsquare"
    assert "myblog" not in theme.description


def test_classic_preset() -> None:
    classic = Theme.classic()
    assert classic.font_family == "nanumgothic"
    assert classic.body_size == "fs15"
    assert classic.highlight_bg == "#FEF3C7"


def test_presets_exposed() -> None:
    assert "default" in PRESETS and "classic" in PRESETS
    assert Theme.load("default").to_dict() == Theme.default().to_dict()


def test_bad_values_rejected() -> None:
    with pytest.raises(ThemeError):
        Theme(body_size="huge")
    with pytest.raises(ThemeError):
        Theme(text_color="red")
    with pytest.raises(ThemeError):
        Theme(body_align="justify")


def test_from_dict_ignores_unknown_and_bools() -> None:
    theme = Theme.from_dict({"body_size": "fs15", "heading_number": "true", "뭔가": 1})
    assert theme.body_size == "fs15"
    assert theme.heading_number is True


def test_save_and_load(tmp_path) -> None:
    theme = Theme.default().with_values(body_size="fs15", text_color="#222222")
    yaml_path = theme.save(tmp_path / "theme.yaml")
    loaded = Theme.load(yaml_path)
    assert loaded.body_size == "fs15"
    assert loaded.text_color == "#222222"

    json_path = theme.save(tmp_path / "theme.json")
    assert Theme.load(json_path).to_dict() == theme.to_dict()


def test_load_by_name_and_overrides() -> None:
    assert Theme.load("classic").font_family == "nanumgothic"
    theme = load_theme("default", parse_override(["body_size=fs19", "text_color=#111111"]))
    assert theme.body_size == "fs19"
    assert theme.text_color == "#111111"


def test_unknown_theme_name() -> None:
    with pytest.raises(ThemeError):
        Theme.load("no-such-theme")


def test_note_marks_use_theme_highlight() -> None:
    theme = Theme.default()
    marks = dict(theme.note_marks)
    assert marks["=="]["backgroundColor"] == theme.highlight_bg
    assert marks["=="]["color"] == theme.highlight_color
    assert marks["**"]["color"] == theme.strong_color


def test_pinned_defaults() -> None:
    theme = Theme.default()
    assert theme.pinned("quote", None) == "default_center"
    assert theme.pinned("line", None) == "line5"
    assert theme.pinned("quote", "quotation_line") == "quotation_line"
    assert theme.pinned("text", None) is None


def test_apply_colors_and_fonts() -> None:
    theme = Theme.default()
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "제목")]},
            {
                "@ctype": "text",
                "value": [
                    blocks.paragraph("SE-a", "본문"),
                    {
                        "@ctype": "paragraph",
                        "nodes": [{"@ctype": "textNode", "value": "소제목", "style": {"fontSizeCode": "fs19", "bold": True}}],
                    },
                ],
            },
            {
                "@ctype": "image",
                "src": "https://example.com/a.png",
                "align": "left",
            },
        ]
    }
    applied = theme.apply(document)
    title_node = applied["components"][0]["title"][0]["nodes"][0]
    assert title_node["style"]["color"] == theme.text_color
    assert title_node["style"]["fontFamily"] == "nanumsquare"

    body, head = applied["components"][1]["value"]
    assert body["nodes"][0]["style"]["fontSizeCode"] == "fs15"
    assert body["nodes"][0]["style"]["color"] == theme.text_color
    assert head["nodes"][0]["style"]["fontSizeCode"] == "fs19"
    assert head["nodes"][0]["style"]["bold"] is True

    assert applied["components"][2]["align"] == "left"  # 이미 정한 정렬은 그대로
    assert document["components"][0]["title"][0]["nodes"][0].get("style") is None


def test_apply_table_palette() -> None:
    theme = Theme.default()
    table = {
        "@ctype": "table",
        "rows": [
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-h", "항목")]}]},
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-c", "값")]}]},
        ],
    }
    applied = theme.apply({"components": [table]})
    head_cell = applied["components"][0]["rows"][0]["cells"][0]
    body_cell = applied["components"][0]["rows"][1]["cells"][0]
    assert head_cell["backgroundColor"] == theme.table_header_bg
    assert head_cell["value"][0]["nodes"][0]["style"]["color"] == theme.table_header_color
    assert body_cell["value"][0]["nodes"][0]["style"]["color"] == theme.table_cell_color


def test_apply_keeps_explicit_colors() -> None:
    theme = Theme.default()
    document = {
        "components": [
            {
                "@ctype": "text",
                "value": [
                    {
                        "@ctype": "paragraph",
                        "nodes": [{"@ctype": "textNode", "value": "형광펜", "style": {"backgroundColor": "#dcebfd", "color": "#111111"}}],
                    }
                ],
            }
        ]
    }
    node = theme.apply(document)["components"][0]["value"][0]["nodes"][0]
    assert node["style"]["color"] == "#111111"
    assert node["style"]["backgroundColor"] == "#dcebfd"
