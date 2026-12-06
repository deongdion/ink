from __future__ import annotations

import hashlib
import hmac
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from nb_components import analytics
from nb_components.analytics import (
    CAClient,
    CAError,
    blog_stats,
    ca_headers,
    date_range,
    key_from_cookie,
    latest_date,
    normalize_channels,
    normalize_distribution,
    normalize_ranking,
    normalize_series,
    normalize_date,
    sign_ca,
    signature_message,
    summary_lines,
)

SEOUL = ZoneInfo("Asia/Seoul")


# ---------------------------------------------------------------------------
# 서명 · 날짜
# ---------------------------------------------------------------------------


def test_signature_message_format() -> None:
    assert signature_message("get", "/api/v6/x", 123, "n") == "GET|/api/v6/x|123|n"


def test_sign_ca_matches_hmac() -> None:
    expected = hmac.new(b"key", b"GET|/api/v6/x|1|abc", hashlib.sha256).hexdigest()
    assert sign_ca("GET|/api/v6/x|1|abc", "key") == expected
    assert len(expected) == 64


def test_ca_headers_are_consistent() -> None:
    headers = ca_headers("key", "/api/v6/accounts/channels", ts=1700000000000, nonce="nonce-1")
    message = "GET|/api/v6/accounts/channels|1700000000000|nonce-1"
    assert headers["X-CA-Ts"] == "1700000000000"
    assert headers["X-CA-Nonce"] == "nonce-1"
    assert headers["X-CA-Sig"] == sign_ca(message, "key")


def test_key_from_cookie() -> None:
    assert key_from_cookie("abc.def") == "abc"
    assert key_from_cookie("abc%2Edef") == "abc"
    assert key_from_cookie("") is None
    assert key_from_cookie(None) is None


def test_normalize_date_day() -> None:
    assert normalize_date("2026-12-06", "day") == "2026-12-06"
    assert normalize_date("20261206", "day") == "2026-12-06"


def test_normalize_date_week_is_monday() -> None:
    # 2026-12-06 은 일요일 → 그 주 월요일 11-30
    assert normalize_date("2026-12-06", "week") == "2026-11-30"


def test_normalize_date_month_is_first() -> None:
    assert normalize_date("2026-12-06", "month") == "2026-12-01"


def test_latest_date() -> None:
    today = datetime(2026, 12, 6, tzinfo=SEOUL)
    assert latest_date("day", today=today) == "2026-12-05"
    # 12-06(일)에서 7일 전은 11-29(일) → 그 주 월요일 11-23 (common.ts 와 같다)
    assert latest_date("week", today=today) == "2026-11-23"
    assert latest_date("month", today=today) == "2026-11-01"


def test_date_range() -> None:
    start, end = date_range("day", date="2026-12-05", days=7)
    assert (start, end) == ("2026-11-29", "2026-12-05")


def test_date_range_clamps_to_min() -> None:
    start, end = date_range("day", date="2025-01-02", days=10)
    assert start == "2025-01-01"


# ---------------------------------------------------------------------------
# 응답 다듬기
# ---------------------------------------------------------------------------


def test_normalize_series_rows() -> None:
    report = normalize_series({"data": [{"date": "2026-12-02", "metricValue": 150}, {"date": "2026-12-01", "metricValue": 100}]})
    assert report["total"] == 250
    assert [item["date"] for item in report["series"]] == ["2026-12-01", "2026-12-02"]


def test_normalize_series_mapping() -> None:
    report = normalize_series({"2026-12-01": 10, "2026-12-02": 20})
    assert report["total"] == 30
    assert len(report["series"]) == 2


def test_normalize_ranking() -> None:
    rows = normalize_ranking(
        {"data": [{"rank": 1, "contentTitle": "첫 글", "metricValue": 100}, {"title": "둘째", "count": 50}]}
    )
    assert rows[0] == {**rows[0], "rank": 1, "title": "첫 글", "value": 100}
    assert rows[1]["rank"] == 2
    assert rows[1]["title"] == "둘째"


def test_normalize_distribution_labels() -> None:
    rows = normalize_distribution({"data": [{"age": "05", "ratio": 0.42}, {"gender": "f", "ratio": 0.58}]})
    assert rows[0]["label"] == "30-34세"
    assert rows[1]["label"] == "여성"


def test_normalize_channels() -> None:
    channels = normalize_channels({"data": [{"service": "naver_blog", "channelId": "deongdion", "channelName": "블로그"}]})
    assert channels == [{"service": "naver_blog", "channelId": "deongdion", "name": "블로그", "raw": channels[0]["raw"]}]


# ---------------------------------------------------------------------------
# 클라이언트
# ---------------------------------------------------------------------------

CHANNELS = {"data": [{"service": "naver_blog", "channelId": "deongdion", "channelName": "블로그"}]}


def make_client(responder=None):
    from tests.conftest import FakeSession

    session = FakeSession(
        cookies=[{"name": "__ca_key", "value": "ca-key.sig"}],
        responder=responder or (lambda url, headers: (200, CHANNELS)),
    )
    return CAClient(session=session), session


