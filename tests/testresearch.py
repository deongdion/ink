from __future__ import annotations

import json

import pytest

from components import net
from components.research import (
    PostError,
    SearchError,
    analyze_post,
    analyze_search,
    parse_blog_target,
    parse_post_html,
    search_blogs,
    search_naver,
    search_section,
)

POST_HTML = """<!doctype html>
<html><head>
<meta property="og:title" content="테스트 글 제목"/>
<meta property="naverblog:nickname" content="테스터"/>
<title>테스트 글 제목 : 네이버 블로그</title>
</head><body>
<div id="_post_property" commentCount="0" blogName="테스트 블로그" categoryNo="12"
     addDate="1796546086735" directoryName="%EC%97%AC%ED%96%89%20%EC%A4%80%EB%B9%84"
     editorversion="4"></div>
<div class="se-main-container">
  <div class="se-component se-documentTitle se-l-default">
    <div class="se-component-content"><div class="se-module se-module-text se-title-text">
      <p class="se-text-paragraph"><span class="se-fs-fs34 se-ff-nanumgothic">테스트 글 제목</span></p>
    </div></div>
  </div>
  <div class="se-component se-text se-l-default">
    <div class="se-component-content"><div class="se-module se-module-text">
      <p class="se-text-paragraph"><span style="color:#333d4b;" class="se-fs-fs19 se-ff-nanumgothic">소제목입니다</span></p>
      <p class="se-text-paragraph"><span class="se-fs-fs16 se-ff-nanumgothic">본문 첫 문단입니다.</span></p>
      <p class="se-text-paragraph"><span class="se-bold se-fs-fs16 se-ff-nanumgothic">강조 문단</span></p>
    </div></div>
  </div>
  <div class="se-component se-image se-l-default">
    <div class="se-module se-module-image"><a href="https://example.com/a.png">
      <img data-lazy-src="https://example.com/a.png" src="data:image/gif;base64,R0lGOD"/>
    </a></div>
  </div>
  <div class="se-component se-table se-l-default">
    <table><tbody>
      <tr class="se-tr"><td class="se-cell">가</td><td class="se-cell">나</td></tr>
      <tr class="se-tr"><td class="se-cell">다</td><td class="se-cell">라</td></tr>
    </tbody></table>
  </div>
  <div class="se-component se-quotation se-l-default"><blockquote>인용문입니다</blockquote></div>
  <div class="se-component se-horizontalLine se-l-default"></div>
  <div class="se-component se-sticker se-l-default"><img data-lazy-src="https://example.com/s.png"></div>
  <div class="se-component se-oglink se-l-default"><a href="https://example.com/link">링크 카드</a></div>
  <div class="se-component se-map se-l-default"><a href="https://map.naver.com/p/entry/place/123">지도</a></div>
  <div class="se-component se-text se-l-default">
    <div class="se-component-content"><div class="se-module se-module-text">
      <p class="se-text-paragraph"><span class="__se-hash-tag">#태그1</span> <span class="__se-hash-tag">#태그2</span></p>
    </div></div>
  </div>
</div>
</body></html>
"""

SEARCH_PAYLOAD = {
    "result": {
        "totalCount": 2,
        "searchList": [
            {
                "domainIdOrBlogId": "blogA",
                "logNo": 111,
                "postUrl": "https://blog.naver.com/blogA/111",
                "title": '<strong class="search_keyword">여행</strong> 제목',
                "contents": '요약 <strong class="search_keyword">여행</strong> 문장',
                "nickName": "닉에이",
                "blogName": "블로그에이",
                "addDate": 1796546100000,
                "thumbnails": [{"url": "https://example.com/t.png"}],
            },
            {
                "domainIdOrBlogId": "blogB",
                "logNo": 222,
                "postUrl": "https://blog.naver.com/blogB/222",
                "title": "둘째 제목",
                "contents": "둘째 요약",
                "nickName": "닉비",
                "blogName": "블로그비",
                "addDate": 1796546100000,
                "thumbnails": [],
            },
        ],
    }
}

NAVER_HTML = """
<div class="total_wrap">
  <a href="https://blog.naver.com/blogA/111?isFromList=true">여행 제목 새 창 열림</a>
  <a href="https://blog.naver.com/blogA/111">중복 링크</a>
  <a href="https://blog.naver.com/blogB/222">둘째 <b>제목</b></a>
  <a href="https://section.blog.naver.com/x">블로그 아님</a>
</div>
"""


def test_parse_post_html_metadata_and_stats() -> None:
    data = parse_post_html(POST_HTML, blog_id="deongdion", log_no="123")
    assert data["title"] == "테스트 글 제목"
    assert data["blogName"] == "테스트 블로그"
    assert data["category"] == "여행 준비"
    assert data["categoryNo"] == "12"
    assert data["publishedAt"] == "2026-12-06 17:34"
    assert data["tags"] == ["#태그1", "#태그2"]
    stats = data["stats"]
    assert stats["blocks"] == 9
    assert stats["paragraphs"] == 4
    assert stats["images"] == 1
    assert stats["tables"] == 1
    assert stats["tableRows"] == 2
    assert stats["tableCells"] == 4
    assert stats["quotes"] == 1
    assert stats["lines"] == 1
    assert stats["stickers"] == 1
    assert stats["links"] == 1
    assert stats["maps"] == 1
    assert stats["hashtags"] == 2
    assert stats["chars"] > 0 and stats["charsWithoutSpace"] < stats["chars"]
    assert data["design"]["dominantFont"] == "nanumgothic"
    assert data["imageUrls"] == ["https://example.com/a.png"]
    assert data["mapLinks"] == ["https://map.naver.com/p/entry/place/123"]


