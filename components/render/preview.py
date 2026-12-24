"""미리보기 — 완성 문서를 브라우저에서 바로 볼 수 있는 HTML 로 그린다.

발행 전에 모양을 눈으로 확인하는 용도다. 네이버 뷰어와 100% 같지는 않지만
블럭 순서·서체·크기·색·표·인용구·지도 자리를 그대로 보여 준다.
"""

from __future__ import annotations

import html
from typing import Any, Mapping

from ..content import blocks, publishform, tables
from ..content.theme import Theme

SIZE_PX = {
    "fs11": 11,
    "fs13": 13,
    "fs15": 15,
    "fs16": 16,
    "fs19": 19,
    "fs24": 24,
    "fs28": 28,
    "fs30": 30,
    "fs34": 34,
    "fs38": 38,
}

FONT_STACK = {
    "nanumsquare": '"NanumSquare", "NanumSquareNeo", "Malgun Gothic", sans-serif',
    "nanumgothic": '"NanumGothic", "Malgun Gothic", sans-serif',
}

LINE_HEIGHT = {"line1": 1, "line2": 2, "line3": 3, "line4": 4, "line5": 1, "line6": 2, "line7": 3, "line8": 4, "line9": 6}


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _style(style: Mapping[str, Any] | None, theme: Theme) -> str:
    style = style or {}
    css = []
    if style.get("fontFamily"):
        css.append(f"font-family:{FONT_STACK.get(str(style['fontFamily']), str(style['fontFamily']))}")
    if style.get("fontSizeCode") in SIZE_PX:
        css.append(f"font-size:{SIZE_PX[style['fontSizeCode']]}px")
    if style.get("color"):
        css.append(f"color:{style['color']}")
    if style.get("backgroundColor"):
        css.append(f"background-color:{style['backgroundColor']}")
    if style.get("bold"):
        css.append("font-weight:700")
    if style.get("italic"):
        css.append("font-style:italic")
    if style.get("underline"):
        css.append("text-decoration:underline")
    if style.get("strikeThrough"):
        css.append("text-decoration:line-through")
    return ";".join(css)


def _paragraph(paragraph: Mapping[str, Any], theme: Theme) -> str:
    align = (paragraph.get("style") or {}).get("align")
    css = f"text-align:{align};" if align else ""
    nodes = []
    for node in paragraph.get("nodes") or []:
        value = _esc(node.get("value"))
        style = _style(node.get("style"), theme)
        if value == "" and not style:
            value = "&nbsp;"
        link = (node.get("link") or {}).get("url")
        if link:
            nodes.append(
                f'<a href="{_esc(link)}" style="{style};color:#608cba;text-decoration:underline" target="_blank" rel="noreferrer">{value}</a>'
            )
        else:
            nodes.append(f'<span style="{style}">{value}</span>')
    return f'<p style="{css}">{"".join(nodes) or "&nbsp;"}</p>'


def _image(component: Mapping[str, Any], theme: Theme) -> str:
    src = str(component.get("src") or "")
    align = str(component.get("align") or theme.image_align)
    width = int(component.get("width") or 0)
    height = int(component.get("height") or 0)
    size = ""
    if width:
        size = f"width:{min(width, 936)}px;max-width:100%;height:auto;"
    if src:
        picture = f'<img src="{_esc(src)}" alt="" style="{size}border-radius:2px">'
    else:
        picture = (
            f'<div style="{size}height:{min(height or 240, 360)}px;background:#f0f2f3;border:1px dashed #dde2e6;'
            'display:flex;align-items:center;justify-content:center;color:#5f6b7b;font-size:13px">사진 자리</div>'
        )
    caption = ""
    if component.get("caption"):
        caption = f'<div style="font-size:{SIZE_PX[theme.note_size]}px;color:{theme.muted_color};margin-top:6px">{_esc(component["caption"])}</div>'
    return f'<div style="text-align:{align};margin:22px 0">{picture}{caption}</div>'


def _image_group(component: Mapping[str, Any], theme: Theme) -> str:
    cells = []
    for image in component.get("images") or []:
        src = str(image.get("src") or "")
        pct = float(image.get("widthPercentage") or 0) or 100 / max(1, len(component.get("images") or []))
        inner = (
            f'<img src="{_esc(src)}" alt="" style="width:100%;height:auto;display:block">'
            if src
            else '<div style="height:180px;background:#f0f2f3"></div>'
        )
        cells.append(f'<div style="width:{pct:.2f}%;flex:0 0 {pct:.2f}%;padding:0 1px">{inner}</div>')
    return f'<div style="display:flex;margin:22px 0;align-items:stretch">{"".join(cells)}</div>'