def test_client_signs_requests() -> None:
    client, session = make_client()
    channels = client.channels()
    assert channels[0]["channelId"] == "deongdion"
    request = session.requests[-1]
    assert request["url"].startswith("https://creator-advisor.naver.com/api/v6/accounts/channels")
    headers = request["headers"]
    message = signature_message("GET", "/api/v6/accounts/channels", headers["X-CA-Ts"], headers["X-CA-Nonce"])
    assert headers["X-CA-Sig"] == sign_ca(message, "ca-key")


def test_client_issues_key_when_missing() -> None:
    from tests.conftest import FakeSession

    cookies: list[dict] = []

    def responder(url, headers):
        if "accounts/channels" in url and not headers:
            cookies.append({"name": "__ca_key", "value": "fresh.1"})
            return 200, {"received": True}
        return 200, CHANNELS

    session = FakeSession(cookies=cookies, responder=responder)
    client = CAClient(session=session)
    assert client.ca_key() == "fresh"
    assert session.requests[0]["headers"] == {}


def test_client_retries_on_key_invalid() -> None:
    from tests.conftest import FakeSession

    calls = {"n": 0}
    cookies = [{"name": "__ca_key", "value": "old.1"}]

    def responder(url, headers):
        calls["n"] += 1
        if calls["n"] == 1:
            return 403, {"code": "CA_KEY_INVALID"}
        if "accounts/channels" in url and not headers:
            cookies[0] = {"name": "__ca_key", "value": "new.1"}
            return 200, {"ok": True}
        return 200, CHANNELS

    session = FakeSession(cookies=cookies, responder=responder)
    client = CAClient(session=session)
    assert client.channels()[0]["channelId"] == "deongdion"
    assert calls["n"] == 3


def test_client_401_raises() -> None:
    client, _ = make_client(lambda url, headers: (401, {"code": "UNAUTHORIZED"}))
    with pytest.raises(CAError, match="로그인 세션"):
        client.channels()


def test_client_406_raises() -> None:
    client, _ = make_client(lambda url, headers: (406, {}))
    with pytest.raises(CAError, match="채널"):
        client.channels()


def test_client_400_raises() -> None:
    client, _ = make_client(lambda url, headers: (400, {"message": "not ready"}))
    with pytest.raises(CAError, match="집계"):
        client.channels()


# ---------------------------------------------------------------------------
# 한 번에
# ---------------------------------------------------------------------------


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def channel(self):
        return {"service": "naver_blog", "channelId": "deongdion", "name": "블로그"}

    def view_series(self, interval="day", date=None, days=7):
        self.calls.append("views")
        return {"total": 250, "series": [{"date": "2026-12-01", "value": 100}, {"date": "2026-12-02", "value": 150}]}

    def visitor_series(self, interval="day", date=None, days=7):
        self.calls.append("visitors")
        return {"total": 120, "series": []}

    def popular_contents(self, interval="day", date=None, limit=20):
        self.calls.append("popular")
        return [{"rank": 1, "title": "인기 글", "value": 90}]

    def inflow_keywords(self, interval="day", date=None, limit=20):
        self.calls.append("keywords")
        return [{"rank": 1, "title": "검색어", "value": 30}]

    def inflow_domains(self, interval="day", date=None, limit=20):
        self.calls.append("referrers")
        return [{"rank": 1, "title": "m.search.naver.com", "value": 20}]

    def demographics(self, interval="day", date=None):
        self.calls.append("demographics")
        return [{"label": "여성", "ratio": 0.6}]

    def devices(self, interval="day", date=None):
        self.calls.append("devices")
        return [{"label": "모바일", "ratio": 0.8}]

    def hours(self, date=None):
        self.calls.append("hours")
        return []

    def soaring_contents(self, interval="day", date=None):
        self.calls.append("soaring")
        return []


def test_blog_stats_collects_sections() -> None:
    client = FakeClient()
    report = blog_stats(client, interval="day", date="2026-12-02", days=2)
    assert report["ok"] is True
    assert report["views"]["total"] == 250
    assert report["popular"][0]["title"] == "인기 글"
    assert set(client.calls) == {"views", "visitors", "popular", "keywords", "referrers", "demographics", "devices", "hours", "soaring"}


def test_blog_stats_partial_failure() -> None:
    class Broken(FakeClient):
        def popular_contents(self, *args, **kwargs):
            raise CAError("없음", status=400)

    report = blog_stats(Broken(), include=["views", "popular"])
    assert report["ok"] is False
    assert report["errors"][0]["section"] == "popular"
    assert report["views"]["total"] == 250


def test_summary_lines() -> None:
    report = blog_stats(FakeClient(), date="2026-12-02", include=["views", "visitors", "popular", "keywords"])
    text = "\n".join(summary_lines(report))
    assert "조회수: 250회" in text
    assert "인기 게시글" in text or "인기 게시물" in text
    assert "검색어" in text
