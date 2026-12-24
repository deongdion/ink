from __future__ import annotations

from components.content import blocks
from components.render.preview import preview_html, render_body, summary
from components.content.theme import Theme


def document() -> dict:
    return {
        "components": [
            {"@ctype": "documentTitle", "title": [blocks.paragraph("SE-t", "글 제목")]},
            blocks.text_block("SE-a", "본문 **아님**"),
            {"@ctype": "image", "src": "https://example.com/a.png", "width": 1200, "height": 800, "align": "center"},
            {
                "@ctype": "table",
                "rows": [
                    {
                        "@ctype": "tableRow",
                        "cells": [
                            {"@ctype": "tableCell", "value": [blocks.paragraph("SE-h", "항목")], "width": 50},
                            {"@ctype": "tableCell", "value": [blocks.paragraph("SE-h2", "값")], "width": 50},
                        ],
                    },
                    {
                        "@ctype": "tableRow",
                        "cells": [
                            {"@ctype": "tableCell", "value": [blocks.paragraph("SE-c", "무게")]},
                            {"@ctype": "tableCell", "value": [blocks.paragraph("SE-c2", "1kg")]},
                        ],
                    },
                ],
            },
            {"@ctype": "placesMap", "places": [{"placeId": "1", "name": "가게", "address": "서울"}], "thumbnail": None},
            {"@ctype": "horizontalLine", "layout": "line5"},
            {"@ctype": "text", "value": [blocks.paragraph("SE-hash", "#태그")]},
        ]
    }


def test_preview_html_contains_things() -> None:
    html = preview_html(document(), theme=Theme.default())
    assert "글 제목" in html
    assert "본문" in html
    assert 'src="https://example.com/a.png"' in html
    assert "항목" in html and "1kg" in html
    assert "가게" in html
    assert "테마 default" in html
    assert "<hr" in html


def test_render_body_skips_title() -> None:
    body = render_body(document())
    assert "글 제목" not in body
    assert "본문" in body


def test_preview_uses_theme_colors() -> None:
    theme = Theme.default().with_values(text_color="#123456")
    html = preview_html(document(), theme=theme)
    assert "#123456" in html


def test_summary() -> None:
    items = summary(document())
    types = [item["type"] for item in items]
    assert types[0] == "documentTitle"
    assert "table" in types
    assert items[1]["text"].startswith("본문")
