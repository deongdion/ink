"""블로그 카테고리 — 글을 넣을 자리(분류)를 번호·부모와 함께 읽는다.

``https://m.blog.naver.com/api/blogs/{blogId}/category-list`` 는 공개 블로그면
로그인 없이도 열린다. 이웃공개·비공개 블로그는 세션(``storagestate`` 또는
``NID_AUT``/``NID_SES`` 쿠키)을 함께 보낸다.

응답의 ``mylogCategoryList`` 에는 글을 쓸 수 있는 분류가 ``categoryType="B"`` 로
온다. ``categoryType="S"`` 는 블로그 주인이 숨긴 분류라 뺀다. 이름이 겹치는
하위 분류(예: ``항공권 정보 > 아시아`` 와 ``여행지 소개 > 아시아``)를 구분할 수
있게 ``parentNo``·``parentName``·``path`` 를 항상 같이 돌려준다.

    from components import Blog
    categories = Blog().categories()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from . import net
from .errors import CATEGORYNOTFOUND, ComponentError

CATEGORYAPI = "https://m.blog.naver.com/api/blogs/{blogid}/category-list"
SOURCE = "m.blog.naver.com"
FETCH = Callable[..., str]


class CategoryError(ComponentError):
    """카테고리를 읽지 못했을 때."""

    code = CATEGORYNOTFOUND
    exitcode = 1

    def __init__(self, message: str, *, status: int = 0, code: str | None = None) -> None:
        super().__init__(message, status=status if status else None, code=code)


@dataclass
class Category:
    """분류 하나 — 번호·이름·부모와 트리 자리."""

    no: str
    name: str
    parentno: str = ""
    parentname: str = ""
    openyn: bool = True
    postcount: int = 0
    categorytype: str = "B"
    blocked: bool = False
    newpost: bool = False
    depth: int = 0
    path: str = ""
    children: list["Category"] = field(default_factory=list)

    def todict(self) -> dict[str, Any]:
        return {
            "no": self.no,
            "name": self.name,
            "parentNo": self.parentno,
            "parentName": self.parentname,
            "depth": self.depth,
            "path": self.path,
            "openYn": self.openyn,
            "postCount": self.postcount,
            "categoryType": self.categorytype,
            "blocked": self.blocked,
            "newPost": self.newpost,
        }

    def totree(self) -> dict[str, Any]:
        out = self.todict()
        out["children"] = [child.totree() for child in self.children]
        return out


def parsecategories(payload: Mapping[str, Any] | str) -> list[Category]:
    """``category-list`` 응답 → 평면 분류 목록(부모 이름·깊이·경로 채움)."""
    data: Any = payload if isinstance(payload, Mapping) else net.parsejson(str(payload))
    if not isinstance(data, Mapping):
        raise CategoryError("카테고리 응답이 사전이 아닙니다")
    if data.get("isSuccess") is False:
        raise CategoryError("네이버가 카테고리를 내주지 않았습니다 — 블로그 아이디와 공개 범위를 확인해 주세요")
    result = data.get("result")
    if not isinstance(result, Mapping):
        raise CategoryError("카테고리 응답에 result 가 없습니다")

    byno: dict[str, Category] = {}
    order: list[str] = []
    for item in result.get("mylogCategoryList") or []:
        if not isinstance(item, Mapping):
            continue
        if item.get("categoryType") == "S" or item.get("categoryNo") in (None, ""):
            continue
        no = str(item.get("categoryNo"))
        parent = item.get("parentCategoryNo")
        parentno = "" if parent in (None, "", 0, "0") else str(parent)
        try:
            postcount = int(item.get("postCnt") or 0)
        except (TypeError, ValueError):
            postcount = 0
        category = Category(
            no=no,
            name=str(item.get("categoryName") or "").strip() or f"카테고리 {no}",
            parentno=parentno,
            openyn=bool(item.get("openYN", True)),
            postcount=postcount,
            categorytype=str(item.get("categoryType") or "B"),
            blocked=bool(item.get("categoryBlocked")),
            newpost=bool(item.get("newPostExist")),
        )
        byno[no] = category
        order.append(no)

    for no in order:
        category = byno[no]
        parent = byno.get(category.parentno)
        if parent is None:
            # 부모가 숨김(S)이거나 목록에 없다 — 뿌리로 둔다.
            category.parentno = ""
            category.depth = 0
            category.path = category.name
            continue
        category.parentname = parent.name
        depth = 0
        node = parent
        seen = {category.no}
        while node is not None and node.no not in seen:
            seen.add(node.no)
            depth += 1
            node = byno.get(node.parentno)
        category.depth = depth
        category.path = f"{parent.path} > {category.name}" if parent.path else category.name

    for no in order:
        category = byno[no]
        if category.parentno:
            byno[category.parentno].children.append(category)
    return [byno[no] for no in order]


def categoryresult(blogid: str, payload: Mapping[str, Any] | str) -> dict[str, Any]:
    """응답 → ``{blogId, count, postCount, flat, tree}``."""
    flat = parsecategories(payload)
    data: Any = payload if isinstance(payload, Mapping) else net.parsejson(str(payload))
    result = (data or {}).get("result") if isinstance(data, Mapping) else {}
    total = (result or {}).get("mylogPostCount")
    return {
        "source": SOURCE,
        "blogId": blogid,
        "count": len(flat),
        "postCount": int(total) if isinstance(total, int) else None,
        "flat": [category.todict() for category in flat],
        "tree": [category.totree() for category in flat if not category.parentno],
    }


def fetchcategories(
    blogid: str,
    *,
    storagestate: Mapping[str, Any] | str | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """블로그 분류를 읽는다 — 공개 블로그는 세션 없이도 된다."""
    blogid = str(blogid or "").strip()
    if not blogid:
        raise CategoryError("블로그 아이디가 비었습니다")
    url = CATEGORYAPI.format(blogid=net.quote(blogid))
    headers = {
        "Referer": f"https://m.blog.naver.com/{blogid}",
        "Accept": net.ACCEPTJSON,
        "User-Agent": net.UAMOBILE,
    }
    cookievalue = net.cookieheader(cookies=cookies, cookie=cookie, storagestate=storagestate)
    fetch = fetcher or net.fetchtext
    try:
        text = fetch(url, headers=headers, cookie=cookievalue, timeout=timeout)
    except net.NetError as error:
        if error.status in (401, 403):
            raise CategoryError(
                "이 블로그의 카테고리는 로그인해야 열립니다 — 세션(확장 전달 또는 --storage-state)을 주세요",
                status=error.status,
            ) from error
        if error.status == 404:
            raise CategoryError(f"블로그를 찾지 못했습니다: {blogid}", status=error.status) from error
        raise CategoryError(str(error), status=error.status) from error
    return categoryresult(blogid, text)


def flatnames(result: Mapping[str, Any]) -> list[str]:
    """``path`` 목록 — 사람이 읽는 요약."""
    return [str(item.get("path") or item.get("name")) for item in result.get("flat") or []]


def summarylines(result: Mapping[str, Any]) -> str:
    """사람이 읽는 한눈 요약."""
    lines = [f"카테고리 {result.get('count', 0)}개 (글 {result.get('postCount') or '?'}개)"]
    for item in result.get("flat") or []:
        indent = "  " * int(item.get("depth") or 0)
        lines.append(f"{indent}- {item.get('name')} ({item.get('no')}) · 글 {item.get('postCount', 0)}")
    return "\n".join(lines)
