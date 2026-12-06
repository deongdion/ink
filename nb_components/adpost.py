"""애드포스트 성과 — 네이버 애드포스트(adpost.naver.com) 수익·노출·클릭.

같은 네이버 로그인 세션(``storage_state.json`` 또는 NID_AUT/NID_SES 쿠키)으로
``adpost.naver.com`` 이 화면에 그리는 것과 같은 API 를 부른다. 사용자 PC·확장은
필요 없다.

엔드포인트는 2026-12-06 에 사이트 번들(``ServiceEntry.js``)에서 확인했다::

    /api/logins                                   로그인·게시자 정보
    /api/medias/{publisherId}                     내 매체(블로그) 목록
    /api/report/sales?startDate&endDate&publisherId    노출·클릭·CTR·매출
    /api/report/revenue?startDate&endDate&publisherId&clipRequired=true  예상 수익
    /api/report/revenue/daily?requestDate&publisherId   일별 수익
    /api/report/payment?startDate&endDate&publisherId   지급 내역
    /api/dashboards/revenue/{publisherId}         수익 요약
    /api/dashboards/publisher/{publisherId}       게시자 요약
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from .browser import BrowserSession
from .analytics import _number, _parse_json

SITE = "https://adpost.naver.com"
SEOUL = ZoneInfo("Asia/Seoul")

ENDPOINTS = {
    "login": "/api/logins",
    "media": "/api/medias/{publisherId}",
    "sales": "/api/report/sales",
    "revenue": "/api/report/revenue",
    "revenue_daily": "/api/report/revenue/daily",
    "payment": "/api/report/payment",
    "clip_revenue": "/api/report/clipRevenue",
    "revenue_dashboard": "/api/dashboards/revenue/{publisherId}",
    "publisher_dashboard": "/api/dashboards/publisher/{publisherId}",
    "recent_payment": "/api/revenue/payment/recent",
    "review_history": "/api/report/review/history",
}


class AdPostError(RuntimeError):
    """애드포스트 조회가 안 됐을 때."""

    def __init__(self, message: str, *, status: int = 0, code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


NOT_LOGGED_IN = (
    "애드포스트에 로그인되어 있지 않습니다 — 네이버 아이디로 adpost.naver.com 에 로그인돼 있는지, "
    "애드포스트에 가입·승인됐는지 확인해 주세요"
)


def pad(value: int) -> str:
    return str(value).zfill(2)


def to_date_str(value: datetime) -> str:
    return f"{value.year}-{pad(value.month)}-{pad(value.day)}"


def parse_date(value: str | datetime | None) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=SEOUL)
    if value is None:
        return datetime.now(SEOUL)
    text = str(value).strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    year, month, day = (int(part) for part in text.split("-"))
    return datetime(year, month, day, tzinfo=SEOUL)


def default_range(days: int = 7, *, today: datetime | None = None) -> tuple[str, str]:
    """최근 ``days`` 일 — 애드포스트는 전날까지 확정이라 끝을 어제로 둔다."""
    end = (today or datetime.now(SEOUL)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    start = end - timedelta(days=max(1, days) - 1)
    return to_date_str(start), to_date_str(end)


# ---------------------------------------------------------------------------
# 응답 다듬기
# ---------------------------------------------------------------------------

_IMPRESSION_KEYS = ("impressionCnt", "impressionCount", "exposureCount", "impressions", "exposure")
_CLICK_KEYS = ("clickCnt", "clickCount", "clicks", "click")
_SALES_KEYS = ("salesAmount", "sales", "revenueAmount", "revenue", "amount", "earning")
_CTR_KEYS = ("ctr", "CTR", "clickRate")


def _walk_dicts(value: Any, *, depth: int = 0) -> Iterable[Mapping[str, Any]]:
    if depth > 6:
        return
    if isinstance(value, Mapping):
        yield value
        for item in value.values():
            yield from _walk_dicts(item, depth=depth + 1)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_dicts(item, depth=depth + 1)


def _first(row: Mapping[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def _sum_key(data: Any, keys: Iterable[str]) -> tuple[float | int | None, list[dict[str, Any]]]:
    """응답의 **행 목록**에서 그 열쇠의 합을 낸다.

    목록 안의 사전만 행으로 센다 — 감싸는 사전(`{"data": [...], "total": ...}`)을
    같이 더하면 두 번 세기 때문이다. 목록이 없으면 맨 바깥 사전 하나를 쓴다.
    """
    rows: list[dict[str, Any]] = []

    def walk(value: Any, in_list: bool = False) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item, True)
        elif isinstance(value, Mapping):
            number = _number(_first(value, keys))
            if number is not None and in_list:
                label = str(value.get("date") or value.get("mediaName") or value.get("name") or "")
                rows.append({"label": label, "value": number, "raw": dict(value)})
            elif number is None:
                for item in value.values():
                    walk(item, in_list)

    walk(data)
    if rows:
        return sum(row["value"] for row in rows), rows
    if isinstance(data, Mapping):
        number = _number(_first(data, keys))
        if number is not None:
            return number, [{"label": "", "value": number, "raw": dict(data)}]
    return None, []


def normalize_sales(data: Any) -> dict[str, Any]:
    """노출·클릭·CTR·매출."""
    impressions, impression_rows = _sum_key(data, _IMPRESSION_KEYS)
    clicks, click_rows = _sum_key(data, _CLICK_KEYS)
    sales, sales_rows = _sum_key(data, _SALES_KEYS)
    ctr = _number(_first(data, _CTR_KEYS)) if isinstance(data, Mapping) else None
    if ctr is None and impressions and clicks is not None:
        ctr = round(clicks / impressions * 100, 2) if impressions else None
    return {
        "impressions": impressions,
        "clicks": clicks,
        "ctr": ctr,
        "sales": sales,
        "rows": sales_rows or impression_rows or click_rows,
    }


def normalize_revenue(data: Any) -> dict[str, Any]:
    """예상 수익."""
    total, rows = _sum_key(data, _SALES_KEYS)
    return {"revenue": total, "rows": rows}


def normalize_media(data: Any) -> list[dict[str, Any]]:
    out = []
    for row in _walk_dicts(data):
        media_id = row.get("mediaId") or row.get("mediaNo") or row.get("id")
        name = row.get("mediaName") or row.get("name") or row.get("title")
        if media_id is None and not name:
            continue
        if media_id is None:
            continue
        out.append(
            {
                "mediaId": str(media_id),
                "name": str(name or ""),
                "type": str(row.get("mediaType") or row.get("type") or ""),
                "status": str(row.get("status") or row.get("mediaStatus") or ""),
                "raw": dict(row),
            }
        )
    # 중복 제거
    seen = set()
    unique = []
    for item in out:
        if item["mediaId"] in seen:
            continue
        seen.add(item["mediaId"])
        unique.append(item)
    return unique


def parse_report_table(rows: list[list[str]]) -> dict[str, Any]:
    """보고서 화면 표 → 숫자. API 가 막혔을 때의 마지막 길."""
    numbers: dict[str, Any] = {"impressions": None, "clicks": None, "ctr": None, "sales": None}
    for row in rows:
        cells = [str(cell).strip() for cell in row if str(cell).strip()]
        if len(cells) < 2:
            continue
        label = cells[0]
        value = _number(cells[1])
        if value is None:
            continue
        if "노출" in label or "조회" in label:
            numbers["impressions"] = value
        elif "클릭" in label:
            numbers["clicks"] = value
        elif "CTR" in label.upper():
            numbers["ctr"] = value
        elif "매출" in label or "수익" in label:
            numbers["sales"] = value
    return {"source": "html", **numbers, "rows": rows}


# ---------------------------------------------------------------------------
# 클라이언트
# ---------------------------------------------------------------------------


class AdPostClient:
    def __init__(
        self,
        *,
        session: BrowserSession | None = None,
        storage_state: str | os.PathLike[str] | Mapping[str, Any] | None = None,
        cookies: Iterable[Mapping[str, Any]] | None = None,
        headless: bool = True,
        timeout_ms: int = 60000,
    ) -> None:
        self._session = session
        self._owned = session is None
        self.storage_state = storage_state
        self.cookies_in = cookies
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._login: dict[str, Any] | None = None

    def __enter__(self) -> "AdPostClient":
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

    def open(self) -> "AdPostClient":
        self.session.start()
        self.session.goto(f"{SITE}/main")
        self.session.wait(0.5)
        return self

    def close(self) -> None:
        if self._owned and self._session is not None:
            self._session.close()
        self._session = None

    # -- 호출 --------------------------------------------------------------
    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        from urllib.parse import urlencode

        clean = {name: value for name, value in (params or {}).items() if value not in (None, "")}
        url = f"{SITE}{path}{'?' + urlencode(clean) if clean else ''}"
        script = """async (args) => {
          const r = await fetch(args.url, {credentials: 'include', headers: {Accept: 'application/json'}});
          const t = await r.text();
          return {status: r.status, text: t.slice(0, 500000), url: r.url};
        }"""
        result = self.session.evaluate(script, {"url": url}) or {}
        status = int(result.get("status") or 0)
        data = _parse_json(str(result.get("text") or ""))
        if status == 200 and data is not None:
            return data
        if status in (401, 403):
            raise AdPostError(NOT_LOGGED_IN if status == 401 else "애드포스트 이용 권한이 없습니다(403) — 가입·심사 상태를 확인해 주세요", status=status)
        if status == 404:
            raise AdPostError("애드포스트 게시자 정보를 찾지 못했습니다(404)", status=404)
        raise AdPostError(f"애드포스트 요청이 실패했습니다 (status {status})", status=status)

    # -- 로그인·매체 -------------------------------------------------------
    def login_info(self) -> dict[str, Any]:
        if self._login:
            return self._login
        data = self.get(ENDPOINTS["login"])
        if isinstance(data, Mapping) and data.get("isLoggedIn") is False:
            raise AdPostError(NOT_LOGGED_IN, status=401)
        if isinstance(data, Mapping) and isinstance(data.get("loginInfo"), Mapping):
            data = {**data, **data["loginInfo"]}
        self._login = dict(data) if isinstance(data, Mapping) else {"raw": data}
        return self._login

    @property
    def publisher_id(self) -> str:
        info = self.login_info()
        value = info.get("publisherId") or info.get("userId") or info.get("id")
        if not value:
            raise AdPostError(NOT_LOGGED_IN, status=401)
        return str(value)

    def media(self) -> list[dict[str, Any]]:
        data = self.get(ENDPOINTS["media"].format(publisherId=self.publisher_id))
        return normalize_media(data)

    def dashboard(self) -> dict[str, Any]:
        data = self.get(ENDPOINTS["revenue_dashboard"].format(publisherId=self.publisher_id))
        return {"raw": data, **normalize_revenue(data)}

    # -- 보고서 ------------------------------------------------------------
    def sales(self, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        start, end = _range(start, end)
        data = self.get(
            ENDPOINTS["sales"],
            {"startDate": start, "endDate": end, "publisherId": self.publisher_id},
        )
        return {"range": {"start": start, "end": end}, **normalize_sales(data), "raw": data}

    def revenue(self, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        start, end = _range(start, end)
        data = self.get(
            ENDPOINTS["revenue"],
            {
                "startDate": start,
                "endDate": end,
                "publisherId": self.publisher_id,
                "clipRequired": "true",
            },
        )
        return {"range": {"start": start, "end": end}, **normalize_revenue(data), "raw": data}

    def revenue_daily(self, date: str | None = None) -> dict[str, Any]:
        request_date = (parse_date(date) if date else datetime.now(SEOUL) - timedelta(days=1))
        data = self.get(
            ENDPOINTS["revenue_daily"],
            {"requestDate": to_date_str(request_date), "publisherId": self.publisher_id},
        )
        return {"date": to_date_str(request_date), **normalize_revenue(data), "raw": data}

    def payment(self, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        start, end = _range(start, end)
        data = self.get(
            ENDPOINTS["payment"],
            {"startDate": start, "endDate": end, "publisherId": self.publisher_id},
        )
        return {"range": {"start": start, "end": end}, "raw": data}

    def report_table(self, report: str = "revenue") -> dict[str, Any]:
        """화면 표를 직접 읽는다 — API 가 막혔을 때의 폴백."""
        path = {"revenue": "/report/revenue", "sales": "/report/sales", "payment": "/report/payment"}.get(report, "/report/revenue")
        self.session.goto(f"{SITE}{path}")
        self.session.wait(2.0)
        script = """() => {
          const rows = [];
          document.querySelectorAll('table tr').forEach(tr => {
            const cells = [];
            tr.querySelectorAll('th, td').forEach(td => cells.push((td.innerText || '').trim()));
            if (cells.length) rows.push(cells);
          });
          return rows.slice(0, 200);
        }"""
        rows = self.session.evaluate(script) or []
        return parse_report_table(rows)

    def summary(self, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        """한 번에 — 로그인·매체·매출·예상 수익."""
        start, end = _range(start, end)
        out: dict[str, Any] = {
            "ok": True,
            "source": "adpost",
            "range": {"start": start, "end": end},
            "errors": [],
        }
        try:
            info = self.login_info()
            out["publisherId"] = self.publisher_id
            out["login"] = {key: value for key, value in info.items() if key in ("isLoggedIn", "publisherId", "userName", "nickName", "status")}
        except AdPostError:
            raise
        for name, function in (("media", self.media), ("sales", lambda: self.sales(start, end)), ("revenue", lambda: self.revenue(start, end))):
            try:
                out[name] = function()
            except AdPostError as error:
                if error.status in (401, 403):
                    raise
                out["errors"].append({"section": name, "error": str(error), "status": error.status})
        out["ok"] = not out["errors"]
        return out


def _range(start: str | None, end: str | None) -> tuple[str, str]:
    if start and end:
        return to_date_str(parse_date(start)), to_date_str(parse_date(end))
    default_start, default_end = default_range()
    return (to_date_str(parse_date(start)) if start else default_start, to_date_str(parse_date(end)) if end else default_end)


def summary_lines(report: Mapping[str, Any]) -> list[str]:
    lines = [f"애드포스트 · {report.get('range', {}).get('start')} ~ {report.get('range', {}).get('end')}"]
    sales = report.get("sales") or {}
    revenue = report.get("revenue") or {}
    media = report.get("media") or []
    if media:
        lines.append("매체: " + ", ".join(f"{item.get('name') or item.get('mediaId')}" for item in media[:5]))
    if sales:
        lines.append(
            f"노출 {_fmt(sales.get('impressions'))} · 클릭 {_fmt(sales.get('clicks'))} · "
            f"CTR {sales.get('ctr') if sales.get('ctr') is not None else '-'}% · 매출 {_fmt(sales.get('sales'))}원"
        )
    if revenue:
        lines.append(f"예상 수익: {_fmt(revenue.get('revenue'))}원")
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
