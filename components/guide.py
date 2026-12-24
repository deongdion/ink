"""지금 쓸 수 있는 것을 코드로 묻는다 — 소스나 문서를 읽지 않아도 되게.

    from components import guide
    guide()             # 전부 (사전)
    guide("content")    # 콘텐츠 사전에 넣을 수 있는 열쇠와 모양

등록부·상수에서 바로 읽으므로 문서보다 이 값이 맞다.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any

from .content import blocks, publishform, templates
from .content.registry import Registry, default
from .content.theme import PRESETS, Theme
from .content.variation import FONTS

#: 콘텐츠 사전의 열쇠 → 모양. fill() 은 여기 없는 열쇠를 쓰면 warnings 로 알린다.
CONTENT: dict[str, str] = {
    "title": "글 제목",
    "texts": '본문 칸 순서대로. "글" 또는 조각 [{"text", "style": {bold, italic, underline, strikeThrough, color, backgroundColor, fontSizeCode, align}}]. 줄바꿈 = 새 문단, "| a | b |" 표는 자동으로 표 블럭',
    "quotes": '["인용"] 또는 [{"text", "style": "defaultcenter"}]',
    "tables": '[[["머리", "머리"], ["값", "값"]]] — 첫 행이 머리글',
    "links": '[{"url"}] — 링크 카드. 제목·그림은 네이버가 채운다',
    "anchors": '[{"text", "url", "at": "first|head|middle|tail", "note": ["링크 위 문구"], "align": "center", "image": {"url"}, "display": "card"}] — 본문 속 글자 링크, card 면 링크 카드',
    "images": '[[{"url": "경로 또는 주소"}], ...] — 사진 칸마다 후보 목록, 첫 후보를 쓴다',
    "hook": "대표 사진에 얹을 문구. 미리보기에만 그려진다 — 발행하려면 사진에 직접 넣는다",
    "cover": "문구를 얹을 사진 칸 번호 (0부터)",
    "stickers": '[{"pack": "cafe_004", "seq": 3}]',
    "maps": '[{"placeId", "name", "address", "latlng": {"latitude", "longitude"}}] — map 칸 순서대로',
    "places": '{"<placeId>": {...}} — map(<placeId>) 칸이 찾는 장소',
    "hashtags": '["여행"] — 본문 끝 해시태그 줄. 발행 태그는 publish(tags=[...])',
    "anywhere": "True 면 해시태그를 글 맨 끝에 붙인다",
    "dummy": f'["조각1.jpg", ...] — dummy 한 칸에 사진 {blocks.PIECES}장',
    "hidden": '[{"src": "네이버 사진 주소"}] — 발행에서는 빠진다',
    "grids": '[{"after": 0, "rows": [...]}] — 그 본문 칸 뒤에 표',
    "textStyle": '{"size", "head", "section", ...} — 이 글만 테마와 다르게',
}
#: 등록한 블럭(cta·callout·notice)이 읽는 열쇠
CUSTOM = {"text": "cta·callout 문구", "url": "cta 링크", "lines": 'notice 줄 ["글", {"text", "url"}]', "place": "커스텀 map", "src": "커스텀 image", "rows": "커스텀 table"}


def guide(topic: str | None = None, *, registry: Registry | None = None) -> Any:
    """쓸 수 있는 블럭·모양·템플릿·콘텐츠 열쇠·발행 옵션. ``topic`` 을 주면 그 부분만."""
    from .publish.plan import VISIBILITY

    found = registry or default()
    everything: dict[str, Any] = {
        "blocks": {item["name"]: item["description"] for item in found.describe()},
        "styles": {
            "text": list(blocks.PINS),
            "quote": [f"{name}[center|right|left]" for name in publishform.QUOTES],
            "line": [f"line{number}" for number in range(1, 9)],
            "link": list(publishform.CARDS),
            "size": list(blocks.SIZES),
            "font": list(FONTS),
        },
        "templates": {item["name"]: item.get("description", "") for item in templates.names()},
        "content": {**CONTENT, **CUSTOM},
        "theme": {"presets": sorted(PRESETS), "keys": [field.name for field in fields(Theme)]},
        "publish": {
            "mode": {
                "dry": "dry=True — 브라우저를 열지 않고 계획만",
                "editor": "편집기에 넣기만 (저장 안 함)",
                "draft": "임시저장",
                "publish": "바로 발행",
                "schedule": 'schedule="YYYY-MM-DD HH:MM" 예약, 분은 10분 단위로 내림',
            },
            "visibility": [name for name in VISIBILITY if name.isascii()],
            "options": ["category", "number", "parent", "tags", "images", "theme", "font", "align", "headless", "partial"],
        },
    }
    if topic is None:
        return everything
    if topic not in everything:
        raise KeyError(f"{topic!r} — {', '.join(everything)} 중 하나")
    return everything[topic]
