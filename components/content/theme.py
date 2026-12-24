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
from ..errors import Fault

COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
ALIGNS = ("left", "center", "right")


class Error(Fault, ValueError):
    """테마 값이 잘못됐을 때."""

    code = "template"
    exitcode = 2


@dataclass(frozen=True)
class Theme:
    """글의 모양. 값 하나하나가 문서 모델의 한 자리에 대응한다."""

    name: str = "default"
    description: str = "네이버 스마트에디터 ONE 기본에 가까운 무난한 스타일"
    # 서체
    font: str = "nanumsquare"
    # 크기 (SE 글자 크기 코드)
    post: str | None = None  # 문서 제목 — None 이면 편집기 기본
    section: str = "fs24"  # 본문 속 섹션 제목
    head: str = "fs19"  # 소제목
    body: str = "fs15"
    note: str = "fs13"
    tiny: str = "fs11"  # 빈 줄
    # 색
    ink: str = "#000000"
    muted: str = "#666666"
    tint: str = "#fff3c4"
    mark: str = "#000000"
    strong: str = "#2563eb"  # **강조**
    # 표
    border: str = "#e5e5e5"
    bar: str = "#f2f2f2"
    header: str = "#000000"
    cell: str = "#333333"
    height: int = 40
    # 레이아웃
    quote: str = "defaultcenter"
    line: str = "line5"
    figure: str = "center"
    title: str = "left"
    heading: str = "left"
    bold: bool = True
    number: bool = False
    text: str = "left"
    link: str | None = None
    accent: str | None = None

    # -- 검증 --------------------------------------------------------------
    def __post_init__(self) -> None:
        for field in ("post", "section", "head", "body", "note", "tiny", "link"):
            value = getattr(self, field)
            if value is not None and value not in blocks.SIZES:
                raise Error(f"{field} 는 {', '.join(blocks.SIZES)} 중 하나입니다: {value!r}")
        for field in (
            "ink",
            "muted",
            "tint",
            "mark",
            "strong",
            "border",
            "bar",
            "header",
            "cell",
            "accent",
        ):
            value = getattr(self, field)
            if value is not None and not COLOR.match(str(value)):
                raise Error(f"{field} 는 #rgb 또는 #rrggbb 색입니다: {value!r}")
        for field in ("title", "heading", "text", "figure"):
            value = getattr(self, field)
            if value not in ALIGNS:
                raise Error(f"{field} 는 {', '.join(ALIGNS)} 중 하나입니다: {value!r}")
        if self.height <= 0:
            raise Error("tablecellheight 는 1 이상이어야 합니다")

    # -- 템플릿에 넘기는 값 -------------------------------------------------
    @property
    def sheet(self) -> dict[str, Any]:
        """채우기 엔진이 읽는 ``textStyle`` — 소제목·섹션·본문 크기와 서체."""
        return {
            "size": self.body,
            "font": self.font,
            "align": self.text,
            "head": self.head,
            "heavy": "1" if self.bold else "0",
            "justify": self.heading,
            "number": "1" if self.number else "0",
            "section": self.section,
            "bold": "1",
            "flush": self.heading,
            "note": self.note,
            "muted": self.muted,
        }

    @property
    def marks(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """``==형광펜==`` · ``++제목++`` · ``**강조**`` 의 색을 테마에 맞춘다."""
        return (
            ("++", {"fontSizeCode": self.note, "color": self.ink, "bold": True}),
            ("==", {"backgroundColor": self.tint, "color": self.mark, "bold": True}),
            ("**", {"color": self.strong, "bold": True}),
        )

    def pinned(self, slot: str, pinned: str | None) -> str | None:
        """템플릿이 모양을 안 정한 슬롯의 기본값(인용구·구분선)."""
        if pinned:
            return pinned
        if slot == "quote":
            return self.quote
        if slot == "line":
            return self.line
        return None

    # -- 문서에 입히기 ------------------------------------------------------
    def apply(self, document: dict[str, Any]) -> dict[str, Any]:
        """채운 문서에 서체·색·표 팔레트·정렬을 입힌다.

        이미 값이 있는 자리는 건드리지 않는다 — 콘텐츠가 고른 형광펜 색,
        템플릿이 정한 크기가 테마보다 우선이다.
        """
        components = [self.paint(component) for component in document.get("components") or []]
        return {**document, "components": components}

    def paint(self, component: dict[str, Any]) -> dict[str, Any]:
        ctype = component.get("@ctype")
        out = dict(component)
        if ctype == "documentTitle":
            out["title"] = self.lines(out.get("title"), size=self.post, align=self.title)
        elif ctype == "text" and not self.aside(out):
            out["value"] = self.lines(out.get("value"), size=self.body, align=self.text)
        elif ctype == "text":
            out["value"] = self.lines(out.get("value"), size=self.note, align=None, color=self.muted)
        elif ctype == "quotation":
            out["value"] = self.lines(out.get("value"), size=self.body, align=None)
            if out.get("source"):
                out["source"] = self.lines(out.get("source"), size=self.note, align=None, color=self.muted)
        elif ctype == "table":
            out["rows"] = [self.row(row, index == 0) for index, row in enumerate(out.get("rows") or [])]
        elif ctype == "image":
            out["align"] = out.get("align") or self.figure
        return out

    def aside(self, component: dict[str, Any]) -> bool:
        """각주 블럭인가 — 첫 글자 노드가 각주 크기/색을 이미 들고 있으면 그렇다."""
        for paragraph in component.get("value") or []:
            for node in paragraph.get("nodes") or []:
                style = node.get("style") or {}
                if style.get("fontSizeCode") == self.note or style.get("color") == self.muted:
                    return True
                return False
        return False

    def lines(
        self,
        lines: Any,
        *,
        size: str | None,
        align: str | None,
        color: str | None = None,
    ) -> list[dict[str, Any]]:
        out = []
        for paragraph in lines or []:
            item = dict(paragraph)
            style = dict(item.get("style") or {})
            if align and align != "left" and "align" not in style:
                style["align"] = align
            if style:
                item["style"] = style
            item["nodes"] = [self.node(node, size=size, color=color) for node in item.get("nodes") or []]
            out.append(item)
        return out

    def node(self, node: Mapping[str, Any], *, size: str | None, color: str | None) -> dict[str, Any]:
        out = dict(node)
        style = dict(out.get("style") or {})
        style.setdefault("fontFamily", self.font)
        if size and not style.get("fontSizeCode"):
            style["fontSizeCode"] = size
        if not style.get("color"):
            style["color"] = color or self.ink
        out["style"] = style
        return out

    def row(self, row: Mapping[str, Any], header: bool) -> dict[str, Any]:
        cells = []
        for cell in row.get("cells") or []:
            item = dict(cell)
            if header:
                item["backgroundColor"] = self.bar
            item["value"] = self.lines(
                item.get("value"),
                size=self.body,
                align=None,
                color=self.header if header else self.cell,
            )
            if header:
                for paragraph in item["value"]:
                    for node in paragraph.get("nodes") or []:
                        node["style"] = {**(node.get("style") or {}), "bold": True}
            cells.append(item)
        return {**row, "cells": cells}

    # -- 저장·불러오기 ------------------------------------------------------
    def dump(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}

    def tojson(self, *, indent: int = 2) -> str:
        return json.dumps(self.dump(), ensure_ascii=False, indent=indent)

    def toyaml(self) -> str:
        import yaml

        return yaml.safe_dump(self.dump(), allow_unicode=True, sort_keys=False)

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        text = self.toyaml() if path.suffix.lower() in (".yaml", ".yml") else self.tojson()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def patch(self, **values: Any) -> "Theme":
        """일부 값만 바꾼 테마 — ``theme.withvalues(bodysize="fs15")``."""
        return replace(self, **values)

    @classmethod
    def read(cls, data: Mapping[str, Any], *, strict: bool = False) -> "Theme":
        allowed = {field.name for field in fields(cls)}
        unknown = set(data) - allowed
        if unknown and strict:
            raise Error(f"모르는 테마 값: {', '.join(sorted(unknown))}")
        values = {key: value for key, value in data.items() if key in allowed}
        for key in ("bold", "number"):
            if key in values and isinstance(values[key], str):
                values[key] = values[key].lower() in ("1", "true", "yes", "y")
        if "height" in values:
            values["height"] = int(values["height"])
        return cls(**values)

    @classmethod
    def load(cls, source: Any = None) -> "Theme":
        """이름 · 테마 객체 · 파일 경로 · 사전 → 테마."""
        if isinstance(source, Theme):
            return source
        if source is None:
            return cls.default()
        if isinstance(source, Mapping):
            return cls.read(source)
        text = str(source)
        if text in PRESETS:
            return cls.read(PRESETS[text])
        path = Path(text)
        if not path.exists():
            raise Error(f"테마를 찾을 수 없습니다: '{text}' — 있는 이름: {', '.join(PRESETS)}")
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if path.suffix.lower() == ".json" else __import__("yaml").safe_load(raw)
        if not isinstance(data, Mapping):
            raise Error(f"테마 파일이 사전이 아닙니다: {path}")
        return cls.read(data)

    @classmethod
    def default(cls) -> "Theme":
        """범용 기본 스타일 — 브랜딩은 ``theme.yaml`` 로 얹는다."""
        return cls()

    @classmethod
    def classic(cls) -> "Theme":
        """nanumgothic · 연한 회색 표 — 예전 블로그 기본에 가까운 모양."""
        return cls.read(PRESETS["classic"])


PRESETS: dict[str, dict[str, Any]] = {
    "default": Theme().dump(),
    "classic": {
        "name": "classic",
        "description": "nanumgothic · 무난한 회색 — 예전 블로그 기본 모양",
        "font": "nanumgothic",
        "section": "fs24",
        "head": "fs19",
        "body": "fs15",
        "note": "fs13",
        "ink": "#333333",
        "muted": "#666666",
        "tint": "#FEF3C7",
        "mark": "#333333",
        "border": "#e5e5e5",
        "bar": "#f7f7f7",
        "header": "#333333",
        "cell": "#444444",
        "height": 40,
        "quote": "quotationline",
        "line": "line5",
        "figure": "center",
        "title": "left",
        "heading": "left",
        "bold": True,
        "number": False,
        "text": "left",
    },
}

def load(source: Any = None, overrides: Mapping[str, Any] | None = None) -> Theme:
    """테마 하나 불러오고 ``overrides`` 를 덮어쓴다."""
    theme = Theme.load(source)
    if overrides:
        values = theme.dump()
        values.update({key: value for key, value in overrides.items() if value is not None})
        theme = Theme.read(values)
    return theme


def parse(items: list[str] | None) -> dict[str, Any]:
    """``["bodysize=fs15", "textcolor=#222"]`` → 사전."""
    out: dict[str, Any] = {}
    for item in items or []:
        if "=" not in item:
            raise Error(f"테마 덮어쓰기는 key=value 꼴입니다: {item!r}")
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out
