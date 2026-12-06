"""서로이웃 — 목록·새 글·신청/수락/거절, 그리고 안전 가드.

네트워크는 전부 가짜(fetch/poster)로 바꾼다. 실제 계정 없이도 계약(응답 모양·가드)을
확인하는 것이 이 파일의 목적이다.
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

import pytest

from components import cli, neighbors
from components import net


# ---------------------------------------------------------------------------
# 대역
# ---------------------------------------------------------------------------


def guard(payload: dict) -> str:
    """네이버 ajax 처럼 ``)]}',`` 가드 + JSON."""
    return ")]}',\n" + json.dumps(payload, ensure_ascii=False)


def buddy_list_payload(*rows: dict, total: int | None = None, total_page: int = 1) -> str:
    return guard(
        {
            "result": {
                "list": list(rows),
                "totalCount": total if total is not None else len(rows),
                "totalPage": total_page,
                "currentPage": 1,
            }
        }
    )


def buddy_post_payload(*rows: dict) -> str:
    return guard(
        {
            "result": {
                "buddyPostList": list(rows),
                "buddyPostTotalCount": len(rows),
                "hasBuddy": True,
                "hasBuddyPost": bool(rows),
            }
        }
    )


class Fetcher:
    """URL 조각으로 응답을 고르는 가짜 GET."""

    def __init__(self, routes: dict[str, str]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str, *, headers=None, cookie=None, timeout=15.0) -> str:
        self.calls.append(url)
        for needle, body in self.routes.items():
            if needle in url:
                return body
        raise net.NetError(f"HTTP 404 — {url}", status=404, url=url)


class Poster:
    """가짜 POST — 보낸 form 을 그대로 남긴다."""

    def __init__(self, respond=None) -> None:
        self.sent: list[tuple[str, dict]] = []
        self.respond = respond or (lambda url, fields: guard({"result": {"isSuccess": True, "buddyNickName": "이웃"}}))

    def __call__(self, url: str, fields: dict, *, headers=None, cookie=None, timeout=15.0) -> str:
        self.sent.append((url, dict(fields)))
        return self.respond(url, fields)


class FakeBrowser:
    """거절 화면 대역 — goto/evaluate/wait 만 있다."""

    def __init__(self, clicked: bool = True) -> None:
        self.clicked = clicked
        self.visited: list[str] = []
        self.scripts: list[tuple[str, object]] = []

    def goto(self, url: str) -> None:
        self.visited.append(url)

    def evaluate(self, script: str, arg=None):
        self.scripts.append((script, arg))
        return {"clicked": self.clicked}

    def wait(self, seconds: float) -> None:
        pass


# ---------------------------------------------------------------------------
# 응답 읽기
# ---------------------------------------------------------------------------


def test_parse_buddy_list_reads_relation_and_urls():
    raw = buddy_list_payload(
        {
            "domainIdOrBlogId": "someone",
            "nickName": "어떤이",
            "blogName": "여행 블로그",
            "profileImagePath": "//example.com/p.png",
            "buddyRelationType": "BOTH_BUDDY",
            "buddyGroupName": "여행",
        },
        {"blogId": "another", "nickName": "다른이", "isBothBuddy": True},
        {"domainIdOrBlogId": "third", "nickName": "셋째"},
        total=3,
        total_page=2,
    )
    data = neighbors.parse_buddy_list(raw)
    assert data["count"] == 3
    assert data["total"] == 3 and data["totalPage"] == 2
    first = data["buddies"][0]
    assert first["blogId"] == "someone"
    assert first["profileImage"] == "https://example.com/p.png"
    assert first["blogUrl"] == "https://blog.naver.com/someone"
    assert first["relation"] == neighbors.MUTUAL
    assert first["group"] == "여행"
    assert data["buddies"][1]["relation"] == neighbors.MUTUAL
    assert data["buddies"][2]["relation"] == neighbors.BUDDY
    assert data["mutual"] == 2


def test_parse_buddy_list_requires_login():
    with pytest.raises(neighbors.NeighborError) as caught:
        neighbors.parse_buddy_list(guard({"result": {"code": "notlogined", "message": "로그인하지 않았습니다."}}))
    assert caught.value.status == 401
    assert "로그인" in str(caught.value)


