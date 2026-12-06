"""키워드 발굴·검증 — 자동완성으로 넓히고, 문서 수·상위 글 품질로 걸러낸다.

자료(``pdf/07고단가황금키워드100선.md``, ``pdf/06연간수익형키워드2026.md``,
``pdf/01AI블로그로한달만에월700만원.md``, ``pdf/023네이버블로그수익화월2000만원완전가이드.md``
14~15장)의 두 단계를 명령으로 만든 것이다.

1. **확장** — 네이버·구글 자동완성이 실제로 제안하는 말만 모아 후보를 만든다.
   검색량·경쟁도는 여기서 알 수 없다.
2. **검증(``--verify``)** — 자료가 말하는 세 가지를 한 번에 본다.

   * **문서 수(발행량)** — 블로그 탭 검색의 전체 건수
   * **상위 5개 글 품질** — 제목에 키워드가 들어갔는지, 본문 글자 수, 사진 수,
     표·소제목, 최신성(30일 이내 비율)을 모아 평균을 낸다
   * **월간 검색량** — 네이버 검색광고 API 키(``NAVER_AD_API_KEY`` ·
     ``NAVER_AD_SECRET_KEY`` · ``NAVER_AD_CUSTOMER_ID``)가 있으면 조회한다.
     키가 없어도 오류 없이 문서 수·상위 글 품질만으로 **황금키워드/경쟁도 점수(0~100)와
     등급·판정 이유**를 낸다.

검색광고 API 는 ``POST https://api.searchad.naver.com/keywordstool`` 이고 서명은
``HMAC-SHA256(secret, "{timestamp}.POST./keywordstool")`` 을 base64 로 감싼 값이다
(헤더 ``X-Timestamp`` · ``X-API-KEY`` · ``X-Customer`` · ``X-Signature``).

    nbblog keyword "여행용품" --limit 40
    nbblog keyword "일본 eSIM" --verify --limit 5
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Callable, Iterable, Mapping
from zoneinfo import ZoneInfo

from . import net, research
from .net import UA_MOBILE, NetError

NAVER_SUGGEST = "https://ac.search.naver.com/nx/ac"
GOOGLE_SUGGEST = "https://suggestqueries.google.com/complete/search"
SEARCHAD_URL = "https://api.searchad.naver.com/keywordstool"

ENV_AD_KEY = "NAVER_AD_API_KEY"
ENV_AD_SECRET = "NAVER_AD_SECRET_KEY"
ENV_AD_CUSTOMER = "NAVER_AD_CUSTOMER_ID"

SEOUL = ZoneInfo("Asia/Seoul")

GRADES = ((75, "황금키워드"), (60, "도전 가능"), (45, "경쟁 보통"), (0, "경쟁 치열"))

#: 섹션 블로그 검색이 문서 수를 잘라 주는 지점(실측 2026-12-06 — 어떤 검색어든 1,000 이하거나 1,000).
SECTION_TOTAL_CAP = 1000


def _get(url: str, timeout: float = 8.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA_MOBILE, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001 - 네트워크는 어떤 예외든 같은 신호로 다룬다
        raise NetError(f"자동완성을 읽지 못했습니다: {error}", url=url) from error


def naver_suggest(seed: str, *, timeout: float = 8.0) -> list[str]:
    query = urllib.parse.urlencode({
        "q": seed, "con": "1", "frm": "nv", "ans": "2", "r_format": "json",
        "r_enc": "UTF-8", "r_unicode": "0", "t_koreng": "1", "run": "2", "rev": "4",
        "q_enc": "UTF-8", "st": "100",
    })
    raw = _get(f"{NAVER_SUGGEST}?{query}", timeout=timeout)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    items = (data.get("items") or [[]])[0] or []
    return [str(item[0]) for item in items if item]


def google_suggest(seed: str, *, timeout: float = 8.0) -> list[str]:
    query = urllib.parse.urlencode({"client": "firefox", "hl": "ko", "q": seed})
    raw = _get(f"{GOOGLE_SUGGEST}?{query}", timeout=timeout)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(word) for word in (data[1] if len(data) > 1 else [])]


def expand(seeds: Iterable[str], *, extra_words: Iterable[str] = (),
           limit: int = 40, timeout: float = 8.0) -> dict[str, Any]:
    """씨앗 키워드 + 꼬리말(방법·후기·조건…)로 자동완성을 긁어 후보를 모은다."""
    seeds = [s.strip() for s in seeds if s and s.strip()]
    if not seeds:
        raise ValueError("씨앗 키워드가 필요합니다.")
    tails = [""] + [w for w in extra_words if w] if extra_words else [""]

    scores: dict[str, int] = {}
    sources: dict[str, set[str]] = {}
    for seed in seeds:
        for tail in tails:
            probe = f"{seed} {tail}".strip()
            for name, fn in (("naver", naver_suggest), ("google", google_suggest)):
                try:
                    words = fn(probe, timeout=timeout)
                except NetError:
                    continue
                for word in words:
                    word = word.strip()
                    if not word or word == seed:
                        continue
                    scores[word] = scores.get(word, 0) + 1
                    sources.setdefault(word, set()).add(name)

    ranked = sorted(scores.items(), key=lambda item: (-item[1], len(item[0]), item[0]))[:limit]
    items = [{"keyword": word, "hits": hits, "sources": sorted(sources.get(word, ()))} for word, hits in ranked]
    return {
        "ok": True,
        "seeds": seeds,
        "count": len(items),
        "items": items,
        "keywords": [item["keyword"] for item in items],
    }


def summary_lines(result: Mapping[str, Any]) -> list[str]:
    seeds = ", ".join(result.get("seeds") or [])
    lines = [f"키워드 후보 {result.get('count')}개 (씨앗: {seeds})"]
    lines.extend(f"- {item['keyword']}" for item in (result.get("items") or [])[:20])
    return lines


# ---------------------------------------------------------------------------
# 월간 검색량 — 네이버 검색광고 API
# ---------------------------------------------------------------------------


def ad_credentials() -> dict[str, str] | None:
    """환경변수 세 가지가 다 있을 때만 검색광고 API 자격을 돌려준다."""
    key = (os.environ.get(ENV_AD_KEY) or "").strip()
    secret = (os.environ.get(ENV_AD_SECRET) or "").strip()
    customer = (os.environ.get(ENV_AD_CUSTOMER) or "").strip()
    if not (key and secret and customer):
        return None
    return {"apiKey": key, "secretKey": secret, "customerId": customer}


def ad_signature(secret: str, timestamp: str, method: str, path: str) -> str:
    message = f"{timestamp}.{method}.{path}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def _ad_post(url: str, body: bytes, headers: Mapping[str, str], timeout: float) -> str:
    request = urllib.request.Request(url, data=body, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 정해진 주소
            return response.read().decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001 - 네트워크·인증 실패는 같은 신호로
        raise NetError(f"검색광고 API 를 부르지 못했습니다: {error}", url=url) from error


def parse_count(value: Any) -> tuple[int, bool]:
    """``"< 10"`` 같은 표기 → (숫자, 정확한지). 0.5 미만 표기는 5로 본다."""
    if isinstance(value, (int, float)):
        return int(value), True
    text = str(value or "").strip().replace(",", "")
    if not text:
        return 0, True
    if text.startswith("<"):
        digits = "".join(ch for ch in text if ch.isdigit())
        return (int(digits) if digits else 5) // 2 or 1, False
    digits = "".join(ch for ch in text if ch.isdigit())
    return (int(digits) if digits else 0), True


def parse_volume(payload: Mapping[str, Any] | str, keyword: str) -> dict[str, Any]:
    """``keywordstool`` 응답 → 월간 검색량. 키워드가 없으면 0으로 둔다."""
    data: Any = payload if isinstance(payload, Mapping) else net.parse_json(str(payload))
    rows = (data or {}).get("keywordList") if isinstance(data, Mapping) else None
    wanted = _plain(keyword)
    stripped = str(keyword or "").strip()
    chosen: Mapping[str, Any] | None = None
    for row in rows or []:
        if isinstance(row, Mapping) and str(row.get("relKeyword") or "").strip() == stripped:
            chosen = row
            break
    if chosen is None:
        for row in rows or []:
            if not isinstance(row, Mapping):
                continue
            if _plain(row.get("relKeyword")) == wanted:
                chosen = row
                break
    if chosen is None and rows:
        chosen = rows[0] if isinstance(rows[0], Mapping) else None
    if chosen is None:
        return {"source": "searchad", "monthly": 0, "pc": 0, "mobile": 0, "exact": False}
    pc, pc_exact = parse_count(chosen.get("monthlyPcQcCnt"))
    mobile, mobile_exact = parse_count(chosen.get("monthlyMobileQcCnt"))
    return {
        "source": "searchad",
        "monthly": pc + mobile,
        "pc": pc,
        "mobile": mobile,
        "exact": bool(pc_exact and mobile_exact),
        "competition": str(chosen.get("compIdx") or "") or None,
    }


def searchad_volume(
    keyword: str,
    *,
    credentials: Mapping[str, str] | None = None,
    timeout: float = 10.0,
    sender: Callable[..., str] | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """월간 검색량 — 키가 없으면 ``None``(오류 아님)."""
    creds = dict(credentials) if credentials is not None else ad_credentials()
    if not creds:
        return None
    timestamp = str(int((now if now is not None else time.time()) * 1000))
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "X-Timestamp": timestamp,
        "X-API-KEY": creds["apiKey"],
        "X-Customer": creds["customerId"],
        "X-Signature": ad_signature(creds["secretKey"], timestamp, "POST", "/keywordstool"),
    }
    body = json.dumps({"hintKeywords": [keyword], "showDetail": "1"}, ensure_ascii=False).encode("utf-8")
    send = sender or _ad_post
    try:
        raw = send(SEARCHAD_URL, body, headers, timeout)
    except NetError:
        return None
    try:
        return parse_volume(raw, keyword)
    except NetError:
        return None


# ---------------------------------------------------------------------------
# 상위 글 품질
# ---------------------------------------------------------------------------


def _plain(value: Any) -> str:
    """비교용 글자 — 공백·따옴표·특수문자를 걷어내고 소문자로."""
    text = str(value or "").lower()
    for mark in (" ", "\u00a0", "\t", "'", '"', "`", ",", ".", "·", ":", "!", "?", "#"):
        text = text.replace(mark, "")
    return text


def title_has_keyword(title: Any, keyword: Any) -> bool:
    wanted = _plain(keyword)
    return bool(wanted) and wanted in _plain(title)


def _days_old(published: Any, now: datetime) -> int | None:
    text = str(published or "").strip()
    if not text:
        return None
    for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            at = datetime.strptime(text, pattern).replace(tzinfo=SEOUL)
        except ValueError:
            continue
        return max(0, (now - at).days)
    return None


def post_type(chars: int, images: int, tables: int) -> str:
    """상위 글의 '블로그 유형'을 거칠게 나눈다 — 내 글을 어떤 모양으로 쓸지 정할 때 쓴다."""
    if tables >= 1 or (chars >= 1500 and images <= 3):
        return "정보형"
    if images >= 5:
        return "사진 후기형"
    if chars < 600:
        return "짧은 일상형"
    return "보통 글"


def top_quality(posts: Iterable[Mapping[str, Any]], keyword: str, *, now: datetime | None = None) -> dict[str, Any]:
    """상위 글에서 '내가 이길 수 있는지'를 가늠할 값만 뽑는다."""
    moment = (now or datetime.now(SEOUL)).astimezone(SEOUL)
    rows: list[dict[str, Any]] = []
    for post in posts:
        if not isinstance(post, Mapping) or not post.get("ok", True):
            continue
        stats = post.get("stats") or {}
        days = _days_old(post.get("publishedAt"), moment)
        chars = int(stats.get("chars") or 0)
        images = int(stats.get("images") or 0)
        tables = int(stats.get("tables") or 0)
        rows.append(
            {
                "title": research.clean_text(post.get("title") or "", limit=80),
                "url": post.get("url") or "",
                "titleHasKeyword": title_has_keyword(post.get("title"), keyword),
                "chars": chars,
                "images": images,
                "tables": tables,
                "headings": int(stats.get("headings") or 0),
                "type": post_type(chars, images, tables),
                "publishedAt": post.get("publishedAt"),
                "daysOld": days,
            }
        )
    count = len(rows)

    def average(key: str) -> float:
        return round(sum(float(row[key]) for row in rows) / count, 1) if count else 0.0

    titled = sum(1 for row in rows if row["titleHasKeyword"])
    fresh = sum(1 for row in rows if row["daysOld"] is not None and row["daysOld"] <= 30)
    known_age = sum(1 for row in rows if row["daysOld"] is not None)
    types: dict[str, int] = {}
    for row in rows:
        types[row["type"]] = types.get(row["type"], 0) + 1
    return {
        "count": count,
        "avgChars": average("chars"),
        "avgImages": average("images"),
        "avgTables": average("tables"),
        "avgHeadings": average("headings"),
        "titleKeywordCount": titled,
        "titleKeywordRatio": round(titled / count, 2) if count else 0.0,
        "recent30Count": fresh,
        "recent30Ratio": round(fresh / known_age, 2) if known_age else 0.0,
        "types": types,
        "posts": rows,
    }


# ---------------------------------------------------------------------------
# 점수
# ---------------------------------------------------------------------------


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def document_pressure(total: int | None, *, capped: bool = False) -> float:
    """문서 수가 많을수록 높다 — 100개 0, 1,000개 0.22, 1만 0.44, 10만 0.67, 100만 0.89.

    섹션 검색은 1,000건에서 잘리므로(실측), 잘린 값은 '많음'에 가깝게 잡는다.
    """
    if not total or total <= 0:
        return 0.5
    if capped:
        return _clamp((math.log10(30000) - 2) / 4.5)
    return _clamp((math.log10(max(10, total)) - 2) / 4.5)


def quality_pressure(quality: Mapping[str, Any]) -> float:
    """상위 글이 두꺼울수록 높다 — 글자 수·사진·제목 최적화를 섞는다."""
    chars = float(quality.get("avgChars") or 0)
    if chars >= 2500:
        score = 0.95
    elif chars >= 1800:
        score = 0.85
    elif chars >= 1200:
        score = 0.65
    elif chars >= 700:
        score = 0.45
    elif chars >= 350:
        score = 0.3
    else:
        score = 0.15
    images = float(quality.get("avgImages") or 0)
    if images >= 8:
        score += 0.1
    elif images >= 4:
        score += 0.05
    elif images <= 0:
        score -= 0.05
    ratio = float(quality.get("titleKeywordRatio") or 0)
    if ratio >= 0.8:
        score += 0.08
    elif ratio >= 0.5:
        score += 0.04
    if float(quality.get("avgTables") or 0) >= 0.5:
        score += 0.02
    return _clamp(score)


def competition_score(documents: int | None, quality: Mapping[str, Any], *, capped: bool = False) -> dict[str, Any]:
    """경쟁도 0~100 — 문서 수 60% · 상위 글 품질 32% · 최신성 8%."""
    docs = document_pressure(documents, capped=capped)
    quals = quality_pressure(quality)
    fresh = _clamp(float(quality.get("recent30Ratio") or 0))
    score = round(100 * (0.60 * docs + 0.32 * quals + 0.08 * fresh))
    return {
        "score": max(0, min(100, score)),
        "documentPressure": round(docs, 2),
        "qualityPressure": round(quals, 2),
        "recentPressure": round(fresh, 2),
    }


def volume_score(volume: Mapping[str, Any] | None) -> int | None:
    """월 검색량 → 0~100. 모르면 ``None``."""
    if not volume:
        return None
    monthly = volume.get("monthly")
    if monthly is None:
        return None
    monthly = int(monthly or 0)
    for threshold, value in ((10000, 100), (3000, 85), (1000, 70), (300, 50), (100, 30), (50, 10)):
        if monthly >= threshold:
            return value
    return 0


def golden_score(competition: int, volume: Mapping[str, Any] | None) -> dict[str, Any]:
    """황금키워드 점수 — 경쟁도(75%)에 검색량(25%)을 얹는다. 검색량을 모르면 경쟁도만."""
    base = 100 - max(0, min(100, int(competition)))
    vscore = volume_score(volume)
    if vscore is None:
        return {"score": base, "volumeScore": None, "note": "검색량 키가 없어 문서 수·상위 글 품질만으로 계산했습니다"}
    return {"score": round(0.75 * base + 0.25 * vscore), "volumeScore": vscore, "note": None}


def grade_of(score: int) -> str:
    for threshold, name in GRADES:
        if score >= threshold:
            return name
    return GRADES[-1][1]


def _document_label(documents: int | None, capped: bool) -> str:
    if not documents:
        return "문서 수를 읽지 못했습니다 — 검색 차단·응답 변화 확인 필요"
    if capped:
        return (
            f"문서 수 {documents:,}개 이상 — 섹션 검색이 {documents:,}건에서 잘려 정확한 양은 몰라 '많음'으로 봤습니다"
        )
    return f"문서 수 {documents:,}개 — " + ("상위 노출 여지가 있는 편" if documents < 20000 else "이미 글이 많은 편")


def _reasons(
    keyword: str,
    documents: int | None,
    volume: Mapping[str, Any] | None,
    quality: Mapping[str, Any],
    competition: Mapping[str, Any],
    golden: Mapping[str, Any],
    *,
    capped: bool = False,
) -> list[str]:
    lines: list[str] = [_document_label(documents, capped)]
    if quality.get("count"):
        lines.append(
            f"상위 {quality['count']}개 평균 {quality['avgChars']}자 · 사진 {quality['avgImages']}장 · 표 {quality['avgTables']}개"
        )
        if float(quality.get("avgChars") or 0) < 900:
            lines.append("상위 글이 얇아 1,500자 이상 깊은 글이 유리합니다")
        if quality.get("titleKeywordRatio", 0) < 0.6:
            lines.append(f"제목에 키워드를 넣은 글 {quality.get('titleKeywordCount', 0)}/{quality.get('count')}개 — 제목 최적화 여지")
        if quality.get("recent30Ratio", 0) >= 0.6:
            lines.append(f"최근 30일 글 {quality.get('recent30Count')}편 — 최신성 경쟁이 있습니다")
        types = quality.get("types") or {}
        if types:
            label = " · ".join(f"{name} {count}편" for name, count in sorted(types.items(), key=lambda item: -item[1]))
            lines.append(f"상위 글 유형: {label}")
    else:
        lines.append("상위 글을 읽지 못했습니다 — 품질 점수는 문서 수만으로 냈습니다")
    if volume and volume.get("monthly") is not None:
        lines.append(
            f"월 검색량 {int(volume.get('monthly') or 0):,}회 (PC {int(volume.get('pc') or 0):,} · 모바일 {int(volume.get('mobile') or 0):,})"
        )
    else:
        lines.append("월 검색량 없음 — 검색광고 API 키를 넣으면 점수가 더 정확해집니다")
    lines.append(
        f"경쟁도 {competition['score']}/100 (문서 {competition['documentPressure']} · 품질 {competition['qualityPressure']} · 최신성 {competition['recentPressure']})"
    )
    if golden.get("note"):
        lines.append(str(golden["note"]))
    return lines


def verify_keyword(
    keyword: str,
    *,
    documents: int | None = None,
    capped: bool | None = None,
    volume: Mapping[str, Any] | None = None,
    posts: Iterable[Mapping[str, Any]] | None = None,
    limit: int = 5,
    mode: str = "auto",
    order: str = "sim",
    fetcher: research.FETCH | None = None,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 20.0,
    delay: float = 0.4,
    credentials: Mapping[str, str] | None = None,
    ad_sender: Callable[..., str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """키워드 하나를 검증한다 — 문서 수·상위 글 품질·(있으면) 검색량 → 점수·등급·이유.

    ``documents``·``posts``·``volume`` 을 주면 네트워크를 타지 않는다(테스트·캐시용).
    """
    name = str(keyword or "").strip()
    if not name:
        raise ValueError("검증할 키워드가 필요합니다.")
    limit = max(1, min(10, int(limit)))

    source = "given"
    fallback = False
    if documents is None or posts is None:
        found = research.search_blogs(
            name,
            page=1,
            count=max(limit, 10),
            order=order,
            mode=mode,
            timeout=timeout,
            fetcher=fetcher,
        )
        source = str(found.get("source") or "")
        fallback = bool(found.get("fallback"))
        if documents is None:
            documents = found.get("total")
            if documents is None:
                documents = found.get("count")
        if posts is None:
            urls = [item["url"] for item in (found.get("items") or [])[:limit] if item.get("url")]
            posts = research.analyze_posts(
                urls,
                storage_state=storage_state,
                cookie=cookie,
                timeout=timeout,
                delay=delay,
                fetcher=fetcher,
            )["posts"]

    quality = top_quality(posts or [], name, now=now)
    if capped is None:
        capped = bool(documents is not None and documents >= SECTION_TOTAL_CAP and source == research.SOURCE_SECTION)
    competition = competition_score(documents, quality, capped=capped)
    if volume is None:
        volume = searchad_volume(name, credentials=credentials, sender=ad_sender)
    volume_row = dict(volume) if volume else {"source": "none", "monthly": None, "pc": None, "mobile": None}
    if not volume:
        volume_row["note"] = "검색광고 API 키 없음(NAVER_AD_API_KEY·NAVER_AD_SECRET_KEY·NAVER_AD_CUSTOMER_ID)"
    golden = golden_score(competition["score"], volume if volume else None)
    score = int(golden["score"])
    grade = grade_of(score)
    return {
        "ok": True,
        "kind": "verify",
        "keyword": name,
        "documents": {
            "total": documents,
            "capped": bool(capped),
            "source": source,
            "fallback": fallback,
        },
        "volume": volume_row,
        "top": quality,
        "competition": competition,
        "goldenScore": score,
        "grade": grade,
        "reasons": _reasons(name, documents, volume, quality, competition, golden, capped=bool(capped)),
    }


def verify_summary_lines(result: Mapping[str, Any]) -> list[str]:
    """검증 한 건의 한눈 요약."""
    lines = [
        f"[{result.get('grade')}] {result.get('keyword')} — 황금키워드 점수 {result.get('goldenScore')}/100 · "
        f"경쟁도 {(result.get('competition') or {}).get('score')}/100"
    ]
    lines.extend(f"- {reason}" for reason in result.get("reasons") or [])
    return lines