def test_inferred_slots_are_template_slots() -> None:
    data = parse_post_html(POST_HTML, blog_id="deongdion", log_no="123")
    assert data["inferredSlots"] == [
        "text(head)",
        "image",
        "table",
        "quote",
        "line",
        "sticker",
        "link",
        "map",
        "hashtags",
    ]
    assert data["template"]["blocks"] == data["inferredSlots"]
    assert data["template"]["name"] == "deongdion-123"


def test_se2_body_without_components() -> None:
    html = '<html><body><div class="post_ct"><p>옛 에디터 본문입니다.</p><img src="https://example.com/b.png"></div></body></html>'
    data = parse_post_html(html, blog_id="old", log_no="1")
    assert data["stats"]["blocks"] == 0
    assert data["stats"]["chars"] > 0
    assert data["stats"]["images"] == 1
    assert data["inferredSlots"] == []


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://blog.naver.com/deongdion/224506194118", ("deongdion", "224506194118")),
        ("https://m.blog.naver.com/deongdion/224506194118?type=w1", ("deongdion", "224506194118")),
        ("https://blog.naver.com/PostView.naver?blogId=deongdion&logNo=224506194118", ("deongdion", "224506194118")),
        ("deongdion/224506194118", ("deongdion", "224506194118")),
    ],
)
def test_parse_blog_target(value: str, expected: tuple[str, str]) -> None:
    assert parse_blog_target(value) == expected


def test_search_section_parses_json() -> None:
    def fake(url: str, **kwargs: object) -> str:
        assert "SearchList.naver" in url
        assert "keyword=%EC%97%AC%ED%96%89" in url
        assert kwargs["headers"]["Referer"].endswith("/Search/Post.naver")
        return ")]}',\n" + json.dumps(SEARCH_PAYLOAD, ensure_ascii=False)

    result = search_section("여행", count=2, fetcher=fake)
    assert result["source"] == "section.blog.naver.com"
    assert result["count"] == 2 and result["total"] == 2
    item = result["items"][0]
    assert item["title"] == "여행 제목"
    assert item["summary"] == "요약 여행 문장"
    assert item["blogId"] == "blogA" and item["logNo"] == "111"
    assert item["publishedAt"] == "2026-12-06 17:35"
    assert item["thumbnail"] == "https://example.com/t.png"


def test_search_naver_fallback_parses_links() -> None:
    def fake(url: str, **kwargs: object) -> str:
        assert "search.naver.com" in url
        return NAVER_HTML

    result = search_naver("여행", count=5, fetcher=fake)
    assert result["source"] == "search.naver.com"
    assert [item["url"] for item in result["items"]] == [
        "https://blog.naver.com/blogA/111",
        "https://blog.naver.com/blogB/222",
    ]
    assert result["items"][0]["title"] == "여행 제목"
    assert result["items"][1]["title"] == "둘째 제목"


def test_search_blogs_auto_falls_back_when_section_fails() -> None:
    def fake(url: str, **kwargs: object) -> str:
        if "SearchList.naver" in url:
            raise net.NetError("HTTP 429", status=429)
        return NAVER_HTML

    result = search_blogs("여행", count=2, fetcher=fake)
    assert result["fallback"] is True
    assert result["source"] == "search.naver.com"
    assert "통합검색" in result["note"]


def test_analyze_post_fetches_mobile_url() -> None:
    seen: dict[str, object] = {}

    def fake(url: str, **kwargs: object) -> str:
        seen["url"] = url
        seen["headers"] = kwargs["headers"]
        return POST_HTML

    data = analyze_post("https://blog.naver.com/deongdion/123", fetcher=fake)
    assert seen["url"] == "https://m.blog.naver.com/deongdion/123"
    assert seen["headers"]["Referer"] == "https://blog.naver.com/deongdion/123"
    assert data["inferredSlots"][0] == "text(head)"
    assert "bodyText" not in data


def test_analyze_post_error_mapping() -> None:
    def fake(url: str, **kwargs: object) -> str:
        raise net.NetError("HTTP 403", status=403)

    with pytest.raises(PostError) as caught:
        analyze_post("https://blog.naver.com/secret/1", fetcher=fake)
    assert "로그인" in str(caught.value)
    assert caught.value.status == 403


def test_analyze_search_summary() -> None:
    def fake(url: str, **kwargs: object) -> str:
        if "SearchList.naver" in url:
            return json.dumps(SEARCH_PAYLOAD, ensure_ascii=False)
        return POST_HTML

    report = analyze_search("여행", limit=2, delay=0, fetcher=fake)
    assert report["ok"] is True
    assert report["source"] == "section.blog.naver.com"
    summary = report["summary"]
    assert summary["count"] == 2
    assert summary["avgChars"] > 0
    assert summary["commonPattern"]["count"] == 2
    assert summary["commonPattern"]["slots"] == report["posts"][0]["inferredSlots"]
    assert summary["commonPrefix"] == report["posts"][0]["inferredSlots"]
    assert summary["topFonts"][0]["name"] == "nanumgothic"
    assert summary["topTags"][0]["name"] in ("#태그1", "#태그2")


def test_analyze_search_keeps_failed_posts() -> None:
    def fake(url: str, **kwargs: object) -> str:
        if "SearchList.naver" in url:
            return json.dumps(SEARCH_PAYLOAD, ensure_ascii=False)
        raise net.NetError("HTTP 500", status=500)

    report = analyze_search("여행", limit=2, delay=0, fetcher=fake)
    assert report["summary"]["count"] == 0
    assert all(post["ok"] is False for post in report["posts"])
    assert report["posts"][0]["error"]


def test_search_requires_keyword() -> None:
    with pytest.raises(SearchError):
        search_section("")
    with pytest.raises(SearchError):
        search_naver("   ")
