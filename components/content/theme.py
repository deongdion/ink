"""테마 — 글의 서체·크기·색·표 팔레트·기본 레이아웃을 한 곳에서 정한다.

기본값 ``default`` 는 **특정 블로그가 아니라** 네이버 스마트에디터 ONE 의 무난한 기본에
맞춘 값이다. 서체·크기·색·표 팔레트를 모두 값 하나로 들고 있어, ``theme.yaml`` 한 장을
고치면 그 사람의 브랜딩이 된다::

    서체        nanumsquare (se-ff-nanumsquare)
    섹션 제목   fs24 · 굵게 · #000000     (본문 속 큰 제목)
    소제목      fs19 · 굵게 · #000000
    본문        fs15 · #000000
    형광펜      배경 #fff3c4 · 글자 #000000
    강조(**)    #2563eb
    각주·캡션   fs13 · #666666
    표          테두리 #e5e5e5 · 머리글 배경 #f2f2f2 · 머리글 #000000 · 셀 #333333

브랜딩은 **이미 쓰는 블로그 글의 모양을 옮겨** 맞춘다 — 폰트·제목/소제목/본문 크기와
색·강조 하이라이트·표 머리글/테두리 색·인용구/구분선 모양을 ``theme.yaml`` 에 적으면 된다.

바꾸는 길은 셋이다 — 무엇이든 같은 결과가 된다.

* Python: ``Theme(fontfamily="nanumgothic", bodysize="fs15")``
* 파일:   ``Theme.load("theme.yaml")`` (YAML/JSON)
* 이름:   ``Theme.load("classic")`` · ``loadtheme("classic", {"bodysize": "fs15"})``

테마는 **채우기 전에** 템플릿의 ``textStyle`` 로 들어가고(소제목·본문 크기),
**채운 뒤에** ``apply()`` 로 색·표·정렬을 입힌다. 문서 모델에 없는 값(표 테두리
색)은 미리보기에만 쓰고 발행 문서에는 싣지 않는다 — 네이버가 모르는 열쇠를
싣으면 발행이 거부될 수 있기 때문이다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Mapping

from . import blocks
from ..errors import ComponentError

COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
ALIGNS = ("left", "center", "right")


class ThemeError(ComponentError, ValueError):
    """테마 값이 잘못됐을 때."""

    code = "TEMPLATEINVALID"
    exitcode = 2


@dataclass(frozen=True)
class Theme:
    """글의 모양. 값 하나하나가 문서 모델의 한 자리에 대응한다."""

    name: str = "default"
    description: str = "네이버 스마트에디터 ONE 기본에 가까운 무난한 스타일"
    # 서체
    fontfamily: str = "nanumsquare"
    # 크기 (SE 글자 크기 코드)
    posttitlesize: str | None = None  # 문서 제목 — None 이면 편집기 기본
    titlesize: str = "fs24"  # 본문 속 섹션 제목
    headsize: str = "fs19"  # 소제목
    bodysize: str = "fs15"
    notesize: str = "fs13"
    tinysize: str = "fs11"  # 빈 줄
    # 색
    textcolor: str = "#000000"
    mutedcolor: str = "#666666"
    highlightbg: str = "#fff3c4"
    highlightcolor: str = "#000000"
    strongcolor: str = "#2563eb"  # **강조**
    # 표
    tablebordercolor: str = "#e5e5e5"
    tableheaderbg: str = "#f2f2f2"
    tableheadercolor: str = "#000000"
    tablecellcolor: str = "#333333"
    tablecellheight: int = 40
    # 레이아웃
    quotelayout: str = "defaultcenter"
    linelayout: str = "line5"
    imagealign: str = "center"
    titlealign: str = "left"
    headingalign: str = "left"
    headingbold: bool = True
    headingnumber: bool = False
    bodyalign: str = "left"
    linksize: str | None = None
    linkcolor: str | None = None

    # -- 검증 --------------------------------------------------------------
    def __post_init__(self) -> None:
        for field in ("posttitlesize", "titlesize", "headsize", "bodysize", "notesize", "tinysize", "linksize"):
            value = getattr(self, field)
            if value is not None and value not in blocks.HEADSIZES:
                raise ThemeError(f"{field} 는 {', '.join(blocks.HEADSIZES)} 중 하나입니다: {value!r}")
        for field in (
            "textcolor",
            "mutedcolor",
            "highlightbg",
            "highlightcolor",
            "strongcolor",
            "tablebordercolor",
            "tableheaderbg",
            "tableheadercolor",
            "tablecellcolor",
            "linkcolor",
        ):
            value = getattr(self, field)
            if value is not None and not COLOR.match(str(value)):
                raise ThemeError(f"{field} 는 #rgb 또는 #rrggbb 색입니다: {value!r}")
        for field in ("titlealign", "headingalign", "bodyalign", "imagealign"):
            value = getattr(self, field)
            if value not in ALIGNS:
                raise ThemeError(f"{field} 는 {', '.join(ALIGNS)} 중 하나입니다: {value!r}")
        if self.tablecellheight <= 0:
            raise ThemeError("tablecellheight 는 1 이상이어야 합니다")

    # -- 템플릿에 넘기는 값 -------------------------------------------------
    @property
    def textstyle(self) -> dict[str, Any]:
        """채우기 엔진이 읽는 ``textStyle`` — 소제목·섹션·본문 크기와 서체."""
        return {
            "fontSize": self.bodysize,
            "fontFamily": self.fontfamily,
            "align": self.bodyalign,
            "headingSize": self.headsize,
            "headingBold": "1" if self.headingbold else "0",
            "headingAlign": self.headingalign,
            "headingNumber": "1" if self.headingnumber else "0",
            "sectionSize": self.titlesize,
            "sectionBold": "1",
            "sectionAlign": self.headingalign,
            "noteSize": self.notesize,
            "noteColor": self.mutedcolor,
        }

    @property
    def notemarks(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """``==형광펜==`` · ``++제목++`` · ``**강조**`` 의 색을 테마에 맞춘다."""
        return (
            ("++", {"fontSizeCode": self.notesize, "color": self.textcolor, "bold": True}),
            ("==", {"backgroundColor": self.highlightbg, "color": self.highlightcolor, "bold": True}),
            ("**", {"color": self.strongcolor, "bold": True}),
        )

    def pinned(self, slot: str, pinned: str | None) -> str | None:
        """템플릿이 모양을 안 정한 슬롯의 기본값(인용구·구분선)."""
        if pinned:
            return pinned
        if slot == "quote":
            return self.quotelayout
        if slot == "line":
            return self.linelayout
        return None

    # -- 문서에 입히기 ------------------------------------------------------
    def apply(self, document: dict[str, Any]) -> dict[str, Any]:
        """채운 문서에 서체·색·표 팔레트·정렬을 입힌다.

        이미 값이 있는 자리는 건드리지 않는다 — 콘텐츠가 고른 형광펜 색,
        템플릿이 정한 크기가 테마보다 우선이다.
        """
        components = [self.rendercomponent(component) for component in document.get("components") or []]
        return {**document, "components": components}

    def rendercomponent(self, component: dict[str, Any]) -> dict[str, Any]:
        ctype = component.get("@ctype")
        out = dict(component)
        if ctype == "documentTitle":
            out["title"] = self.styleparagraphs(out.get("title"), size=self.posttitlesize, align=self.titlealign)
        elif ctype == "text" and not self.isnote(out):
            out["value"] = self.styleparagraphs(out.get("value"), size=self.bodysize, align=self.bodyalign)
        elif ctype == "text":
            out["value"] = self.styleparagraphs(out.get("value"), size=self.notesize, align=None, color=self.mutedcolor)
        elif ctype == "quotation":
            out["value"] = self.styleparagraphs(out.get("value"), size=self.bodysize, align=None)
            if out.get("source"):
                out["source"] = self.styleparagraphs(out.get("source"), size=self.notesize, align=None, color=self.mutedcolor)
        elif ctype == "table":
            out["rows"] = [self.stylerow(row, index == 0) for index, row in enumerate(out.get("rows") or [])]
        elif ctype == "image":
            out["align"] = out.get("align") or self.imagealign
        return out

    def isnote(self, component: dict[str, Any]) -> bool:
        """각주 블럭인가 — 첫 글자 노드가 각주 크기/색을 이미 들고 있으면 그렇다."""
        for paragraph in component.get("value") or []:
            for node in paragraph.get("nodes") or []:
                style = node.get("style") or {}
                if style.get("fontSizeCode") == self.notesize or style.get("color") == self.mutedcolor:
                    return True
                return False
        return False

    def styleparagraphs(
        self,
        paragraphs: Any,
        *,
        size: str | None,
        align: str | None,
        color: str | None = None,
    ) -> list[dict[str, Any]]:
        out = []
        for paragraph in paragraphs or []:
            item = dict(paragraph)
            style = dict(item.get("style") or {})
            if align and align != "left" and "align" not in style:
                style["align"] = align
            if style:
                item["style"] = style
            item["nodes"] = [self.stylenode(node, size=size, color=color) for node in item.get("nodes") or []]
            out.append(item)
        return out

    def stylenode(self, node: Mapping[str, Any], *, size: str | None, color: str | None) -> dict[str, Any]:
        out = dict(node)
        style = dict(out.get("style") or {})
        style.setdefault("fontFamily", self.fontfamily)
        if size and not style.get("fontSizeCode"):
            style["fontSizeCode"] = size
        if not style.get("color"):
            style["color"] = color or self.textcolor
        out["style"] = style
        return out

    def stylerow(self, row: Mapping[str, Any], header: bool) -> dict[str, Any]:
        cells = []
        for cell in row.get("cells") or []:
            item = dict(cell)
            if header:
                item["backgroundColor"] = self.tableheaderbg
            item["value"] = self.styleparagraphs(
                item.get("value"),
                size=self.bodysize,
                align=None,
                color=self.tableheadercolor if header else self.tablecellcolor,
            )
            if header:
                for paragraph in item["value"]:
                    for node in paragraph.get("nodes") or []:
                        node["style"] = {**(node.get("style") or {}), "bold": True}
            cells.append(item)
        return {**row, "cells": cells}

    # -- 저장·불러오기 ------------------------------------------------------
    def todict(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}

    def tojson(self, *, indent: int = 2) -> str:
        return json.dumps(self.todict(), ensure_ascii=False, indent=indent)

    def toyaml(self) -> str:
        import yaml

        return yaml.safe_dump(self.todict(), allow_unicode=True, sort_keys=False)

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        text = self.toyaml() if path.suffix.lower() in (".yaml", ".yml") else self.tojson()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def withvalues(self, **values: Any) -> "Theme":
        """일부 값만 바꾼 테마 — ``theme.withvalues(bodysize="fs15")``."""
        return replace(self, **values)

    @classmethod
    def fromdict(cls, data: Mapping[str, Any], *, strict: bool = False) -> "Theme":
        allowed = {field.name for field in fields(cls)}
        unknown = set(data) - allowed
        if unknown and strict:
            raise ThemeError(f"모르는 테마 값: {', '.join(sorted(unknown))}")
        values = {key: value for key, value in data.items() if key in allowed}
        for key in ("headingbold", "headingnumber"):
            if key in values and isinstance(values[key], str):
                values[key] = values[key].lower() in ("1", "true", "yes", "y")
        if "tablecellheight" in values:
            values["tablecellheight"] = int(values["tablecellheight"])
        return cls(**values)

    @classmethod
    def load(cls, source: Any = None) -> "Theme":
        """이름 · 테마 객체 · 파일 경로 · 사전 → 테마."""
        if isinstance(source, Theme):
            return source
        if source is None:
            return cls.default()
        if isinstance(source, Mapping):
            return cls.fromdict(source)
        text = str(source)
        if text in PRESETS:
            return cls.fromdict(PRESETS[text])
        path = Path(text)
        if not path.exists():
            raise ThemeError(f"테마를 찾을 수 없습니다: '{text}' — 있는 이름: {', '.join(PRESETS)}")
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if path.suffix.lower() == ".json" else __import__("yaml").safe_load(raw)
        if not isinstance(data, Mapping):
            raise ThemeError(f"테마 파일이 사전이 아닙니다: {path}")
        return cls.fromdict(data)

    @classmethod
    def default(cls) -> "Theme":
        """범용 기본 스타일 — 브랜딩은 ``theme.yaml`` 로 얹는다."""
        return cls()

    @classmethod
    def classic(cls) -> "Theme":
        """nanumgothic · 연한 회색 표 — 예전 블로그 기본에 가까운 모양."""
        return cls.fromdict(PRESETS["classic"])


PRESETS: dict[str, dict[str, Any]] = {
    "default": Theme().todict(),
    "classic": {
        "name": "classic",
        "description": "nanumgothic · 무난한 회색 — 예전 블로그 기본 모양",
        "fontfamily": "nanumgothic",
        "titlesize": "fs24",
        "headsize": "fs19",
        "bodysize": "fs15",
        "notesize": "fs13",
        "textcolor": "#333333",
        "mutedcolor": "#666666",
        "highlightbg": "#FEF3C7",
        "highlightcolor": "#333333",
        "tablebordercolor": "#e5e5e5",
        "tableheaderbg": "#f7f7f7",
        "tableheadercolor": "#333333",
        "tablecellcolor": "#444444",
        "tablecellheight": 40,
        "quotelayout": "quotationline",
        "linelayout": "line5",
        "imagealign": "center",
        "titlealign": "left",
        "headingalign": "left",
        "headingbold": True,
        "headingnumber": False,
        "bodyalign": "left",
    },
}

def loadtheme(source: Any = None, overrides: Mapping[str, Any] | None = None) -> Theme:
    """테마 하나 불러오고 ``overrides`` 를 덮어쓴다."""
    theme = Theme.load(source)
    if overrides:
        values = theme.todict()
        values.update({key: value for key, value in overrides.items() if value is not None})
        theme = Theme.fromdict(values)
    return theme


def parseoverride(items: list[str] | None) -> dict[str, Any]:
    """``["bodysize=fs15", "textcolor=#222"]`` → 사전."""
    out: dict[str, Any] = {}
    for item in items or []:
        if "=" not in item:
            raise ThemeError(f"테마 덮어쓰기는 key=value 꼴입니다: {item!r}")
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out
