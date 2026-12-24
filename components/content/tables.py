"""네이버 표 — 마크다운 표 변환과 스마트에디터 ONE 표 모델.

표 모델은 Aside 실측(2026-11-03)을 따른다::

    table → rows[](tableRow) → cells[](tableCell) → value[](paragraph) → nodes[](textNode)

셀 ``width`` 는 표 폭 대비 %, 배경색은 셀의 ``backgroundColor``(소문자 hex).
id 는 빼도 편집기가 발급하지만 미리보기·문서 일관성을 위해 붙인다.
"""

from __future__ import annotations

import re
from typing import Any

MINCOLS, MAXCOLS = 2, 6
MINROWS, MAXROWS = 2, 12
MAXCELL = 80
#: 머리글 행 배경 — 네이버 표 프리셋(table_layout1) 머리글과 같은 연회색
HEADERBG = "#f7f7f7"
#: 안내 박스(body) 배경 — 테두리만 두고 배경은 비운다
BOXBG = ""

BOLD = re.compile(r"\*\*(.+?)\*\*")
#: 값을 모른다는 표시 — 첫 칸(이름) 말고 전부 이것뿐인 행은 표에 둘 이유가 없다
UNKNOWN = re.compile(
    r"^(확인\s*(되지|안\s*됨|불가|필요)|정보\s*없음|알\s*수\s*없음|미확인|모름|없음|-|—|n/?a|\?)[^0-9]{0,8}$",
    re.I,
)
ROW = re.compile(r"^\s*\|.*\|\s*$")
RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def makecell(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:MAXCELL]


def normalizerows(raw: Any) -> list[list[str]] | None:
    """행 목록을 직사각형으로 맞춘다. 표라고 할 수 없으면 ``None``."""
    if not isinstance(raw, list):
        return None
    rows = [[makecell(c) for c in row][:MAXCOLS] for row in raw if isinstance(row, list)]
    rows = [row for row in rows if any(row)]
    if rows:
        head, body = rows[0], rows[1:]
        body = [row for row in body if any(cell and not UNKNOWN.match(cell) for cell in row[1:])]
        rows = ([head] + body)[:MAXROWS]
    if len(rows) < MINROWS:
        return None
    width = max(len(row) for row in rows)
    if width < MINCOLS:
        return None
    return [row + [""] * (width - len(row)) for row in rows]


def splitrow(line: str) -> list[str]:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") else inner
    return [part.strip() for part in inner.split("|")]


def splitmarkdown(text: str) -> tuple[str, list[list[list[str]]]]:
    """본문에서 마크다운 표 덩어리를 떼어 낸다 → ``(남은 본문, 표들)``.

    본문에 ``| a | b |`` 를 그대로 두면 기호가 글자로 발행된다. 표로 바꿀 수 있는
    덩어리만 떼고, 표가 아닌 줄(파이프가 든 문장)은 그대로 둔다.
    """
    if "|" not in text:
        return text, []
    lines = text.split("\n")
    kept: list[str] = []
    tables: list[list[list[str]]] = []
    i = 0
    while i < len(lines):
        if ROW.match(lines[i]):
            j = i
            block: list[str] = []
            while j < len(lines) and (ROW.match(lines[j]) or RULE.match(lines[j])):
                block.append(lines[j])
                j += 1
            rows = normalizerows([splitrow(line) for line in block if not RULE.match(line)])
            if rows:
                tables.append(rows)
                i = j
                continue
        kept.append(lines[i])
        i += 1
    rest = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    return rest, tables


def makenodes(cellid: str, text: str, bold: bool) -> list[dict[str, Any]]:
    """셀 글자 — ``**굵게**`` 표시는 굵은 조각으로, 머리글은 통째로 굵게."""
    nodes: list[dict[str, Any]] = []
    cursor = 0
    parts: list[tuple[str, bool]] = []
    for match in BOLD.finditer(text):
        if match.start() > cursor:
            parts.append((text[cursor:match.start()], bold))
        parts.append((match.group(1), True))
        cursor = match.end()
    parts.append((text[cursor:], bold))
    for value, strong in parts:
        if not value:
            continue
        node: dict[str, Any] = {"id": f"{cellid}-n{len(nodes)}", "value": value, "@ctype": "textNode"}
        if strong:
            node["style"] = {"bold": True, "@ctype": "nodeStyle"}
        nodes.append(node)
    return nodes or [{"id": f"{cellid}-n0", "value": "", "@ctype": "textNode"}]


