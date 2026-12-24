from __future__ import annotations

import pytest

from components.content import blocks
from components.content.theme import PRESETS, Theme, Error, load, parse


def teststyle() -> None:
    theme = Theme.default()
    assert theme.font == "nanumsquare"
    assert (theme.section, theme.head, theme.body, theme.note) == ("fs24", "fs19", "fs15", "fs13")
    assert theme.ink == "#000000"
    assert theme.muted == "#666666"
    assert theme.tint == "#fff3c4"
    assert theme.strong == "#2563eb"
    assert theme.border == "#e5e5e5"
    assert theme.bar == "#f2f2f2"
    assert theme.header == "#000000"
    assert theme.cell == "#333333"

    style = theme.sheet
    assert style["head"] == "fs19"
    assert style["section"] == "fs24"
    assert style["heavy"] == "1"
    assert style["font"] == "nanumsquare"
    assert "myblog" not in theme.description


def testpreset() -> None:
    classic = Theme.classic()
    assert classic.font == "nanumgothic"
    assert classic.body == "fs15"
    assert classic.tint == "#FEF3C7"


def testexposed() -> None:
    assert "default" in PRESETS and "classic" in PRESETS
    assert Theme.load("default").dump() == Theme.default().dump()


def testrejected() -> None:
    with pytest.raises(Error):
        Theme(body="huge")
    with pytest.raises(Error):
        Theme(ink="red")
    with pytest.raises(Error):
        Theme(text="justify")


def testinformation() -> None:
    theme = Theme.read({"body": "fs15", "number": "true", "뭔가": 1})
    assert theme.body == "fs15"
    assert theme.number is True


def testload(tmp_path) -> None:
    theme = Theme.default().patch(body="fs15", ink="#222222")
    yamlpath = theme.save(tmp_path / "theme.yaml")
    loaded = Theme.load(yamlpath)
    assert loaded.body == "fs15"
    assert loaded.ink == "#222222"

    target = theme.save(tmp_path / "theme.json")
    assert Theme.load(target).dump() == theme.dump()


def testcontact() -> None:
    assert Theme.load("classic").font == "nanumgothic"
    theme = load("default", parse(["body=fs19", "ink=#111111"]))
    assert theme.body == "fs19"
    assert theme.ink == "#111111"


def testname() -> None:
    with pytest.raises(Error):
        Theme.load("nosuchtheme")


def testhighlight() -> None:
    theme = Theme.default()
    marks = dict(theme.marks)
    assert marks["=="]["backgroundColor"] == theme.tint
    assert marks["=="]["color"] == theme.mark
    assert marks["**"]["color"] == theme.strong


def testbusiness() -> None:
    theme = Theme.default()
    assert theme.pinned("quote", None) == "defaultcenter"
    assert theme.pinned("line", None) == "line5"
    assert theme.pinned("quote", "quotationline") == "quotationline"
    assert theme.pinned("text", None) is None


def testfont() -> None:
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
    heading = applied["components"][0]["title"][0]["nodes"][0]
    assert heading["style"]["color"] == theme.ink
    assert heading["style"]["fontFamily"] == "nanumsquare"

    body, head = applied["components"][1]["value"]
    assert body["nodes"][0]["style"]["fontSizeCode"] == "fs15"
    assert body["nodes"][0]["style"]["color"] == theme.ink
    assert head["nodes"][0]["style"]["fontSizeCode"] == "fs19"
    assert head["nodes"][0]["style"]["bold"] is True

    assert applied["components"][2]["align"] == "left"  # 이미 정한 정렬은 그대로
    assert document["components"][0]["title"][0]["nodes"][0].get("style") is None


def testonline() -> None:
    theme = Theme.default()
    table = {
        "@ctype": "table",
        "rows": [
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-h", "항목")]}]},
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-c", "값")]}]},
        ],
    }
    applied = theme.apply({"components": [table]})
    top = applied["components"][0]["rows"][0]["cells"][0]
    bottom = applied["components"][0]["rows"][1]["cells"][0]
    assert top["backgroundColor"] == theme.bar
    assert top["value"][0]["nodes"][0]["style"]["color"] == theme.header
    assert bottom["value"][0]["nodes"][0]["style"]["color"] == theme.cell


def testcolor() -> None:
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