def test_parse_buddy_list_skips_rows_without_id():
    data = neighbors.parse_buddy_list(buddy_list_payload({"nickName": "아이디 없음"}))
    assert data["count"] == 0 and data["buddies"] == []


def test_parse_buddy_posts_reads_title_url_and_date():
    raw = buddy_post_payload(
        {
            "title": "오타루 겨울 여행",
            "postUrl": "https://blog.naver.com/friend/123",
            "domainIdOrBlogId": "friend",
            "nickName": "친구",
            "logNo": 123,
            "logCode": "abc",
            "addDate": 1796000000000,
            "readed": False,
            "briefContents": "본문 <b>요약</b>",
        }
    )
    data = neighbors.parse_buddy_posts(raw)
    assert data["hasNewPost"] is True and data["hasBuddy"] is True
    post = data["posts"][0]
    assert post["title"] == "오타루 겨울 여행"
    assert post["blogId"] == "friend"
    assert post["url"] == "https://blog.naver.com/friend/123"
    assert post["logNo"] == "123"
    assert post["publishedAt"].startswith("20")
    assert post["brief"] == "본문 요약"
    assert data["unread"] == 1


def test_parse_buddy_posts_handles_empty_and_group_view():
    data = neighbors.parse_buddy_posts(
        guard({"result": {"buddyPostListView": {"buddyPostList": [], "hasBuddy": False, "hasBuddyPost": False}}})
    )
    assert data["count"] == 0 and data["posts"] == [] and data["hasBuddy"] is False


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title><![CDATA[친구의 여행 블로그]]></title>
  <item>
    <author>friend</author>
    <title><![CDATA[도쿄 12월 준비물]]></title>
    <link><![CDATA[https://blog.naver.com/friend/1?fromRss=true]]></link>
    <pubDate>Sun, 06 Dec 2026 19:19:58 +0900</pubDate>
    <description><![CDATA[<p>본문 요약입니다</p>]]></description>
  </item>
  <item>
    <author>friend</author>
    <title>두 번째 글</title>
    <link>https://blog.naver.com/friend/2</link>
    <pubDate>Sat, 05 Dec 2026 09:00:00 +0900</pubDate>
  </item>
</channel></rss>
"""


def test_parse_rss_keeps_order_and_strips_query():
    data = neighbors.parse_rss(RSS, blog_id="friend", per_blog=5)
    assert data["blogName"] == "친구의 여행 블로그"
    assert data["count"] == 2
    assert data["posts"][0]["url"] == "https://blog.naver.com/friend/1"
    assert data["posts"][0]["publishedAt"] == "2026-12-06 19:19"
    assert data["posts"][0]["brief"] == "본문 요약입니다"


def test_parse_rss_limits_per_blog():
    data = neighbors.parse_rss(RSS, blog_id="friend", per_blog=1)
    assert data["count"] == 1


def test_clean_blog_id_accepts_urls_and_rejects_junk():
    assert neighbors.clean_blog_id("https://blog.naver.com/deongdion/123") == "deongdion"
    assert neighbors.clean_blog_id("blog.naver.com/someone") == "someone"
    assert neighbors.clean_blog_id("deongdion") == "deongdion"
    assert neighbors.clean_blog_id("@someone") == "someone"
    assert neighbors.clean_blog_id("") == ""
    assert neighbors.clean_blog_id("공백 아이디") == ""


def test_parse_received_requests_from_admin_html():
    html = """
    <ul class="buddy_list">
      <li data-blogid="asker">
        <strong class="nick">신청한이</strong>
        <a href="#" class="btn">수락</a><a href="#" class="btn">거절</a>
      </li>
      <li data-blogid="other"><strong class="nick">다른신청</strong>
        <button>수락</button></li>
    </ul>
    """
    rows = neighbors.parse_received_requests(html)
    assert [row["blogId"] for row in rows] == ["asker", "other"]
    assert rows[0]["nickName"] == "신청한이"
    assert rows[0]["mutual"] is True


def test_parse_received_requests_empty_page():
    assert neighbors.parse_received_requests("<html><body>이웃이 없습니다.</body></html>") == []


# ---------------------------------------------------------------------------
# 안전 가드
# ---------------------------------------------------------------------------


def test_daily_limit_defaults_and_clamps(monkeypatch):
    monkeypatch.delenv(neighbors.ENV_LIMIT, raising=False)
    assert neighbors.daily_limit() == neighbors.DEFAULT_DAILY_LIMIT
    assert neighbors.daily_limit(5) == 5
    assert neighbors.daily_limit(0) == 1
    assert neighbors.daily_limit(999) == neighbors.MAX_DAILY_LIMIT
    monkeypatch.setenv(neighbors.ENV_LIMIT, "20")
    assert neighbors.daily_limit() == 20
    monkeypatch.setenv(neighbors.ENV_LIMIT, "엉뚱")
    assert neighbors.daily_limit() == neighbors.DEFAULT_DAILY_LIMIT


def test_plan_sends_skips_duplicates_existing_and_limit():
    plan = neighbors.plan_sends(
        ["a", "a", "b", "c", "d", ""],
        existing={"b"},
        done_today={"c"},
        limit=2,
    )
    assert plan["send"] == ["a"]  # 오늘 이미 1건 보냈으니 한도 2건에는 1건만 더
    reasons = {item["blogId"]: item["reason"] for item in plan["skipped"]}
    assert "두 번" in reasons["a"]
    assert "이미 이웃" in reasons["b"]
    assert "오늘 이미" in reasons["c"]
    assert "한도" in reasons["d"]
    assert plan["remaining"] == 0


def test_plan_sends_stops_at_limit_without_sending_extra():
    plan = neighbors.plan_sends(["a", "b", "c"], done_today={"x"}, limit=2)
    assert plan["send"] == ["a"]
    assert any("한도" in item["reason"] for item in plan["skipped"])
    assert plan["remaining"] == 0


def test_activity_roundtrip_and_trim(tmp_path: Path):
    path = tmp_path / "activity.json"
    activity = neighbors.load_activity(path)
    assert activity == {"days": {}}
    today = neighbors.datetime(2026, 12, 6, tzinfo=neighbors.SEOUL)
    neighbors.record_action(activity, "sent", ["a", "a"], today=today)
    neighbors.record_action(activity, "sent", ["b"], today=today)
    assert neighbors.day_record(activity, today)["sent"] == ["a", "b"]
    for day in range(1, 32):
        activity["days"][f"2026-11-{day:02d}"] = {"sent": ["old"]}
    neighbors.save_activity(activity, path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert len(saved["days"]) == 30
    assert "2026-11-01" not in saved["days"]
    assert "2026-12-06" in saved["days"]
    assert neighbors.load_activity(path)["days"]["2026-12-06"]["sent"] == ["a", "b"]


def test_load_activity_survives_broken_file(tmp_path: Path):
    path = tmp_path / "activity.json"
    path.write_text("{망가진", encoding="utf-8")
    assert neighbors.load_activity(path) == {"days": {}}


# ---------------------------------------------------------------------------
# 네트워크 (가짜)
# ---------------------------------------------------------------------------


def test_fetch_buddies_sends_page_params_and_cookie():
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload({"domainIdOrBlogId": "someone"})})
    data = neighbors.fetch_buddies(
        page=2, count=30, group_id=7, search="여행", cookie="NID_AUT=x; NID_SES=y", fetcher=fetcher
    )
    assert data["count"] == 1
    url = fetcher.calls[0]
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    assert query["page"] == "2" and query["countPerPage"] == "30"
    assert query["groupId"] == "7" and query["type"] == "5" and query["searchText"] == "여행"


def test_fetch_buddies_raises_login_error():
    fetcher = Fetcher({"BuddyList.naver": guard({"result": {"code": "notlogined"}})})
    with pytest.raises(neighbors.NeighborError) as caught:
        neighbors.fetch_buddies(fetcher=fetcher)
    assert caught.value.status == 401


def test_fetch_all_buddies_walks_pages_and_dedupes():
    pages = {
        "page=1": buddy_list_payload({"domainIdOrBlogId": "a"}, {"domainIdOrBlogId": "b"}, total=3, total_page=2),
        "page=2": buddy_list_payload({"domainIdOrBlogId": "b"}, {"domainIdOrBlogId": "c"}, total=3, total_page=2),
    }

    def fetcher(url, *, headers=None, cookie=None, timeout=15.0):
        for needle, body in pages.items():
            if needle in url:
                return body
        raise AssertionError(url)

    data = neighbors.fetch_all_buddies(fetcher=fetcher, delay=0)
    assert [buddy["blogId"] for buddy in data["buddies"]] == ["a", "b", "c"]
    assert data["total"] == 3 and data["pages"] == 2


def test_fetch_posts_uses_group_id():
    fetcher = Fetcher({"BuddyPostList.naver": buddy_post_payload({"title": "글", "domainIdOrBlogId": "a", "logNo": 1})})
    data = neighbors.fetch_posts(group_id=3, cookie="NID_AUT=x; NID_SES=y", fetcher=fetcher)
    assert data["count"] == 1
    assert "groupId=3" in fetcher.calls[0]


def test_collect_rss_posts_sorts_and_counts_failures():
    def fetcher(url, *, headers=None, cookie=None, timeout=15.0):
        if "friend" in url:
            return RSS
        raise net.NetError("HTTP 404", status=404, url=url)

    data = neighbors.collect_rss_posts(["friend", "missing"], per_blog=2, delay=0, fetcher=fetcher)
    assert data["count"] == 2
    assert data["failed"] == 1
    assert data["posts"][0]["publishedAt"] >= data["posts"][-1]["publishedAt"]
    assert [blog["ok"] for blog in data["blogs"]] == [True, False]


def test_fetch_pending_requests_needs_session():
    with pytest.raises(neighbors.NeighborError) as caught:
        neighbors.fetch_pending_requests("deongdion")
    assert caught.value.status == 401


def test_fetch_pending_requests_reads_admin_page():
    html = '<li data-blogid="asker"><strong class="nick">신청한이</strong><a>수락</a></li>'
    fetcher = Fetcher({"AdminMain.naver": html})
    data = neighbors.fetch_pending_requests("deongdion", cookie="NID_AUT=x; NID_SES=y", fetcher=fetcher)
    assert data["count"] == 1
    assert data["requests"][0]["blogId"] == "asker"
    assert "Redirect=Buddyinfo" in fetcher.calls[0]


def test_fetch_pending_requests_detects_login_redirect():
    fetcher = Fetcher({"AdminMain.naver": '<script>top.location.href = "https://nid.naver.com/nidlogin.login?mode=form"</script>'})
    with pytest.raises(neighbors.NeighborError):
        neighbors.fetch_pending_requests("deongdion", cookie="NID_AUT=x", fetcher=fetcher)


def test_net_post_form_encodes_body(monkeypatch):
    seen: dict[str, object] = {}

    class Response:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"result":{"isSuccess":true}}'

    def fake_urlopen(request, timeout=15.0):
        seen["url"] = request.full_url
        seen["data"] = request.data
        seen["type"] = request.get_header("Content-type")
        return Response()

    monkeypatch.setattr(net.urllib.request, "urlopen", fake_urlopen)
    body = net.post_form("https://example.com/x", {"buddyBlogId": "someone"}, cookie="NID_AUT=x")
    assert "isSuccess" in body
    assert seen["data"] == b"buddyBlogId=someone"
    assert "x-www-form-urlencoded" in str(seen["type"])


# ---------------------------------------------------------------------------
# 신청·수락·거절
# ---------------------------------------------------------------------------


def test_send_requests_dry_run_sends_nothing(tmp_path: Path):
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload({"domainIdOrBlogId": "already"})})
    data = neighbors.send_requests(
        ["already", "newbie"],
        cookie="NID_AUT=x; NID_SES=y",
        dry_run=True,
        state=tmp_path / "a.json",
        fetcher=fetcher,
        poster=None,
    )
    assert data["dryRun"] is True
    assert data["planned"] == ["newbie"]
    assert any(item["blogId"] == "already" for item in data["skipped"])
    assert data["sent"] == []


def test_send_requests_posts_and_records(tmp_path: Path):
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload()})
    poster = Poster()
    state = tmp_path / "a.json"
    data = neighbors.send_requests(
        ["newbie", "second"],
        cookie="NID_AUT=x; NID_SES=y",
        state=state,
        delay=0,
        fetcher=fetcher,
        poster=poster,
    )
    assert [item["blogId"] for item in data["sent"]] == ["newbie", "second"]
    assert [fields["buddyBlogId"] for _, fields in poster.sent] == ["newbie", "second"]
    assert "BuddyAddAsync.naver" in poster.sent[0][0]
    saved = neighbors.load_activity(state)["days"][neighbors.today_key()]
    assert saved["sent"] == ["newbie", "second"]
    assert data["sentToday"] == 2


def test_send_requests_skips_already_sent_today(tmp_path: Path):
    state = tmp_path / "a.json"
    activity = neighbors.load_activity(state)
    neighbors.record_action(activity, "sent", ["newbie"])
    neighbors.save_activity(activity, state)
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload()})
    poster = Poster()
    data = neighbors.send_requests(
        ["newbie"], cookie="NID_AUT=x; NID_SES=y", state=state, delay=0, fetcher=fetcher, poster=poster
    )
    assert data["sent"] == []
    assert any("오늘 이미" in item["reason"] for item in data["skipped"])
    assert poster.sent == []


def test_send_requests_reports_refusal(tmp_path: Path):
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload()})
    poster = Poster(lambda url, fields: guard({"result": {"isSuccess": False}}))
    data = neighbors.send_requests(
        ["blocked"],
        cookie="NID_AUT=x; NID_SES=y",
        state=tmp_path / "a.json",
        delay=0,
        fetcher=fetcher,
        poster=poster,
    )
    assert data["ok"] is False
    assert data["failed"][0]["blogId"] == "blocked"
    assert neighbors.load_activity(tmp_path / "a.json")["days"] == {}


def test_send_requests_without_login_raises(monkeypatch, tmp_path: Path):
    for name in ("NAVER_COOKIE", "NAVER_NID_AUT", "NAVER_NID_SES", "NB_STORAGE_STATE"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(neighbors.NeighborError) as caught:
        neighbors.send_requests(["someone"], state=tmp_path / "a.json", check_existing=False)
    assert caught.value.status == 401
    assert "세션" in str(caught.value)


def test_send_requests_respects_daily_limit(tmp_path: Path):
    fetcher = Fetcher({"BuddyList.naver": buddy_list_payload()})
    poster = Poster()
    data = neighbors.send_requests(
        ["a", "b", "c"],
        cookie="NID_AUT=x; NID_SES=y",
        limit=2,
        state=tmp_path / "a.json",
        delay=0,
        fetcher=fetcher,
        poster=poster,
    )
    assert [item["blogId"] for item in data["sent"]] == ["a", "b"]
    assert any("한도" in item["reason"] for item in data["skipped"])


def test_accept_requests_records_accepted(tmp_path: Path):
    poster = Poster()
    state = tmp_path / "a.json"
    data = neighbors.accept_requests(
        ["asker"], cookie="NID_AUT=x; NID_SES=y", state=state, delay=0, poster=poster
    )
    assert data["accepted"][0]["blogId"] == "asker"
    assert "BuddyAddAsync.naver" in poster.sent[0][0]
    assert neighbors.load_activity(state)["days"][neighbors.today_key()]["accepted"] == ["asker"]


def test_accept_requests_dry_run(tmp_path: Path):
    data = neighbors.accept_requests(["asker"], dry_run=True, state=tmp_path / "a.json")
    assert data["dryRun"] is True and data["planned"] == ["asker"]


def test_reject_requests_needs_blog_id(tmp_path: Path):
    with pytest.raises(neighbors.NeighborError):
        neighbors.reject_requests(["asker"], session=FakeBrowser(), state=tmp_path / "a.json")


def test_reject_requests_clicks_in_admin_screen(tmp_path: Path):
    browser = FakeBrowser(clicked=True)
    state = tmp_path / "a.json"
    data = neighbors.reject_requests(
        ["asker"], session=browser, blog_id="deongdion", delay=0, state=state
    )
    assert data["rejected"][0]["blogId"] == "asker"
    assert "Redirect=Buddyinfo" in browser.visited[0]
    assert browser.scripts[0][1] == {"blogId": "asker"}
    assert neighbors.load_activity(state)["days"][neighbors.today_key()]["rejected"] == ["asker"]


def test_reject_requests_reports_row_not_found(tmp_path: Path):
    data = neighbors.reject_requests(
        ["asker"], session=FakeBrowser(clicked=False), blog_id="deongdion", delay=0, state=tmp_path / "a.json"
    )
    assert data["ok"] is False
    assert data["failed"][0]["blogId"] == "asker"


def test_reject_requests_dry_run_does_not_open_browser(tmp_path: Path):
    data = neighbors.reject_requests(["asker"], session=None, dry_run=True, state=tmp_path / "a.json")
    assert data["dryRun"] is True and data["planned"] == ["asker"]


# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------


def test_summary_lines_for_each_kind():
    listing = {
        "kind": "list",
        "count": 1,
        "mutual": 1,
        "total": 1,
        "buddies": [{"blogId": "a", "nickName": "친구", "relation": neighbors.MUTUAL}],
    }
    assert "서로이웃 1명" in neighbors.summary_lines(listing)
    posts = {"kind": "posts", "count": 1, "unread": 1, "posts": [{"title": "글", "blogId": "a", "publishedAt": "2026-12-06 10:00"}]}
    assert "이웃 새 글 1편" in neighbors.summary_lines(posts)
    send = {"kind": "send", "sent": [{"blogId": "a"}], "skipped": [{"blogId": "b", "reason": "이미 이웃입니다"}], "sentToday": 1, "limit": 15}
    text = neighbors.summary_lines(send)
    assert "신청 1건" in text and "이미 이웃입니다" in text
    assert neighbors.summary_lines({"kind": "requests", "count": 0}) == "받은 서로이웃 신청 0건"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def run(capsys, *argv: str):
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    text = captured.out.strip()
    assert text, captured.err
    return code, json.loads(text)


def test_cli_neighbors_list(capsys, monkeypatch):
    def fake(**kwargs):
        return {"count": 1, "total": 1, "mutual": 0, "buddies": [{"blogId": "a", "nickName": "친구", "relation": "buddy"}]}

    monkeypatch.setattr(neighbors, "fetch_all_buddies", fake)
    code, data = run(capsys, "neighbors", "list", "--all")
    assert code == 0 and data["kind"] == "list"
    assert "친구" in data["text"]


def test_cli_neighbors_add_dry_run(capsys, monkeypatch, tmp_path):
    def fake_send(targets, **kwargs):
        assert targets == ["someone"]
        assert kwargs["dry_run"] is True
        return {"ok": True, "dryRun": True, "kind": "send", "planned": ["someone"], "sent": [], "failed": [], "skipped": [], "sentToday": 0, "limit": 15}

    monkeypatch.setattr(neighbors, "send_requests", fake_send)
    code, data = run(capsys, "neighbors", "add", "someone", "--dry-run", "--state", str(tmp_path / "a.json"))
    assert code == 0 and data["dryRun"] is True
    assert "dry-run" in data["text"]


def test_cli_neighbors_reports_login_error(capsys, monkeypatch):
    def fake(**kwargs):
        raise neighbors.NeighborError("네이버 로그인이 필요합니다", status=401)

    monkeypatch.setattr(neighbors, "fetch_all_buddies", fake)
    code, data = run(capsys, "neighbors", "list", "--all")
    assert code == 1 and data["ok"] is False
    assert data["status"] == 401


def test_cli_neighbors_posts_by_rss(capsys, monkeypatch):
    def fake(blog_ids, **kwargs):
        assert blog_ids == ["friend", "other"]
        return {"source": "rss.blog.naver.com", "blogs": [], "count": 1, "failed": 0, "unread": 1,
                "posts": [{"title": "글", "blogId": "friend", "publishedAt": "2026-12-06 10:00"}]}

    monkeypatch.setattr(neighbors, "collect_rss_posts", fake)
    code, data = run(capsys, "neighbors", "posts", "--blogs", "friend,other")
    assert code == 0 and data["kind"] == "posts"
    assert "이웃 새 글 1편" in data["text"]


def test_cli_neighbors_requests(capsys, monkeypatch):
    def fake_requests(blog_id, **kwargs):
        return {"blogId": blog_id, "count": 1, "requests": [{"blogId": "asker", "nickName": "신청한이"}], "source": "x"}

    monkeypatch.setattr(neighbors, "fetch_pending_requests", fake_requests)
    monkeypatch.setattr(neighbors, "fetch_invite_count", lambda **kwargs: 1)
    code, data = run(capsys, "neighbors", "requests", "--blog-id", "deongdion")
    assert code == 0 and data["invites"] == 1
    assert "받은 서로이웃 신청 1건" in data["text"]
