from __future__ import annotations

import json

import pytest

from components import net
from components.categories import (
    Error,
    shape,
    fetch,
    names,
    parse,
    lines,
)

PAYLOAD = {
    "isSuccess": True,
    "result": {
        "mylogPostCount": 42,
        "mylogCategoryList": [
            {"categoryNo": 1, "categoryName": "여행 준비", "parentCategoryNo": None, "categoryType": "B", "openYN": True, "postCnt": 10},
            {"categoryNo": 24, "categoryName": "출국 준비", "parentCategoryNo": 1, "categoryType": "B", "openYN": True, "postCnt": 3},
            {"categoryNo": 12, "categoryName": "항공권 정보", "parentCategoryNo": None, "categoryType": "B", "openYN": True, "postCnt": 7},
            {"categoryNo": 14, "categoryName": "아시아", "parentCategoryNo": 12, "categoryType": "B", "openYN": True, "postCnt": 5},
            {"categoryNo": 10, "categoryName": "여행지 소개", "parentCategoryNo": None, "categoryType": "B", "openYN": False, "postCnt": 0},
            {"categoryNo": 13, "categoryName": "아시아", "parentCategoryNo": 10, "categoryType": "B", "openYN": True, "postCnt": 0},
            {"categoryNo": 99, "categoryName": "숨긴 분류", "parentCategoryNo": None, "categoryType": "S", "openYN": True, "postCnt": 1},
            {"categoryNo": None, "categoryName": "번호 없음", "parentCategoryNo": None, "categoryType": "B", "openYN": True, "postCnt": 0},
            {"categoryNo": 30, "categoryName": "고아 분류", "parentCategoryNo": 777, "categoryType": "B", "openYN": True, "postCnt": 2},
        ],
    },
}


def testinformation() -> None:
    flat = parse(PAYLOAD)
    assert [item.no for item in flat] == ["1", "24", "12", "14", "10", "13", "30"]
    child = next(item for item in flat if item.no == "24")
    assert (child.parent, child.ancestor, child.depth) == ("1", "여행 준비", 1)
    assert child.path == "여행 준비 > 출국 준비"


def testcontact() -> None:
    flat = parse(PAYLOAD)
    asia = [item for item in flat if item.name == "아시아"]
    assert len(asia) == 2
    assert {item.ancestor for item in asia} == {"항공권 정보", "여행지 소개"}
    assert {item.no for item in asia} == {"14", "13"}


def testparent() -> None:
    flat = parse(PAYLOAD)
    assert all(item.type != "S" for item in flat)
    orphan = next(item for item in flat if item.no == "30")
    assert orphan.parent == "" and orphan.depth == 0 and orphan.path == "고아 분류"


def testtotal() -> None:
    result = shape("myblog", PAYLOAD)
    assert result["count"] == 7
    assert result["posts"] == 42
    roots = {node["name"]: node for node in result["tree"]}
    assert set(roots) == {"여행 준비", "항공권 정보", "여행지 소개", "고아 분류"}
    assert roots["항공권 정보"]["children"][0]["ancestor"] == "항공권 정보"
    assert names(result)[1] == "여행 준비 > 출국 준비"


def testindent() -> None:
    text = lines(shape("myblog", PAYLOAD))
    assert "카테고리 7개" in text
    assert "  - 출국 준비 (24)" in text


def testbusiness() -> None:
    seen: dict[str, object] = {}

    def fake(url: str, **kwargs: object) -> str:
        seen["url"] = url
        seen["headers"] = kwargs.get("headers")
        seen["cookie"] = kwargs.get("cookie")
        return json.dumps(PAYLOAD, ensure_ascii=False)

    result = fetch(
        "my blog",
        state={"cookies": [{"name": "NID_AUT", "value": "abc", "domain": ".naver.com", "expires": -1}]},
        fetcher=fake,
    )
    assert seen["url"] == "https://m.blog.naver.com/api/blogs/my%20blog/category-list"
    assert seen["headers"]["Referer"] == "https://m.blog.naver.com/my blog"
    assert seen["cookie"] == "NID_AUT=abc"
    assert result["count"] == 7


def testonline() -> None:
    def fake(url: str, **kwargs: object) -> str:
        return ")]}',\n" + json.dumps(PAYLOAD, ensure_ascii=False)

    assert fetch("myblog", fetcher=fake)["blog"] == "myblog"


def testservices() -> None:
    def fake(url: str, **kwargs: object) -> str:
        raise net.Error("HTTP 404", status=404)

    with pytest.raises(Error) as caught:
        fetch("nobody", fetcher=fake)
    assert "찾지 못했습니다" in str(caught.value)


def testsome() -> None:
    with pytest.raises(Error):
        parse({"isSuccess": False, "result": {}})
    with pytest.raises(Error):
        parse({"isSuccess": True})
