"""네이버 읽기 — 블로그 id·카테고리·링크 서명(oglink)·지도 썸네일.

편집기 페이지 안에서 ``fetch`` 로 부른다(로그인 쿠키를 브라우저가 그대로 쓴다).
페이지에 넣을 JS 문자열은 :mod:`components.editor.jsbridge` 가 들고 있다.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from ..editor import jsbridge
from .plan import NotConfigured, PublishError

Call = Callable[..., Any]


def fetch_blog_id(call: Call) -> dict[str, Any]:
    data = call(jsbridge.fetch_blog_id_script()) or {}
    result = (data.get("result") if isinstance(data, Mapping) else None) or {}
    if not result.get("isLoggedIn") or not result.get("domainIdOrUserId"):
        raise NotConfigured("네이버에 로그인돼 있지 않습니다 — 세션 쿠키를 확인해 주세요", code="SESSION_MISSING")
    return {"blogId": result["domainIdOrUserId"], "nickName": result.get("nickName") or ""}


def fetch_categories(call: Call, blog_id: str) -> list[dict[str, str]]:
    data = call(jsbridge.fetch_categories_script(), blog_id) or {}
    if not data.get("isSuccess"):
        raise PublishError(f"카테고리를 읽지 못했습니다: {data.get('error') or '응답 거부'}", code="CATEGORY_NOT_FOUND")
    out = []
    for item in (data.get("result") or {}).get("mylogCategoryList") or []:
        if item.get("categoryType") == "S" or item.get("categoryNo") is None:
            continue
        out.append(
            {
                "no": str(item["categoryNo"]),
                "name": str(item.get("categoryName") or "").strip() or f"카테고리 {item['categoryNo']}",
                "parentNo": "" if item.get("parentCategoryNo") is None else str(item["parentCategoryNo"]),
            }
        )
    return out


def fetch_oglink(call: Call, blog_id: str, link: str) -> dict[str, Any]:
    data = call(jsbridge.fetch_oglink_script(), {"blogId": blog_id, "link": link}) or {}
    if data.get("error"):
        raise PublishError(f"링크 정보를 못 받았습니다: {data['error']}")
    return data


def fetch_static_map(call: Call, blog_id: str, latitude: float, longitude: float) -> str:
    data = call(jsbridge.fetch_static_map_script(), {"blogId": blog_id, "lat": latitude, "lng": longitude}) or {}
    if not data.get("url"):
        raise PublishError(f"지도 그림 주소를 못 받았습니다: {data.get('error') or '주소 없음'}")
    return str(data["url"])


def prepare_for_publish(call: Call, blog_id: str, document: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    """링크 서명·지도 그림을 채운다. 실패해도 나머지는 발행한다."""
    signs: dict[str, Any] = {}
    links = {
        str(component.get("link") or "")
        for component in document.get("components") or []
        if component.get("@ctype") == "oglink" and component.get("link")
    }
    for link in links:
        try:
            signs[link] = fetch_oglink(call, blog_id, link)
        except Exception as error:  # noqa: BLE001
            warnings.append(f"링크 카드를 뺐습니다 ({link}): {error}")
    for component in document.get("components") or []:
        if component.get("@ctype") != "placesMap" or (component.get("thumbnail") or {}).get("src"):
            continue
        places = component.get("places") or []
        if not places:
            continue
        latlng = places[0].get("latlng") or {}
        try:
            component["thumbnail"] = {
                "src": fetch_static_map(
                    call,
                    blog_id,
                    latlng.get("latitude", 0),
                    latlng.get("longitude", 0),
                ),
                "@ctype": "thumbnail",
            }
        except Exception as error:  # noqa: BLE001
            warnings.append(f"지도 그림을 못 받았습니다: {error}")
    return signs


__all__ = [
    "fetch_blog_id",
    "fetch_categories",
    "fetch_oglink",
    "fetch_static_map",
    "prepare_for_publish",
]
