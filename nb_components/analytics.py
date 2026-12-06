"""블로그 성과 — 네이버 크리에이터 어드바이저(Creator Advisor) 통계.

``https://creator-advisor.naver.com`` 이 화면에 그리는 것과 같은 API 를 같은
세션(쿠키)으로 부른다. 사용자 PC·확장 없이 피클/서버에서 돈다.

서명(실측, MachineManager ``extension/src/report/collector.ts``)::

    X-CA-Sig   = HMAC-SHA256("GET|/api/v6/...|<ts>|<nonce>", key)
    key        = 쿠키 __ca_key 값의 "." 앞부분
    X-CA-Ts    = epoch ms,  X-CA-Nonce = uuid4

``__ca_key`` 는 30분마다 만료된다(Max-Age=1800). 서명 없이
``/api/v6/accounts/channels`` 를 한 번 부르면 서버가 새 키를 내려준다 — 로그인이
풀린 것과는 무관하다.

엔드포인트는 2026-12-06 에 사이트 번들에서 확인한 것이다(``work/scratch/ca.js``).
사이트가 바뀌면 ``--endpoint`` 또는 환경변수로 바꿀 수 있다.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from .browser import BrowserSession

SITE = "https://creator-advisor.naver.com"
API_BASE = "/api/v6"
SEOUL = ZoneInfo("Asia/Seoul")

INTERVALS = ("day", "week", "month")
SERVICE = "naver_blog"
METRIC = "cv"
CONTENT_TYPE = "text"

#: 화면에서 확인한 경로 — 사이트가 바뀌면 환경변수 ``NB_CA_<이름>`` 으로 덮는다.
ENDPOINTS: dict[str, str] = {
    "channels": "/accounts/channels",
    "dashboard": "/dashboard/report",
    "view_count": "/integrated-analysis/view-count",
    "uv_count": "/integrated-analysis/uv-count",
    "popular_contents": "/inflow-analysis/popular-contents",
    "inflow_query": "/inflow-analysis/referrer-query",
    "inflow_domain": "/inflow-analysis/referrer-domain",
    "demo_distribution": "/integrated-analysis/demo-distribution",
    "device_distribution": "/integrated-analysis/device-distribution",
    "hour_distribution": "/integrated-analysis/hour-distribution",
    "content_summary": "/integrated-analysis/content-summary",
    "yesterday_summary": "/home/yesterday-summary",
    "soaring_contents": "/home/soaring-contents",
    "revenue_trend": "/revenue/trend",
    "impression_click": "/revenue/impression-click-trend",
    "search_trend": "/trend/search-inflow-trend",
}


def endpoint(name: str) -> str:
    """경로 하나 — ``NB_CA_VIEW_COUNT`` 같은 환경변수가 있으면 그것."""
    env = os.environ.get(f"NB_CA_{name.upper()}")
    return env or ENDPOINTS[name]


AGE_LABELS = {
    "01": "0-12세",
    "02": "13-18세",
    "03": "19-24세",
    "04": "25-29세",
    "05": "30-34세",
    "06": "35-39세",
    "07": "40-44세",
    "08": "45-49세",
    "09": "50-54세",
    "10": "55-59세",
    "11": "60세-",
}
GENDER_LABELS = {"f": "여성", "m": "남성", "female": "여성", "male": "남성"}

#: 서비스별 최소 조회 가능일 (common.ts)
MIN_DATE = {"day": "2025-01-01", "week": "2025-01-06", "month": "2025-01-01"}


class CAError(RuntimeError):
    """크리에이터 어드바이저 호출이 안 됐을 때."""

    def __init__(self, message: str, *, status: int = 0, code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


# ---------------------------------------------------------------------------
# 날짜
# ---------------------------------------------------------------------------


def pad(value: int) -> str:
    return str(value).zfill(2)


def to_date_str(value: datetime) -> str:
    return f"{value.year}-{pad(value.month)}-{pad(value.day)}"


def parse_date_str(text: str) -> datetime:
    year, month, day = (int(part) for part in str(text).split("-"))
    return datetime(year, month, day, tzinfo=SEOUL)


def normalize_date(value: str | datetime | None, interval: str = "day", *, today: datetime | None = None) -> str:
    """주간은 월요일, 월간은 1일로 내림 정렬한다. 없으면 '집계된 최근 기준일'."""
    if value is None:
        return latest_date(interval, today=today)
    if isinstance(value, datetime):
        at = value if value.tzinfo else value.replace(tzinfo=SEOUL)
    else:
        text = str(value).strip()
        if len(text) == 8 and text.isdigit():
            text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
        at = parse_date_str(text)
    at = at.astimezone(SEOUL)
    if interval == "week":
        at -= timedelta(days=at.weekday())
    elif interval == "month":
        at = at.replace(day=1)
    return to_date_str(at)


def latest_date(interval: str = "day", *, today: datetime | None = None) -> str:
    """집계가 끝나 조회 가능한 가장 최근 기준일 — 일간 어제, 주간 지난주 월요일, 월간 지난달 1일."""
    now = (today or datetime.now(SEOUL)).astimezone(SEOUL)
    if interval == "week":
        return normalize_date(now - timedelta(days=7), "week")
    if interval == "month":
        first = (now.replace(day=1) - timedelta(days=1)).replace(day=1)
        return to_date_str(first)
    return to_date_str(now - timedelta(days=1))


def shift_date(value: str, interval: str, steps: int) -> str:
    """기준일을 ``interval`` 단위로 옮긴다(음수면 과거)."""
    at = parse_date_str(value)
    if interval == "week":
        at += timedelta(weeks=steps)
    elif interval == "month":
        month = at.month - 1 + steps
        year = at.year + month // 12
        month = month % 12 + 1
        at = at.replace(year=year, month=month, day=1)
    else:
        at += timedelta(days=steps)
    return to_date_str(at)


def date_range(interval: str = "day", *, date: str | None = None, days: int = 7) -> tuple[str, str]:
    """``(startDate, endDate)`` — endDate 는 기준일, startDate 는 그보다 ``days-1`` 앞."""
    end = normalize_date(date, interval)
    start = shift_date(end, interval, -(max(1, days) - 1))
    earliest = MIN_DATE.get(interval)
    if earliest and start < earliest:
        start = normalize_date(earliest, interval)
    return start, end


# ---------------------------------------------------------------------------
# 서명
# ---------------------------------------------------------------------------


def signature_message(method: str, pathname: str, ts: str | int, nonce: str) -> str:
    return f"{method.upper()}|{pathname}|{ts}|{nonce}"


def sign_ca(message: str, key: str) -> str:
    """``X-CA-Sig`` — HMAC-SHA256 hex."""
    return hmac.new(key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def ca_headers(
    key: str,
    pathname: str,
    *,
    method: str = "GET",
    ts: str | int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    stamp = str(int(time.time() * 1000) if ts is None else ts)
    token = nonce or str(uuid.uuid4())
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-CA-Nonce": token,
        "X-CA-Ts": stamp,
        "X-CA-Sig": sign_ca(signature_message(method, pathname, stamp, token), key),
    }


def key_from_cookie(value: str | None) -> str | None:
    """``__ca_key`` 쿠키 값 → 서명 열쇠(``.`` 앞부분)."""
    if not value:
        return None
    from urllib.parse import unquote

    raw = unquote(value)
    return raw.split(".")[0] or None


# ---------------------------------------------------------------------------
# 응답 다듬기
# ---------------------------------------------------------------------------

_METRIC_KEYS = (
    "metricValue",
    "value",
    "count",
    "cv",
    "viewCount",
    "uvCount",
    "visitCount",
    "visitorCount",
    "amount",
    "revenue",
)
_DATE_KEYS = ("date", "statDate", "statDt", "dt", "day", "interval", "period")
_TITLE_KEYS = ("title", "contentTitle", "contentName", "name", "keyword", "query", "label")


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.replace(",", "").replace("원", "").replace("%", "").strip()
        try:
            return float(text) if "." in text else int(text)
        except ValueError:
            return None
    return None


def rows_of(data: Any) -> list[Any]:
    """응답 어디에 있든 행 목록을 꺼낸다 — ``data`` · ``result`` · ``list`` · ``items``."""
    if isinstance(data, list):
        return data
    if isinstance(data, Mapping):
        for key in ("data", "result", "list", "items", "contents", "rows", "ranking"):
            value = data.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, Mapping):
                nested = rows_of(value)
                if nested:
                    return nested
    return []


def _pick(row: Mapping[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def normalize_series(data: Any) -> dict[str, Any]:
    """시계열 → ``{"total": 합, "series": [{date, value}]}``."""
    if isinstance(data, Mapping) and not rows_of(data):
        pairs = [
            (key, value)
            for key, value in data.items()
            if _number(value) is not None and str(key)[:4].isdigit()
        ]
        if pairs:
            series = [{"date": str(key), "value": _number(value)} for key, value in sorted(pairs)]
            return {"total": sum(item["value"] for item in series if item["value"] is not None), "series": series}
    series = []
    for row in rows_of(data):
        if not isinstance(row, Mapping):
            continue
        value = _number(_pick(row, _METRIC_KEYS))
        if value is None:
            continue
        item: dict[str, Any] = {
            "date": str(_pick(row, _DATE_KEYS) or ""),
            "value": value,
        }
        average = _number(row.get("averageValue") or row.get("average"))
        if average is not None:
            item["average"] = average
        series.append(item)
    series.sort(key=lambda item: item["date"])
    return {
        "total": sum(item["value"] for item in series),
        "series": series,
    }


def normalize_ranking(data: Any, *, limit: int = 20) -> list[dict[str, Any]]:
    """인기 게시물·유입 검색어·유입 경로 → 순위 목록."""
    out = []
    for index, row in enumerate(rows_of(data)[:limit]):
        if not isinstance(row, Mapping):
            continue
        title = _pick(row, _TITLE_KEYS)
        if title is None and isinstance(row.get("content"), Mapping):
            title = _pick(row["content"], _TITLE_KEYS)
        value = _number(_pick(row, _METRIC_KEYS))
        out.append(
            {
                "rank": int(_number(row.get("rank")) or index + 1),
                "title": str(title or ""),
                "value": value,
                "contentId": row.get("contentId") or row.get("logNo"),
                "ratio": _number(row.get("ratio")),
                "raw": dict(row),
            }
        )
    return out


def normalize_distribution(data: Any) -> list[dict[str, Any]]:
    """성별·연령·기기·시간대 분포 → ``[{label, value, ratio}]``."""
    out = []
    for row in rows_of(data):
        if not isinstance(row, Mapping):
            continue
        key = _pick(row, ("age", "gender", "device", "hour", "code", "label", "name", "key"))
        value = _number(_pick(row, _METRIC_KEYS))
        ratio = _number(row.get("ratio") or row.get("percentage") or row.get("share"))
        label = str(row.get("label") or row.get("name") or key or "")
        if isinstance(key, str) and key in AGE_LABELS:
            label = AGE_LABELS[key]
        elif isinstance(key, str) and key in GENDER_LABELS:
            label = GENDER_LABELS[key]
        if not label and value is None:
            continue
        out.append({"label": label, "value": value, "ratio": ratio, "raw": dict(row)})
    return out


def normalize_channels(data: Any) -> list[dict[str, Any]]:
    out = []
    for row in rows_of(data):
        if not isinstance(row, Mapping):
            continue
        service = row.get("service") or row.get("serviceCode") or ""
        channel_id = row.get("channelId") or row.get("channelNo") or row.get("blogId") or ""
        name = row.get("channelName") or row.get("name") or row.get("title") or ""
        if not service and not channel_id:
            continue
        out.append(
            {
                "service": str(service),
                "channelId": str(channel_id),
                "name": str(name),
                "raw": dict(row),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 클라이언트
# ---------------------------------------------------------------------------


class CAClient:
    """크리에이터 어드바이저 API — 세션 쿠키 + X-CA-Sig."""

    def __init__(
        self,
        *,
        session: BrowserSession | None = None,
        storage_state: str | os.PathLike[str] | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        timeout_ms: int = 60000,
        blog_id: str | None = None,
    ) -> None:
        self._session = session
        self._owned = session is None
        self.storage_state = storage_state
        self.cookies_in = cookies
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.blog_id = blog_id
        self.key: str | None = None
        self._channel: dict[str, Any] | None = None

    def __enter__(self) -> "CAClient":
        self.open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def session(self) -> BrowserSession:
        if self._session is None:
            self._session = BrowserSession(
                storage_state=self.storage_state,
                cookies=self.cookies_in,
                headless=self.headless,
                timeout_ms=self.timeout_ms,
            )
        return self._session

    def open(self) -> "CAClient":
        self.session.start()
        self.session.goto(SITE)
        self.session.wait(0.5)
        return self

    def close(self) -> None:
        if self._owned and self._session is not None:
            self._session.close()
        self._session = None

    # -- 인증 --------------------------------------------------------------
    def ca_key(self, *, refresh: bool = False) -> str:
        """``__ca_key`` 쿠키에서 서명 열쇠를 읽는다. 없으면 한 번 발급 요청.

        ``refresh=True`` 면 쿠키에 남은 옛 열쇠를 쓰지 않고 새로 발급받는다
        (30분 만료 · CA_KEY_INVALID 때).
        """
        if self.key and not refresh:
            return self.key
        if not refresh:
            for cookie in self.session.cookies():
                if cookie.get("name") == "__ca_key":
                    finder = key_from_cookie(cookie.get("value"))
                    if finder:
                        self.key = finder
                        return finder
        # 서명 없이 한 번 부르면 서버가 __ca_key 를 내려준다 (실측)
        self._bare_fetch(endpoint("channels"))
        self.session.wait(0.4)
        for cookie in self.session.cookies():
            if cookie.get("name") == "__ca_key":
                finder = key_from_cookie(cookie.get("value"))
                if finder:
                    self.key = finder
                    return finder
        raise CAError(
            "크리에이터 어드바이저 인증 키(__ca_key)를 받지 못했습니다 — "
            "네이버 로그인 세션이 유효한지 확인해 주세요",
            status=401,
            code="NO_CA_KEY",
        )

    def _bare_fetch(self, path: str) -> dict[str, Any]:
        script = """async (url) => {
          const r = await fetch(url, {credentials: 'include', headers: {Accept: 'application/json'}});
          const t = await r.text();
          return {status: r.status, text: t.slice(0, 2000)};
        }"""
        return self.session.evaluate(script, f"{SITE}{path}") or {}

    # -- 호출 --------------------------------------------------------------
    def _request(self, path: str, params: Mapping[str, Any] | None, key: str) -> tuple[int, str]:
        from urllib.parse import urlencode

        clean = {name: value for name, value in (params or {}).items() if value not in (None, "")}
        pathname = f"{API_BASE}{path}"
        query = f"?{urlencode(clean)}" if clean else ""
        url = f"{SITE}{pathname}{query}"
        headers = ca_headers(key, pathname)
        script = """async (args) => {
          const r = await fetch(args.url, {credentials: 'include', headers: args.headers});
          const t = await r.text();
          return {status: r.status, text: t.slice(0, 500000), url: r.url};
        }"""
        result = self.session.evaluate(script, {"url": url, "headers": headers}) or {}
        return int(result.get("status") or 0), str(result.get("text") or "")

    def get(self, path: str, params: Mapping[str, Any] | None = None, *, retries: int = 1) -> Any:
        """API 하나 — 키 만료(403/CA_KEY_INVALID)면 한 번 갱신해 다시 건다."""
        key = self.ca_key()
        for attempt in range(retries + 1):
            status, text = self._request(path, params, key)
            data = _parse_json(text)
            code = str((data or {}).get("code") or "") if isinstance(data, Mapping) else ""
            if status == 200 and data is not None:
                return data
            if attempt == 0 and (status == 403 or code in ("CA_KEY_INVALID", "NO_CA_KEY")):
                try:
                    self.key = None
                    key = self.ca_key(refresh=True)
                except CAError as error:
                    raise CAError(str(error), status=error.status, code=error.code) from error
                continue
            if status == 401:
                raise CAError(
                    "네이버 로그인 세션이 확인되지 않습니다(401) — storage_state.json 이 만료됐을 수 있어요",
                    status=401,
                )
            if status == 403:
                raise CAError(
                    f"크리에이터 어드바이저가 요청을 거부했습니다(403{', ' + code if code else ''}) — "
                    "인증 키를 갱신해도 막히면 잠시 뒤 다시 시도해 주세요",
                    status=403,
                    code=code,
                )
            if status == 406:
                raise CAError(
                    "선택된 채널이 없습니다(406) — creator-advisor 에서 블로그 채널을 먼저 선택해 주세요",
                    status=406,
                )
            if status == 400:
                message = (data or {}).get("message") if isinstance(data, Mapping) else ""
                raise CAError(f"아직 집계되지 않은 기간입니다(400){': ' + str(message) if message else ''}", status=400)
            if status == 429:
                raise CAError("요청이 너무 잦습니다(429) — 잠시 뒤 다시 시도해 주세요", status=429)
            raise CAError(f"요청이 실패했습니다 (status {status}{', ' + code if code else ''})", status=status, code=code)
        raise CAError("요청이 실패했습니다", status=0)

    def params(self, **values: Any) -> dict[str, Any]:
        """서비스·채널을 채운 기본 파라미터."""
        channel = self.channel()
        out = {"service": SERVICE, "channelId": channel.get("channelId") or ""}
        out.update({key: value for key, value in values.items() if value is not None})
        return out

    # -- 채널 --------------------------------------------------------------
    def channels(self) -> list[dict[str, Any]]:
        return normalize_channels(self.get(endpoint("channels")))

    def channel(self, service: str = SERVICE) -> dict[str, Any]:
        """이 블로그의 채널 — 서비스가 naver_blog 인 것, 없으면 첫 채널."""
        if self._channel and self._channel.get("service") == service:
            return self._channel
        channels = self.channels()
        if not channels:
            raise CAError(
                "크리에이터 어드바이저에 연결된 채널이 없습니다 — creator-advisor 에서 채널을 먼저 연결해 주세요"
            )
        picked = next((item for item in channels if item.get("service") == service), None)
        if picked is None:
            picked = next(
                (item for item in channels if item.get("channelId") == self.blog_id),
                channels[0],
            )
        self._channel = picked
        return picked

    # -- 지표 --------------------------------------------------------------
    def view_series(self, interval: str = "day", *, date: str | None = None, days: int = 7) -> dict[str, Any]:
        start, end = date_range(interval, date=date, days=days)
        data = self.get(
            endpoint("view_count"),
            self.params(
                interval=interval,
                startDate=start,
                endDate=end,
                contentType=CONTENT_TYPE,
            ),
        )
        return {"range": {"start": start, "end": end}, **normalize_series(data)}

    def visitor_series(self, interval: str = "day", *, date: str | None = None, days: int = 7) -> dict[str, Any]:
        start, end = date_range(interval, date=date, days=days)
        data = self.get(
            endpoint("uv_count"),
            self.params(interval=interval, startDate=start, endDate=end, contentType=CONTENT_TYPE),
        )
        return {"range": {"start": start, "end": end}, **normalize_series(data)}

    def popular_contents(
        self, interval: str = "day", *, date: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("popular_contents"),
            self.params(
                metric=METRIC,
                contentType=CONTENT_TYPE,
                interval=interval,
                date=value,
                limit=limit,
                keyword="",
            ),
        )
        return normalize_ranking(data, limit=limit)

    def inflow_keywords(
        self, interval: str = "day", *, date: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("inflow_query"),
            self.params(metric=METRIC, interval=interval, date=value, limit=limit, ct=CONTENT_TYPE),
        )
        return normalize_ranking(data, limit=limit)

    def inflow_domains(
        self, interval: str = "day", *, date: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("inflow_domain"),
            self.params(metric=METRIC, interval=interval, date=value, limit=limit, ct=CONTENT_TYPE),
        )
        return normalize_ranking(data, limit=limit)

    def demographics(self, interval: str = "day", *, date: str | None = None) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("demo_distribution"),
            self.params(metric=METRIC, interval=interval, date=value),
        )
        return normalize_distribution(data)

    def devices(self, interval: str = "day", *, date: str | None = None) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("device_distribution"),
            self.params(metric=METRIC, interval=interval, date=value),
        )
        return normalize_distribution(data)

    def hours(self, *, date: str | None = None) -> list[dict[str, Any]]:
        value = normalize_date(date, "day")
        data = self.get(
            endpoint("hour_distribution"),
            self.params(date=value, metric=METRIC, contentType=CONTENT_TYPE),
        )
        return normalize_distribution(data)

    def yesterday_summary(self, *, date: str | None = None) -> Any:
        value = normalize_date(date, "day", today=None) if date else None
        params = self.params(**({"date": value} if value else {}))
        return self.get(endpoint("yesterday_summary"), params)

    def soaring_contents(self, interval: str = "day", *, date: str | None = None) -> list[dict[str, Any]]:
        value = normalize_date(date, interval)
        data = self.get(
            endpoint("soaring_contents"),
            self.params(interval=interval, date=value),
        )
        return normalize_ranking(data, limit=20)

    def revenue_trend(self, interval: str = "month", *, months: int = 6) -> dict[str, Any]:
        start, end = date_range(interval, days=months)
        data = self.get(
            endpoint("revenue_trend"),
            self.params(interval=interval, startDate=start, endDate=end, contentType=CONTENT_TYPE),
        )
        return {"range": {"start": start, "end": end}, **normalize_series(data)}


def _parse_json(text: str) -> Any:
    if not text:
        return None
    start = min(
        [index for index in (text.find("{"), text.find("[")) if index >= 0] or [-1]
    )
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# 한 번에
# ---------------------------------------------------------------------------


def blog_stats(
    client: CAClient,
    *,
    interval: str = "day",
    date: str | None = None,
    days: int = 7,
    limit: int = 20,
    include: Iterable[str] | None = None,
) -> dict[str, Any]:
    """블로그 성과 한 묶음 — 되는 것만 담고, 실패는 ``errors`` 에 남긴다."""
    if interval not in INTERVALS:
        raise ValueError(f"interval 은 {', '.join(INTERVALS)} 중 하나입니다")
    wanted = set(
        include
        or (
            "views",
            "visitors",
            "popular",
            "keywords",
            "referrers",
            "demographics",
            "devices",
            "hours",
            "soaring",
        )
    )
    channel = client.channel()
    report: dict[str, Any] = {
        "ok": True,
        "source": "creator-advisor",
        "channel": channel,
        "interval": interval,
        "date": normalize_date(date, interval),
        "errors": [],
    }

    def section(name: str, function) -> None:
        if name not in wanted:
            return
        try:
            report[name] = function()
        except CAError as error:
            report["errors"].append({"section": name, "error": str(error), "status": error.status})
        except Exception as error:  # noqa: BLE001 — 한 구역이 죽어도 나머지는 보여준다
            report["errors"].append({"section": name, "error": f"{type(error).__name__}: {error}"})

    section("views", lambda: client.view_series(interval, date=date, days=days))
    section("visitors", lambda: client.visitor_series(interval, date=date, days=days))
    section("popular", lambda: client.popular_contents(interval, date=date, limit=limit))
    section("keywords", lambda: client.inflow_keywords(interval, date=date, limit=limit))
    section("referrers", lambda: client.inflow_domains(interval, date=date, limit=limit))
    section("demographics", lambda: client.demographics(interval, date=date))
    section("devices", lambda: client.devices(interval, date=date))
    section("hours", lambda: client.hours(date=date))
    section("soaring", lambda: client.soaring_contents(interval, date=date))

    report["ok"] = not report["errors"]
    return report


def summary_lines(report: Mapping[str, Any]) -> list[str]:
    """사람이 읽을 요약 — CLI ``--text`` 와 MCP 응답에 쓴다."""
    lines = []
    channel = report.get("channel") or {}
    interval = {"day": "일간", "week": "주간", "month": "월간"}.get(str(report.get("interval")), str(report.get("interval")))
    lines.append(f"블로그: {channel.get('name') or channel.get('channelId') or '?'} · {interval} · {report.get('date')}")
    views = report.get("views") or {}
    visitors = report.get("visitors") or {}
    if views:
        lines.append(f"조회수: {_fmt(views.get('total'))}회 (기간 합)")
        series = views.get("series") or []
        if series:
            lines.append("  " + " · ".join(f"{item['date']}: {_fmt(item['value'])}" for item in series[-7:]))
    if visitors:
        lines.append(f"방문자(순): {_fmt(visitors.get('total'))}명 (기간 합)")
    popular = report.get("popular") or []
    if popular:
        lines.append("인기 게시물:")
        for item in popular[:5]:
            lines.append(f"  {item['rank']}. {item['title']} — {_fmt(item.get('value'))}")
    keywords = report.get("keywords") or []
    if keywords:
        lines.append("유입 검색어: " + ", ".join(f"{item['title']}({_fmt(item.get('value'))})" for item in keywords[:8]))
    demographics = report.get("demographics") or []
    if demographics:
        lines.append(
            "방문자 분포: "
            + ", ".join(f"{item['label']} {round((item.get('ratio') or 0) * 100, 1)}%" if item.get("ratio") else f"{item['label']} {_fmt(item.get('value'))}" for item in demographics[:8])
        )
    for error in report.get("errors") or []:
        lines.append(f"(!) {error['section']}: {error['error']}")
    return lines


def _fmt(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "-"
    if isinstance(number, float) and number != int(number):
        return f"{number:,.1f}"
    return f"{int(number):,}"