def component(
    blockid: str,
    rows: list[list[str]],
    header: bool = True,
    *,
    headerbg: str = HEADERBG,
    headercolor: str | None = None,
    cellcolor: str | None = None,
) -> dict[str, Any]:
    """행·열 → 네이버 표 컴포넌트. 첫 행은 머리글(연회색 + 굵게).

    ``headercolor`` · ``cellcolor`` 는 글자 노드의 ``color`` 로 실린다
    (발행할 때 ``fontColor`` 로 바뀌는 값 — publishform.tonaverstylekeys).
    """
    columns = max(len(row) for row in rows)
    width = round(100 / columns, 2)
    outrows = []
    for r, row in enumerate(rows):
        cells = []
        for c, text in enumerate(row):
            cellid = f"{blockid}-r{r}c{c}"
            ishead = header and r == 0
            nodes = makenodes(cellid, text, ishead)
            color = headercolor if ishead else cellcolor
            if color:
                for node in nodes:
                    node["style"] = {**(node.get("style") or {}), "color": color}
            cell: dict[str, Any] = {
                "id": cellid,
                "colSpan": 1,
                "rowSpan": 1,
                "width": width,
                "value": [{"id": f"{cellid}-p", "nodes": nodes, "@ctype": "paragraph"}],
                "@ctype": "tableCell",
            }
            if ishead:
                cell["backgroundColor"] = headerbg
            cells.append(cell)
        outrows.append({"id": f"{blockid}-r{r}", "cells": cells, "@ctype": "tableRow"})
    return {
        "id": blockid,
        "layout": "default",
        "width": 100,
        "columnCount": columns,
        "rows": outrows,
        "@ctype": "table",
    }


def box(blockid: str, title: str, lines: list[dict[str, str]]) -> dict[str, Any]:
    """안내 박스 — 테두리 있는 1열 표.

    제목이 있으면 첫 행 = 제목(연회색·굵게·가운데). 다음 행 = 셀 하나에 줄마다
    문단 하나(가운데). 주소가 있는 줄은 글자 노드에
    ``link: {url, "@ctype": "urlLink"}`` — 네이버가 받는 링크 모양은 이것 하나다
    (``tel:`` 도 받는다).
    """

    def paragraph(cellid: str, index: int, text: str, url: str = "", bold: bool = False) -> dict[str, Any]:
        node: dict[str, Any] = {"id": f"{cellid}-p{index}-n", "value": text, "@ctype": "textNode"}
        if bold:
            node["style"] = {"bold": True, "@ctype": "nodeStyle"}
        if url:
            node["link"] = {"url": url, "@ctype": "urlLink"}
        return {"id": f"{cellid}-p{index}", "nodes": [node], "style": {"align": "center"}, "@ctype": "paragraph"}

    def row(r: int, value: list[dict[str, Any]], head: bool) -> dict[str, Any]:
        cell: dict[str, Any] = {
            "id": f"{blockid}-r{r}c0",
            "colSpan": 1,
            "rowSpan": 1,
            "width": 100,
            "value": value,
            "@ctype": "tableCell",
        }
        if head:
            cell["backgroundColor"] = HEADERBG
        return {"id": f"{blockid}-r{r}", "cells": [cell], "@ctype": "tableRow"}

    rows = []
    if title:
        rows.append(row(0, [paragraph(f"{blockid}-r0c0", 0, title, bold=True)], True))
    bodyid = f"{blockid}-r{len(rows)}c0"
    body = [paragraph(bodyid, i, line["text"], line.get("url") or "") for i, line in enumerate(lines)]
    rows.append(row(len(rows), body, False))
    return {"id": blockid, "layout": "default", "width": 100, "columnCount": 1, "rows": rows, "@ctype": "table"}


def blank(blockid: str) -> dict[str, Any]:
    """빈 표 — 3열 3행(템플릿에서 표 자리를 만들 때)."""
    return component(blockid, [["", "", ""] for unused in range(3)])


def rowsof(table: dict[str, Any]) -> list[list[str]]:
    """표 컴포넌트 → 셀 글자 행렬 (미리보기·역설계용)."""
    out = []
    for row in table.get("rows") or []:
        line = []
        for cell in row.get("cells") or []:
            text = " ".join(
                "".join(node.get("value", "") for node in paragraph.get("nodes") or [])
                for paragraph in cell.get("value") or []
            ).strip()
            line.append(text)
        out.append(line)
    return out
