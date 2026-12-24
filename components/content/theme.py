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
색·강조 하이라이트·표 머리글/테두리 색·인용구/구분선 모양을 ``theme.yaml`` 에 적으면 된다
(맞추는 순서는 ``PICKLE.md`` 의 '내 브랜딩 맞추기').

바꾸는 길은 셋이다 — 무엇이든 같은 결과가 된다.

* Python: ``Theme(font_family="nanumgothic", body_size="fs15")``
* 파일:   ``Theme.load("theme.yaml")`` (YAML/JSON)
* CLI:    ``--theme classic`` · ``--theme theme.yaml`` · ``--theme-override body_size=fs15``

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

    code = "TEMPLATE_INVALID"
    exit_code = 2


@dataclass(frozen=True)
class Theme:
    """글의 모양. 값 하나하나가 문서 모델의 한 자리에 대응한다."""

    name: str = "default"
    description: str = "네이버 스마트에디터 ONE 기본에 가까운 무난한 스타일"
    # 서체
    font_family: str = "nanumsquare"
    # 크기 (SE 글자 크기 코드)
    post_title_size: str | None = None  # 문서 제목 — None 이면 편집기 기본
    title_size: str = "fs24"  # 본문 속 섹션 제목
    head_size: str = "fs19"  # 소제목
    body_size: str = "fs15"
    note_size: str = "fs13"
    tiny_size: str = "fs11"  # 빈 줄
    # 색
    text_color: str = "#000000"
    muted_color: str = "#666666"
    highlight_bg: str = "#fff3c4"
    highlight_color: str = "#000000"
    strong_color: str = "#2563eb"  # **강조**
    # 표
    table_border_color: str = "#e5e5e5"
    table_header_bg: str = "#f2f2f2"
    table_header_color: str = "#000000"
    table_cell_color: str = "#333333"
    table_cell_height: int = 40
    # 레이아웃
    quote_layout: str = "default_center"
    line_layout: str = "line5"
    image_align: str = "center"
    title_align: str = "left"
    heading_align: str = "left"
    heading_bold: bool = True
    heading_number: bool = False
    body_align: str = "left"
    link_size: str | None = None
    link_color: str | None = None

    # -- 검증 --------------------------------------------------------------
    def __post_init__(self) -> None:
        for field in ("post_title_size", "title_size", "head_size", "body_size", "note_size", "tiny_size", "link_size"):
            value = getattr(self, field)
            if value is not None and value not in blocks.HEAD_SIZES:
                raise ThemeError(f"{field} 는 {', '.join(blocks.HEAD_SIZES)} 중 하나입니다: {value!r}")
        for field in (
            "text_color",
            "muted_color",
            "highlight_bg",
            "highlight_color",
            "strong_color",
            "table_border_color",
            "table_header_bg",
            "table_header_color",
            "table_cell_color",
            "link_color",
        ):
            value = getattr(self, field)
            if value is not None and not COLOR.match(str(value)):
                raise ThemeError(f"{field} 는 #rgb 또는 #rrggbb 색입니다: {value!r}")
        for field in ("title_align", "heading_align", "body_align", "image_align"):
            value = getattr(self, field)
            if value not in ALIGNS:
                raise ThemeError(f"{field} 는 {', '.join(ALIGNS)} 중 하나입니다: {value!r}")
        if self.table_cell_height <= 0:
            raise ThemeError("table_cell_height 는 1 이상이어야 합니다")

    # -- 템플릿에 넘기는 값 -------------------------------------------------
    @property
    def text_style(self) -> dict[str, Any]:
        """채우기 엔진이 읽는 ``textStyle`` — 소제목·섹션·본문 크기와 서체."""
        return {
            "fontSize": self.body_size,
            "fontFamily": self.font_family,
            "align": self.body_align,
            "headingSize": self.head_size,
            "headingBold": "1" if self.heading_bold else "0",
            "headingAlign": self.heading_align,
            "headingNumber": "1" if self.heading_number else "0",
            "sectionSize": self.title_size,
            "sectionBold": "1",
            "sectionAlign": self.heading_align,
            "noteSize": self.note_size,
            "noteColor": self.muted_color,
        }

    @property
    def note_marks(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """``==형광펜==`` · ``++제목++`` · ``**강조**`` 의 색을 테마에 맞춘다."""
        return (
            ("++", {"fontSizeCode": self.note_size, "color": self.text_color, "bold": True}),
            ("==", {"backgroundColor": self.highlight_bg, "color": self.highlight_color, "bold": True}),
            ("**", {"color": self.strong_color, "bold": True}),
        )

    def pinned(self, slot: str, pinned: str | None) -> str | None:
        """템플릿이 모양을 안 정한 슬롯의 기본값(인용구·구분선)."""
        if pinned:
            return pinned
        if slot == "quote":
            return self.quote_layout
        if slot == "line":
            return self.line_layout
        return None

    # -- 문서에 입히기 ------------------------------------------------------
    def apply(self, document: dict[str, Any]) -> dict[str, Any]:
        """채운 문서에 서체·색·표 팔레트·정렬을 입힌다.

        이미 값이 있는 자리는 건드리지 않는다 — 콘텐츠가 고른 형광펜 색,
        템플릿이 정한 크기가 테마보다 우선이다.
        """
        components = [self._component(component) for component in document.get("components") or []]
        return {**document, "components": components}

    def _component(self, component: dict[str, Any]) -> dict[str, Any]:
        ctype = component.get("@ctype")
        out = dict(component)
        if ctype == "documentTitle":
            out["title"] = self._paragraphs(out.get("title"), size=self.post_title_size, align=self.title_align)
        elif ctype == "text" and not self._is_note(out):
            out["value"] = self._paragraphs(out.get("value"), size=self.body_size, align=self.body_align)
        elif ctype == "text":
            out["value"] = self._paragraphs(out.get("value"), size=self.note_size, align=None, color=self.muted_color)
        elif ctype == "quotation":
            out["value"] = self._paragraphs(out.get("value"), size=self.body_size, align=None)
            if out.get("source"):
                out["source"] = self._paragraphs(out.get("source"), size=self.note_size, align=None, color=self.muted_color)
        elif ctype == "table":
            out["rows"] = [self._row(row, index == 0) for index, row in enumerate(out.get("rows") or [])]
        elif ctype == "image":
            out["align"] = out.get("align") or self.image_align
        return out

    def _is_note(self, component: dict[str, Any]) -> bool:
        """각주 블럭인가 — 첫 글자 노드가 각주 크기/색을 이미 들고 있으면 그렇다."""
        for paragraph in component.get("value") or []:
            for node in paragraph.get("nodes") or []:
                style = node.get("style") or {}
                if style.get("fontSizeCode") == self.note_size or style.get("color") == self.muted_color:
                    return True
                return False
        return False

    def _paragraphs(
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
            item["nodes"] = [self._node(node, size=size, color=color) for node in item.get("nodes") or []]
            out.append(item)
        return out

    def _node(self, node: Mapping[str, Any], *, size: str | None, color: str | None) -> dict[str, Any]:
        out = dict(node)
        style = dict(out.get("style") or {})
        style.setdefault("fontFamily", self.font_family)
        if size and not style.get("fontSizeCode"):
            style["fontSizeCode"] = size
        if not style.get("color"):
            style["color"] = color or self.text_color
        out["style"] = style
        return out

    def _row(self, row: Mapping[str, Any], header: bool) -> dict[str, Any]:
        cells = []
        for cell in row.get("cells") or []:
            item = dict(cell)
            if header:
                item["backgroundColor"] = self.table_header_bg
            item["value"] = self._paragraphs(
                item.get("value"),
                size=self.body_size,
                align=None,
                color=self.table_header_color if header else self.table_cell_color,
            )
            if header:
                for paragraph in item["value"]:
                    for node in paragraph.get("nodes") or []:
                        node["style"] = {**(node.get("style") or {}), "bold": True}
            cells.append(item)
        return {**row, "cells": cells}

    # -- 저장·불러오기 ------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def to_yaml(self) -> str:
        import yaml

        return yaml.safe_dump(self.to_dict(), allow_unicode=True, sort_keys=False)

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        text = self.to_yaml() if path.suffix.lower() in (".yaml", ".yml") else self.to_json()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def with_values(self, **values: Any) -> "Theme":
        """일부 값만 바꾼 테마 — ``theme.with_values(body_size="fs15")``."""
        return replace(self, **values)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, strict: bool = False) -> "Theme":
        allowed = {field.name for field in fields(cls)}
        unknown = set(data) - allowed
        if unknown and strict:
            raise ThemeError(f"모르는 테마 값: {', '.join(sorted(unknown))}")
        values = {key: value for key, value in data.items() if key in allowed}
        for key in ("heading_bold", "heading_number"):
            if key in values and isinstance(values[key], str):
                values[key] = values[key].lower() in ("1", "true", "yes", "y")
        if "table_cell_height" in values:
            values["table_cell_height"] = int(values["table_cell_height"])
        return cls(**values)

    @classmethod
    def load(cls, source: Any = None) -> "Theme":
        """이름 · 테마 객체 · 파일 경로 · 사전 → 테마."""
        if isinstance(source, Theme):
            return source
        if source is None:
            return cls.default()
        if isinstance(source, Mapping):
            return cls.from_dict(source)
        text = str(source)
        if text in PRESETS:
            return cls.from_dict(PRESETS[text])
        path = Path(text)
        if not path.exists():
            raise ThemeError(f"테마를 찾을 수 없습니다: '{text}' — 있는 이름: {', '.join(PRESETS)}")
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if path.suffix.lower() == ".json" else __import__("yaml").safe_load(raw)
        if not isinstance(data, Mapping):
            raise ThemeError(f"테마 파일이 사전이 아닙니다: {path}")
        return cls.from_dict(data)

    @classmethod
    def default(cls) -> "Theme":
        """범용 기본 스타일 — 브랜딩은 ``theme.yaml`` 로 얹는다."""
        return cls()

    @classmethod
    def classic(cls) -> "Theme":
        """nanumgothic · 연한 회색 표 — 예전 블로그 기본에 가까운 모양."""
        return cls.from_dict(PRESETS["classic"])


PRESETS: dict[str, dict[str, Any]] = {
    "default": Theme().to_dict(),
    "classic": {
        "name": "classic",
        "description": "nanumgothic · 무난한 회색 — 예전 블로그 기본 모양",
        "font_family": "nanumgothic",
        "title_size": "fs24",
        "head_size": "fs19",
        "body_size": "fs15",
        "note_size": "fs13",
        "text_color": "#333333",
        "muted_color": "#666666",
        "highlight_bg": "#FEF3C7",
        "highlight_color": "#333333",
        "table_border_color": "#e5e5e5",
        "table_header_bg": "#f7f7f7",
        "table_header_color": "#333333",
        "table_cell_color": "#444444",
        "table_cell_height": 40,
        "quote_layout": "quotation_line",
        "line_layout": "line5",
        "image_align": "center",
        "title_align": "left",
        "heading_align": "left",
        "heading_bold": True,
        "heading_number": False,
        "body_align": "left",
    },
}

def load_theme(source: Any = None, overrides: Mapping[str, Any] | None = None) -> Theme:
    """테마 하나 불러오고 ``overrides`` 를 덮어쓴다(CLI 의 ``--theme-override``)."""
    theme = Theme.load(source)
    if overrides:
        values = theme.to_dict()
        values.update({key: value for key, value in overrides.items() if value is not None})
        theme = Theme.from_dict(values)
    return theme


def parse_override(items: list[str] | None) -> dict[str, Any]:
    """``["body_size=fs15", "text_color=#222"]`` → 사전."""
    out: dict[str, Any] = {}
    for item in items or []:
        if "=" not in item:
            raise ThemeError(f"--theme-override 는 key=value 꼴입니다: {item!r}")
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out
