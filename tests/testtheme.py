from __future__ import annotations

import pytest

from components.content import blocks
from components.content.theme import PRESETS, Theme, ThemeError, loadtheme, parseoverride


def testdefaultisaneutraleditorstyle() -> None:
    theme = Theme.default()
    assert theme.fontfamily == "nanumsquare"
    assert (theme.titlesize, theme.headsize, theme.bodysize, theme.notesize) == ("fs24", "fs19", "fs15", "fs13")
    assert theme.textcolor == "#000000"
    assert theme.mutedcolor == "#666666"
    assert theme.highlightbg == "#fff3c4"
    assert theme.strongcolor == "#2563eb"
    assert theme.tablebordercolor == "#e5e5e5"
    assert theme.tableheaderbg == "#f2f2f2"
    assert theme.tableheadercolor == "#000000"
    assert theme.tablecellcolor == "#333333"

    style = theme.textstyle
    assert style["headingSize"] == "fs19"
    assert style["sectionSize"] == "fs24"
    assert style["headingBold"] == "1"
    assert style["fontFamily"] == "nanumsquare"
    assert "myblog" not in theme.description


def testclassicpreset() -> None:
    classic = Theme.classic()
    assert classic.fontfamily == "nanumgothic"
    assert classic.bodysize == "fs15"
    assert classic.highlightbg == "#FEF3C7"


def testpresetsexposed() -> None:
    assert "default" in PRESETS and "classic" in PRESETS
    assert Theme.load("default").todict() == Theme.default().todict()


def testbadvaluesrejected() -> None:
    with pytest.raises(ThemeError):
        Theme(bodysize="huge")
    with pytest.raises(ThemeError):
        Theme(textcolor="red")
    with pytest.raises(ThemeError):
        Theme(bodyalign="justify")


def testfromdictignoresunknownandbools() -> None:
    theme = Theme.fromdict({"bodysize": "fs15", "headingnumber": "true", "뭔가": 1})
    assert theme.bodysize == "fs15"
    assert theme.headingnumber is True


def testsaveandload(tmp_path) -> None:
    theme = Theme.default().withvalues(bodysize="fs15", textcolor="#222222")
    yamlpath = theme.save(tmp_path / "theme.yaml")
    loaded = Theme.load(yamlpath)
    assert loaded.bodysize == "fs15"
    assert loaded.textcolor == "#222222"

    jsonpath = theme.save(tmp_path / "theme.json")
    assert Theme.load(jsonpath).todict() == theme.todict()


def testloadbynameandoverrides() -> None:
    assert Theme.load("classic").fontfamily == "nanumgothic"
    theme = loadtheme("default", parseoverride(["bodysize=fs19", "textcolor=#111111"]))
    assert theme.bodysize == "fs19"
    assert theme.textcolor == "#111111"


def testunknownthemename() -> None:
    with pytest.raises(ThemeError):
        Theme.load("nosuchtheme")


def testnotemarksusethemehighlight() -> None:
    theme = Theme.default()
    marks = dict(theme.notemarks)
    assert marks["=="]["backgroundColor"] == theme.highlightbg
    assert marks["=="]["color"] == theme.highlightcolor
    assert marks["**"]["color"] == theme.strongcolor


def testpinneddefaults() -> None:
    theme = Theme.default()
    assert theme.pinned("quote", None) == "defaultcenter"
    assert theme.pinned("line", None) == "line5"
    assert theme.pinned("quote", "quotationline") == "quotationline"
    assert theme.pinned("text", None) is None


def testapplycolorsandfonts() -> None:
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
    titlenode = applied["components"][0]["title"][0]["nodes"][0]
    assert titlenode["style"]["color"] == theme.textcolor
    assert titlenode["style"]["fontFamily"] == "nanumsquare"

    body, head = applied["components"][1]["value"]
    assert body["nodes"][0]["style"]["fontSizeCode"] == "fs15"
    assert body["nodes"][0]["style"]["color"] == theme.textcolor
    assert head["nodes"][0]["style"]["fontSizeCode"] == "fs19"
    assert head["nodes"][0]["style"]["bold"] is True

    assert applied["components"][2]["align"] == "left"  # 이미 정한 정렬은 그대로
    assert document["components"][0]["title"][0]["nodes"][0].get("style") is None


def testapplytablepalette() -> None:
    theme = Theme.default()
    table = {
        "@ctype": "table",
        "rows": [
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-h", "항목")]}]},
            {"@ctype": "tableRow", "cells": [{"@ctype": "tableCell", "value": [blocks.paragraph("SE-c", "값")]}]},
        ],
    }
    applied = theme.apply({"components": [table]})
    headcell = applied["components"][0]["rows"][0]["cells"][0]
    bodycell = applied["components"][0]["rows"][1]["cells"][0]
    assert headcell["backgroundColor"] == theme.tableheaderbg
    assert headcell["value"][0]["nodes"][0]["style"]["color"] == theme.tableheadercolor
    assert bodycell["value"][0]["nodes"][0]["style"]["color"] == theme.tablecellcolor


def testapplykeepsexplicitcolors() -> None:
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
