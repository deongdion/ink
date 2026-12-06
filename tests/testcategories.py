from __future__ import annotations

import json

import pytest

from components import net
from components.categories import (
    CategoryError,
    category_result,
    fetch_categories,
    flat_names,
    parse_categories,
    summary_lines,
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


def test_parse_categories_keeps_tree_and_parent_name() -> None:
    flat = parse_categories(PAYLOAD)
    assert [item.no for item in flat] == ["1", "24", "12", "14", "10", "13", "30"]
    child = next(item for item in flat if item.no == "24")
    assert (child.parent_no, child.parent_name, child.depth) == ("1", "여행 준비", 1)
    assert child.path == "여행 준비 > 출국 준비"


def test_duplicate_names_are_distinguished_by_parent() -> None:
    flat = parse_categories(PAYLOAD)
    asia = [item for item in flat if item.name == "아시아"]
    assert len(asia) == 2
    assert {item.parent_name for item in asia} == {"항공권 정보", "여행지 소개"}
    assert {item.no for item in asia} == {"14", "13"}


def test_hidden_and_missing_parent() -> None:
    flat = parse_categories(PAYLOAD)
    assert all(item.category_type != "S" for item in flat)
    orphan = next(item for item in flat if item.no == "30")
    assert orphan.parent_no == "" and orphan.depth == 0 and orphan.path == "고아 분류"


def test_category_result_tree_and_total() -> None:
    result = category_result("deongdion", PAYLOAD)
    assert result["count"] == 7
    assert result["postCount"] == 42
    roots = {node["name"]: node for node in result["tree"]}
    assert set(roots) == {"여행 준비", "항공권 정보", "여행지 소개", "고아 분류"}
    assert roots["항공권 정보"]["children"][0]["parentName"] == "항공권 정보"
    assert flat_names(result)[1] == "여행 준비 > 출국 준비"


def test_summary_lines_show_indent() -> None:
    text = summary_lines(category_result("deongdion", PAYLOAD))
    assert "카테고리 7개" in text
    assert "  - 출국 준비 (24)" in text


def test_fetch_categories_uses_api_and_cookie() -> None:
    seen: dict[str, object] = {}

    def fake(url: str, **kwargs: object) -> str:
        seen["url"] = url
        seen["headers"] = kwargs.get("headers")
        seen["cookie"] = kwargs.get("cookie")
        return json.dumps(PAYLOAD, ensure_ascii=False)

    result = fetch_categories(
        "my blog",
        storage_state={"cookies": [{"name": "NID_AUT", "value": "abc", "domain": ".naver.com", "expires": -1}]},
        fetcher=fake,
    )
    assert seen["url"] == "https://m.blog.naver.com/api/blogs/my%20blog/category-list"
    assert seen["headers"]["Referer"] == "https://m.blog.naver.com/my blog"
    assert seen["cookie"] == "NID_AUT=abc"
    assert result["count"] == 7


def test_fetch_categories_reads_guarded_json() -> None:
    def fake(url: str, **kwargs: object) -> str:
        return ")]}',\n" + json.dumps(PAYLOAD, ensure_ascii=False)

    assert fetch_categories("deongdion", fetcher=fake)["blogId"] == "deongdion"


def test_fetch_categories_404_becomes_category_error() -> None:
    def fake(url: str, **kwargs: object) -> str:
        raise net.NetError("HTTP 404", status=404)

    with pytest.raises(CategoryError) as caught:
        fetch_categories("nobody", fetcher=fake)
    assert "찾지 못했습니다" in str(caught.value)


def test_parse_categories_failure() -> None:
    with pytest.raises(CategoryError):
        parse_categories({"isSuccess": False, "result": {}})
    with pytest.raises(CategoryError):
        parse_categories({"isSuccess": True})
