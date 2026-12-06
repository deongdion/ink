from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from nb_components import adpost
from nb_components.adpost import AdPostClient, AdPostError, default_range, normalize_media, normalize_revenue, normalize_sales, parse_report_table, summary_lines

SEOUL = ZoneInfo("Asia/Seoul")


def test_default_range_ends_yesterday() -> None:
    start, end = default_range(7, today=datetime(2026, 12, 6, tzinfo=SEOUL))
    assert end == "2026-12-05"
    assert start == "2026-11-29"


def test_normalize_sales_sums_rows() -> None:
    data = {
        "data": [
            {"date": "2026-12-01", "impressionCnt": 1000, "clickCnt": 10, "salesAmount": 500},
            {"date": "2026-12-02", "impressionCnt": 2000, "clickCnt": 30, "salesAmount": 700},
        ]
    }
    sales = normalize_sales(data)
    assert sales["impressions"] == 3000
    assert sales["clicks"] == 40
    assert sales["sales"] == 1200
    assert sales["ctr"] == 1.33


def test_normalize_sales_keeps_given_ctr() -> None:
    sales = normalize_sales({"impressionCnt": 100, "clickCnt": 5, "ctr": 5.0})
    assert sales["ctr"] == 5.0


def test_normalize_revenue() -> None:
    revenue = normalize_revenue({"data": [{"mediaName": "블로그", "revenueAmount": 12345}]})
    assert revenue["revenue"] == 12345


def test_normalize_media_dedupe() -> None:
    media = normalize_media(
        {"data": [{"mediaId": 1, "mediaName": "블로그"}, {"mediaId": 1, "mediaName": "블로그"}, {"mediaId": 2, "name": "클립"}]}
    )
    assert [item["mediaId"] for item in media] == ["1", "2"]


def test_parse_report_table() -> None:
    parsed = parse_report_table([["노출수", "1,000"], ["클릭수", "10"], ["CTR", "1.0%"], ["매출", "500원"]])
    assert parsed == {
        "source": "html",
        "impressions": 1000,
        "clicks": 10,
        "ctr": 1.0,
        "sales": 500,
        "rows": [["노출수", "1,000"], ["클릭수", "10"], ["CTR", "1.0%"], ["매출", "500원"]],
    }


def make_client(responder):
    from tests.conftest import FakeSession

    session = FakeSession(
        cookies=[{"name": "NID_AUT", "value": "x"}, {"name": "NID_SES", "value": "y"}],
        responder=responder,
    )
    return AdPostClient(session=session), session


def test_login_required() -> None:
    client, _ = make_client(lambda url, headers: (200, {"isLoggedIn": False}))
    with pytest.raises(AdPostError, match="로그인"):
        client.login_info()


def test_401_clear_message() -> None:
    client, _ = make_client(lambda url, headers: (401, {}))
    with pytest.raises(AdPostError) as caught:
        client.login_info()
    assert caught.value.status == 401


def test_summary() -> None:
    def responder(url, headers):
        if url.endswith("/api/logins"):
            return 200, {"isLoggedIn": True, "publisherId": 77, "userName": "지원"}
        if "/api/medias/" in url:
            return 200, {"data": [{"mediaId": 1, "mediaName": "블로그"}]}
        if "/api/report/sales" in url:
            return 200, {"data": [{"date": "2026-12-01", "impressionCnt": 100, "clickCnt": 2, "salesAmount": 300}]}
        if "/api/report/revenue" in url:
            return 200, {"data": [{"revenueAmount": 300}]}
        return 200, {}

    client, session = make_client(responder)
    report = client.summary("2026-12-01", "2026-12-01")
    assert report["ok"] is True
    assert report["publisherId"] == "77"
    assert report["sales"]["impressions"] == 100
    assert report["revenue"]["revenue"] == 300
    urls = [request["url"] for request in session.requests]
    assert any("startDate=2026-12-01" in url for url in urls)
    assert any("publisherId=77" in url for url in urls)


def test_summary_lines() -> None:
    text = "\n".join(
        summary_lines(
            {
                "range": {"start": "2026-12-01", "end": "2026-12-05"},
                "media": [{"name": "블로그"}],
                "sales": {"impressions": 1000, "clicks": 10, "ctr": 1.0, "sales": 500},
                "revenue": {"revenue": 500},
                "errors": [],
            }
        )
    )
    assert "노출 1,000" in text
    assert "예상 수익: 500원" in text