def _table(component: Mapping[str, Any], theme: Theme) -> str:
    rows = []
    for index, row in enumerate(component.get("rows") or []):
        cells = []
        for cell in row.get("cells") or []:
            spans = ""
            if int(cell.get("colSpan") or 1) > 1:
                spans += f' colspan="{int(cell["colSpan"])}"'
            if int(cell.get("rowSpan") or 1) > 1:
                spans += f' rowspan="{int(cell["rowSpan"])}"'
            bg = cell.get("backgroundColor") or (theme.table_header_bg if index == 0 else "#ffffff")
            width = f'width:{cell.get("width")}%;' if cell.get("width") else ""
            body = "".join(_paragraph(paragraph, theme) for paragraph in cell.get("value") or [])
            cells.append(
                f'<td{spans} style="{width}border:1px solid {theme.table_border_color};background:{bg};'
                f'padding:10px 12px;height:{theme.table_cell_height}px;vertical-align:middle">{body}</td>'
            )
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return (
        f'<table style="width:100%;border-collapse:collapse;margin:22px 0;font-size:{SIZE_PX[theme.body_size]}px">'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def _quotation(component: Mapping[str, Any], theme: Theme) -> str:
    layout = str(component.get("layout") or "quotation_line").replace("_", "-")
    align = str(component.get("align") or "left")
    body = "".join(_paragraph(paragraph, theme) for paragraph in component.get("value") or [])
    border = f"border-left:3px solid {theme.table_border_color};padding-left:16px" if "line" in layout else f"border:1px solid {theme.table_border_color};padding:16px 18px"
    return f'<blockquote style="{border};margin:24px 0;text-align:{align};background:#fbfbfb">{body}</blockquote>'


def _line(component: Mapping[str, Any], theme: Theme) -> str:
    layout = str(component.get("layout") or "line5")
    thickness = LINE_HEIGHT.get(layout, 1)
    style = "border:0;margin:28px 0;"
    if layout in ("line1", "line2", "line3", "line4"):
        style += f"border-top:{thickness}px dashed {theme.table_border_color};"
    else:
        style += f"border-top:{thickness}px solid {theme.table_border_color};"
    return f'<hr style="{style}">'


def _map(component: Mapping[str, Any], theme: Theme) -> str:
    places = component.get("places") or []
    if not places:
        return ""
    place = places[0]
    thumb = (component.get("thumbnail") or {}).get("src")
    picture = (
        f'<img src="{_esc(thumb)}" alt="" style="width:100%;height:auto;display:block;border-radius:4px">'
        if thumb
        else '<div style="height:160px;background:#f0f2f3;display:flex;align-items:center;justify-content:center;color:#5f6b7b">지도</div>'
    )
    return (
        f'<div style="border:1px solid {theme.table_border_color};border-radius:4px;overflow:hidden;margin:22px 0">'
        f"{picture}"
        f'<div style="padding:12px 14px"><div style="font-weight:700;color:{theme.text_color}">{_esc(place.get("name"))}</div>'
        f'<div style="font-size:{SIZE_PX[theme.note_size]}px;color:{theme.muted_color}">{_esc(place.get("address"))}</div></div></div>'
    )


def _oglink(component: Mapping[str, Any], theme: Theme) -> str:
    thumb = (component.get("thumbnail") or {}).get("src") if isinstance(component.get("thumbnail"), Mapping) else None
    picture = f'<img src="{_esc(thumb)}" alt="" style="width:120px;height:90px;object-fit:cover;border-radius:4px">' if thumb else ""
    return (
        f'<a href="{_esc(component.get("link"))}" target="_blank" rel="noreferrer" '
        f'style="display:flex;gap:14px;border:1px solid {theme.table_border_color};border-radius:6px;padding:12px;'
        f'margin:22px 0;text-decoration:none;color:inherit">{picture}'
        f'<div><div style="font-weight:700;color:{theme.text_color}">{_esc(component.get("title"))}</div>'
        f'<div style="font-size:{SIZE_PX[theme.note_size]}px;color:{theme.muted_color}">{_esc(component.get("domain"))}</div>'
        f'<div style="font-size:{SIZE_PX[theme.note_size]}px;color:{theme.muted_color}">{_esc(component.get("description"))}</div></div></a>'
    )


def _sticker(component: Mapping[str, Any]) -> str:
    src = (component.get("thumbnail") or {}).get("src")
    if not src:
        src = blocks.sticker_url(str(component.get("packCode") or ""), int(component.get("seq") or 0), sized=True)
    return f'<div style="text-align:center;margin:20px 0"><img src="{_esc(src)}" alt="" style="width:185px;height:auto"></div>'


def _component(component: Mapping[str, Any], theme: Theme) -> str:
    ctype = component.get("@ctype")
    if ctype == "documentTitle":
        title = "".join(_paragraph(paragraph, theme) for paragraph in component.get("title") or [])
        background = ""
        image = ((component.get("background") or {}).get("image") or {}).get("src")
        if image:
            background = f'background-image:linear-gradient(rgba(0,0,0,.35),rgba(0,0,0,.35)),url("{_esc(image)}");background-size:cover;background-position:center;color:#fff;padding:48px 24px;border-radius:6px;'
        return f'<h1 style="font-size:30px;line-height:1.35;margin:0 0 28px;{background}">{title}</h1>'
    if ctype == "text":
        return f'<div style="margin:0 0 18px">{"".join(_paragraph(p, theme) for p in component.get("value") or [])}</div>'
    if ctype == "image":
        return _image(component, theme)
    if ctype == "imageGroup":
        return _image_group(component, theme)
    if ctype == "imageStrip":
        return _image_group(component, theme)
    if ctype == "table":
        return _table(component, theme)
    if ctype == "quotation":
        return _quotation(component, theme)
    if ctype == "horizontalLine":
        return _line(component, theme)
    if ctype == "placesMap":
        return _map(component, theme)
    if ctype == "oglink":
        return _oglink(component, theme)
    if ctype == "sticker":
        return _sticker(component)
    return ""


def render_body(document: Mapping[str, Any], theme: Theme | None = None) -> str:
    theme = theme or Theme.default()
    parts = []
    for component in document.get("components") or []:
        if component.get("@ctype") == "documentTitle":
            continue
        parts.append(_component(component, theme))
    return "\n".join(part for part in parts if part)


def preview_html(
    document: Mapping[str, Any],
    *,
    theme: Theme | str | Mapping[str, Any] | None = None,
    title: str | None = None,
    max_width: int = 760,
) -> str:
    """문서 전체를 HTML 한 장으로 — 브라우저에서 열면 글이 보인다."""
    theme_obj = theme if isinstance(theme, Theme) else Theme.load(theme)
    heading = title
    if heading is None:
        for component in document.get("components") or []:
            if component.get("@ctype") == "documentTitle":
                heading = "".join(
                    str(node.get("value") or "")
                    for paragraph in component.get("title") or []
                    for node in paragraph.get("nodes") or []
                )
                break
    body = render_body(document, theme_obj)
    font = FONT_STACK.get(theme_obj.font_family, theme_obj.font_family)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(heading or "미리보기")}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin:0; background:#f5f6f7; color:{theme_obj.text_color};
         font-family:{font}; -webkit-font-smoothing:antialiased; }}
  .page {{ max-width:{max_width}px; margin:0 auto; background:#fff; padding:40px 28px 64px;
           box-shadow:0 1px 3px rgba(0,0,0,.06); }}
  .page h1 {{ font-family:{font}; }}
  p {{ margin:0 0 12px; line-height:1.72; word-break:keep-all; }}
  a {{ color:#608cba; }}
  .note {{ margin-top:40px; padding-top:16px; border-top:1px solid {theme_obj.table_border_color};
           font-size:12px; color:{theme_obj.muted_color}; }}
</style>
</head>
<body>
<div class="page">
<h1 style="font-size:30px;line-height:1.35;margin:0 0 28px">{_esc(heading or "")}</h1>
{body}
<div class="note">nbcomponents 미리보기 · 테마 {_esc(theme_obj.name)} · 실제 발행 화면과 조금 다를 수 있어요.</div>
</div>
</body>
</html>
"""


def write_preview(document: Mapping[str, Any], path: str, **options: Any) -> str:
    """미리보기 HTML 을 파일로 쓴다."""
    from pathlib import Path

    html_text = preview_html(document, **options)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_text, encoding="utf-8")
    return str(target)


def summary(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """블럭 목록 요약 — 무엇이 들어갔는지 한눈에."""
    out = []
    for index, component in enumerate(document.get("components") or []):
        ctype = component.get("@ctype")
        text = ""
        if ctype == "text":
            text = " ".join(
                "".join(str(node.get("value") or "") for node in paragraph.get("nodes") or [])
                for paragraph in component.get("value") or []
            ).strip()
        elif ctype == "documentTitle":
            text = "".join(
                str(node.get("value") or "")
                for paragraph in component.get("title") or []
                for node in paragraph.get("nodes") or []
            )
        elif ctype == "quotation":
            text = " ".join(
                "".join(str(node.get("value") or "") for node in paragraph.get("nodes") or [])
                for paragraph in component.get("value") or []
            )
        elif ctype == "table":
            text = " / ".join(" | ".join(row) for row in tables.rows_of(component)[:2])
        elif ctype == "image":
            text = str(component.get("src") or "(사진 없음)")
        out.append({"index": index, "type": ctype, "id": component.get("id"), "text": text[:120]})
    return out


__all__ = ["preview_html", "render_body", "write_preview", "summary", "publishform"]
