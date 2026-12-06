"""서로이웃 관리 — 이웃 목록·받은 신청·이웃 새 글, 서로이웃 신청/수락/거절.

네이버 블로그 '섹션'(section.blog.naver.com) 화면이 실제로 부르는 ajax 주소를 그대로
쓴다. 주소는 2026-12-06 에 사이트 번들(``NgAppBundle2``)에서 확인했다::

    GET  /ajax/BuddyList.naver?page&countPerPage&type&groupId&searchText
         → {result: {list: [...], totalCount, totalPage, currentPage}}
    GET  /ajax/BuddyGroupList.naver          → {result: {buddyGroupList: [...]}}
    GET  /ajax/BuddyPostList.naver?page&groupId
         → {result: {buddyPostList: [...], buddyPostTotalCount, hasBuddy, hasBuddyPost}}
    GET  /ajax/BothBuddyInviteCount.naver    → {result: {bothBuddyInviteCount: N}}
    POST /ajax/BuddyAddAsync.naver           (buddyBlogId=...) → {result: {isSuccess, buddyNickName}}
    POST /ajax/BuddyRemoveAsync.naver        (buddyBlogId=...)

로그인하지 않으면 ``{"result": {"code": "notlogined"}}`` 가 온다(:class:`NeighborError` 로
바꿔 세션을 다시 넣으라고 알린다). 이웃 새 글은 두 길이 있다.

* ``BuddyPostList`` — 로그인 세션이 있어야 하고, 네이버가 '읽음'으로 표시해 준다.
* ``rss.blog.naver.com/{blogId}.xml`` — 공개 블로그면 로그인 없이도 읽힌다(이웃 아이디를
  알 때). ``nbblog neighbors posts --rss`` 가 이 길을 쓴다.

**받은 서로이웃 신청(수락 대기열)** 은 섹션 ajax 에 열려 있는 주소가 확인되지 않아
관리 화면(``admin.blog.naver.com/AdminMain.naver?...&Redirect=Buddyinfo``)의 HTML 을
읽는다. 화면이 바뀌면 :func:`parse_received_requests` 의 선택자만 고치면 되고,
``NB_NEIGHBORS_REQUESTS_URL`` 환경변수로 다른 관리 화면 주소를 직접 줄 수도 있다.

안전 가드 — 네이버는 짧은 시간에 이웃 신청을 반복하면 어뷰징으로 본다.

* 일일 신청 한도(기본 15건, ``NB_NEIGHBORS_DAILY_LIMIT`` 또는 ``--limit``)
* ``--dry-run`` — 아무것도 보내지 않고 계획만 낸다
* 중복 방지 — 이미 이웃인 블로그, 오늘 이미 신청한 블로그는 건너뛴다
* 신청 사이 대기(기본 3초, ``--delay``) — 한 번에 몰아 보내지 않는다
* 기록은 ``~/.components/neighboractivity.json`` 에 날짜별로 남긴다(30일 보관)

    nbblog neighbors list --all
    nbblog neighbors posts --rss
    nbblog neighbors add someone another --dry-run
    nbblog neighbors accept someone
"""

from __future__ import annotations

import html as html_module
import json
import os
import re
import time
import urllib.parse
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from zoneinfo import ZoneInfo

from . import net

SECTION = "https://section.blog.naver.com"
ADMIN = "https://admin.blog.naver.com"
BUDDY_LIST = "/ajax/BuddyList.naver"
BUDDY_GROUPS = "/ajax/BuddyGroupList.naver"
BUDDY_POSTS = "/ajax/BuddyPostList.naver"
BUDDY_ADD = "/ajax/BuddyAddAsync.naver"
BUDDY_REMOVE = "/ajax/BuddyRemoveAsync.naver"
BUDDY_INVITES = "/ajax/BothBuddyInviteCount.naver"
BUDDY_ADMIN = "/AdminMain.naver"
ADMIN_REDIRECT = "Buddyinfo"
RSS_TEMPLATE = "https://rss.blog.naver.com/{blog_id}.xml"

SEOUL = ZoneInfo("Asia/Seoul")

#: 하루 신청 한도 — 네이버 어뷰징 판단을 피하려고 넉넉하지 않게 둔다.
DEFAULT_DAILY_LIMIT = 15
MAX_DAILY_LIMIT = 50
DEFAULT_DELAY = 3.0

ENV_LIMIT = "NB_NEIGHBORS_DAILY_LIMIT"
ENV_STATE = "NB_NEIGHBORS_STATE"
ENV_REQUESTS_URL = "NB_NEIGHBORS_REQUESTS_URL"
DEFAULT_STATE = "~/.components/neighboractivity.json"

FETCH = Callable[..., str]
POST = Callable[..., str]

#: 이웃 관계 — ``buddyRelationType``/``isBothBuddy`` 를 우리말로 옮긴 값.
MUTUAL = "mutual"
BUDDY = "buddy"

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)
_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_BLOG_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")


class NeighborError(RuntimeError):
    """이웃 정보를 읽거나 바꾸지 못했을 때."""

    def __init__(self, message: str, *, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


NOT_LOGGED_IN = (
    "네이버 로그인이 필요합니다 — `nbblog session import --cookie \"NID_AUT=...; NID_SES=...\"` "
    "또는 `nbblog login --headed` 로 세션을 만들어 주세요"
)


# ---------------------------------------------------------------------------
# 작은 조각
# ---------------------------------------------------------------------------


def clean_text(value: Any, limit: int = 0) -> str:
    """HTML 조각 → 한 줄 글자."""
    text = html_module.unescape(_TAG.sub(" ", str(value or "")))
    text = _SPACE.sub(" ", text).strip()
    if limit and len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def clean_blog_id(value: Any) -> str:
    """블로그 아이디 하나 — 주소·공백·대문자를 걷어낸다."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    raw = raw.split("?")[0].rstrip("/")
    if "blog.naver.com/" in raw:
        raw = raw.split("blog.naver.com/", 1)[1].split("/")[0]
    elif "://" in raw:
        raw = raw.rsplit("/", 1)[-1]
    raw = raw.strip().lstrip("@")
    return raw if _BLOG_ID.fullmatch(raw) else ""


def epoch_text(value: Any) -> str | None:
    """에폭(초/밀리초) → ``YYYY-MM-DD HH:MM`` (서울)."""
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    if stamp > 10_000_000_000:
        stamp /= 1000
    return datetime.fromtimestamp(stamp, tz=SEOUL).strftime("%Y-%m-%d %H:%M")


def iso_time(value: Any) -> str | None:
    """``addDate`` 는 숫자(에폭)이거나 ``2026. 12. 06.`` 글자로 온다."""
    stamp = epoch_text(value)
    if stamp:
        return stamp
    text = str(value or "").strip()
    if not text:
        return None
    match = re.match(r"(\d{4})[.\-/]?\s*(\d{1,2})[.\-/]?\s*(\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _result(payload: Mapping[str, Any] | str) -> Mapping[str, Any]:
    """응답 → ``result`` 사전. 로그인 안 됨은 곧바로 오류로 바꾼다."""
    data: Any = payload if isinstance(payload, Mapping) else net.parse_json(str(payload))
    if not isinstance(data, Mapping):
        raise NeighborError("네이버 응답이 사전이 아닙니다 — 모양이 바뀌었을 수 있어요")
    result = data.get("result")
    if not isinstance(result, Mapping):
        raise NeighborError("네이버 응답에 result 가 없습니다 — 모양이 바뀌었을 수 있어요")
    if str(result.get("code") or "").lower() == "notlogined":
        raise NeighborError(NOT_LOGGED_IN, status=401)
    return result


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# 이웃 목록·그룹·신청 수
# ---------------------------------------------------------------------------


def _relation(raw: Mapping[str, Any]) -> str:
    value = str(raw.get("buddyRelationType") or raw.get("relationType") or "").upper()
    if raw.get("isBothBuddy") or raw.get("bothBuddy"):
        return MUTUAL
    if "BOTH" in value or "MUTUAL" in value or "서로" in value:
        return MUTUAL
    return BUDDY


def normalize_buddy(raw: Mapping[str, Any]) -> dict[str, Any]:
    """이웃 한 명 — 아이디·별명·블로그 이름·프로필·관계."""
    blog_id = clean_blog_id(
        raw.get("domainIdOrBlogId") or raw.get("blogId") or raw.get("userId") or raw.get("domainIdOrUserId")
    )
    profile = str(
        raw.get("profileImagePath") or raw.get("profileImageUrl") or raw.get("profileUrl") or ""
    )
    if profile.startswith("//"):
        profile = "https:" + profile
    blog_url = str(raw.get("linkUrl") or raw.get("blogUrl") or "")
    if not blog_url and blog_id:
        blog_url = f"https://blog.naver.com/{blog_id}"
    return {
        "blogId": blog_id,
        "nickName": clean_text(raw.get("nickName") or raw.get("nickname") or ""),
        "blogName": clean_text(raw.get("blogName") or ""),
        "blogUrl": blog_url,
        "profileImage": profile or None,
        "relation": _relation(raw),
        "group": clean_text(raw.get("buddyGroupName") or raw.get("groupName") or ""),
        "rss": bool(raw.get("rss")),
    }


def parse_buddy_list(payload: Mapping[str, Any] | str) -> dict[str, Any]:
    """``BuddyList.naver`` 응답 → 이웃 목록."""
    result = _result(payload)
    rows = result.get("list") or result.get("buddyList") or []
    buddies = [normalize_buddy(item) for item in rows if isinstance(item, Mapping)]
    buddies = [item for item in buddies if item["blogId"]]
    return {
        "count": len(buddies),
        "total": _int(result.get("totalCount"), len(buddies)),
        "page": _int(result.get("currentPage"), 1),
        "totalPage": _int(result.get("totalPage"), 1),
        "mutual": sum(1 for item in buddies if item["relation"] == MUTUAL),
        "buddies": buddies,
    }


def parse_groups(payload: Mapping[str, Any] | str) -> list[dict[str, Any]]:
    """``BuddyGroupList.naver`` 응답 → 이웃 그룹."""
    result = _result(payload)
    groups = []
    for item in result.get("buddyGroupList") or []:
        if not isinstance(item, Mapping):
            continue
        groups.append(
            {
                "groupId": _int(item.get("groupId"), 0),
                "name": clean_text(item.get("groupName") or ""),
                "count": _int(item.get("buddyCount"), 0),
            }
        )
    return groups


def parse_invite_count(payload: Mapping[str, Any] | str) -> int:
    """``BothBuddyInviteCount.naver`` 응답 → 받은 서로이웃 신청 수."""
    result = _result(payload)
    return _int(result.get("bothBuddyInviteCount"), 0)


# ---------------------------------------------------------------------------
# 이웃 새 글 — 섹션 ajax · RSS
# ---------------------------------------------------------------------------


def _post_item(raw: Mapping[str, Any]) -> dict[str, Any]:
    blog_id = clean_blog_id(raw.get("domainIdOrBlogId") or raw.get("blogId") or "")
    url = str(raw.get("postUrl") or "")
    if not url and blog_id and raw.get("logNo"):
        url = f"https://blog.naver.com/{blog_id}/{raw.get('logNo')}"
    thumbnails = raw.get("thumbnails") or []
    thumbnail = thumbnails[0] if thumbnails and isinstance(thumbnails[0], str) else None
    return {
        "title": clean_text(raw.get("title") or raw.get("noTagTitle") or ""),
        "url": url,
        "blogId": blog_id,
        "nickName": clean_text(raw.get("nickName") or ""),
        "logNo": str(raw.get("logNo") or ""),
        "logCode": str(raw.get("logCode") or ""),
        "publishedAt": iso_time(raw.get("addDate")),
        "read": bool(raw.get("readed")),
        "brief": clean_text(raw.get("briefContents") or "", limit=140),
        "thumbnail": thumbnail,
    }


def parse_buddy_posts(payload: Mapping[str, Any] | str) -> dict[str, Any]:
    """``BuddyPostList.naver`` 응답 → 이웃 새 글."""
    result = _result(payload)
    view = result.get("buddyPostListView")
    view = view if isinstance(view, Mapping) else result
    rows = view.get("buddyPostList") or []
    posts = [_post_item(item) for item in rows if isinstance(item, Mapping)]
    return {
        "hasBuddy": bool(view.get("hasBuddy")),
        "hasNewPost": bool(view.get("hasBuddyPost")),
        "total": _int(view.get("buddyPostTotalCount"), len(posts)),
        "count": len(posts),
        "unread": sum(1 for post in posts if not post["read"]),
        "posts": [post for post in posts if post["title"]],
    }


def _rss_field(item: str, name: str) -> str:
    match = re.search(rf"<{name}>(.*?)</{name}>", item, re.S)
    if not match:
        return ""
    value = match.group(1)
    cdata = _CDATA.search(value)
    return (cdata.group(1) if cdata else value).strip()


def parse_rss(text: str, *, blog_id: str = "", per_blog: int = 3) -> dict[str, Any]:
    """블로그 RSS → ``{blogId, nickName, blogName, posts: [...]}``."""
    channel_title = _rss_field(text, "title")
    posts = []
    for item in _ITEM.findall(text)[: max(1, int(per_blog))]:
        title = clean_text(_rss_field(item, "title"))
        link = _rss_field(item, "link")
        published = None
        raw_date = _rss_field(item, "pubDate")
        if raw_date:
            try:
                parsed = parsedate_to_datetime(raw_date)
                published = parsed.astimezone(SEOUL).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError):
                published = None
        if not title:
            continue
        author = clean_blog_id(_rss_field(item, "author")) or blog_id
        posts.append(
            {
                "title": title,
                "url": link.split("?")[0] if link else "",
                "blogId": author,
                "nickName": "",
                "publishedAt": published,
                "read": False,
                "brief": clean_text(_rss_field(item, "description"), limit=140),
                "thumbnail": None,
            }
        )
    return {
        "blogId": blog_id,
        "nickName": "",
        "blogName": clean_text(channel_title),
        "count": len(posts),
        "posts": posts,
    }


# ---------------------------------------------------------------------------
# 받은 서로이웃 신청 — 관리 화면 HTML
# ---------------------------------------------------------------------------


def parse_received_requests(html: str) -> list[dict[str, Any]]:
    """이웃 관리 화면 HTML → 받은 서로이웃 신청(수락 대기) 목록.

    화면마다 마크업이 조금씩 달라서, '수락' 글자가 있는 줄을 기준으로 그 앞 3,000자
    안에서 블로그 아이디(``data-...``·주소)와 별명을 걷어낸다. 네이버가 화면을
    바꾸면 이 함수만 고치면 된다.
    """
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in re.finditer(r"수락", html):
        start = max(0, match.start() - 3000)
        window = html[start : match.start()]
        blog_id = ""
        for pattern in (
            r'data-(?:blogid|blog-id|domainidorbblogid|blogId)="([A-Za-z0-9._-]{2,40})"',
            r'buddyBlogId=["\']([A-Za-z0-9._-]{2,40})',
            r"blog\.naver\.com/([A-Za-z0-9._-]{2,40})",
            r"blogId=([A-Za-z0-9._-]{2,40})",
        ):
            hit = re.findall(pattern, window)
            blog_id = clean_blog_id(hit[-1]) if hit else ""
            if blog_id:
                break
        if not blog_id or blog_id in seen:
            continue
        seen.add(blog_id)
        nick = ""
        for pattern in (
            r'class="[^"]*(?:nick|nickname|name)[^"]*"[^>]*>([^<]{1,60})<',
            r"<strong[^>]*>([^<]{1,60})</strong>",
        ):
            hits = re.findall(pattern, window)
            if hits:
                nick = clean_text(hits[-1])
                if nick:
                    break
        found.append({"blogId": blog_id, "nickName": nick, "mutual": True})
    return found


def request_url(blog_id: str) -> str:
    """이웃 관리 화면 — 받은 신청·이웃 목록이 있는 자리."""
    override = os.environ.get(ENV_REQUESTS_URL)
    if override:
        return override
    query = urllib.parse.urlencode({"blogId": blog_id, "Redirect": ADMIN_REDIRECT})
    return f"{ADMIN}{BUDDY_ADMIN}?{query}"


# ---------------------------------------------------------------------------
# 활동 기록 · 안전 가드
# ---------------------------------------------------------------------------


def state_path(path: str | os.PathLike[str] | None = None) -> Path:
    if path:
        return Path(path).expanduser()
    env = os.environ.get(ENV_STATE)
    return Path(env).expanduser() if env else Path(DEFAULT_STATE).expanduser()


def today_key(today: datetime | None = None) -> str:
    return (today or datetime.now(SEOUL)).astimezone(SEOUL).strftime("%Y-%m-%d")


def load_activity(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """날짜별 신청·수락 기록. 파일이 없거나 깨졌으면 빈 기록으로 시작한다."""
    target = state_path(path)
    if not target.exists():
        return {"days": {}}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"days": {}}
    days = data.get("days") if isinstance(data, Mapping) else None
    return {"days": dict(days) if isinstance(days, Mapping) else {}}


def save_activity(activity: Mapping[str, Any], path: str | os.PathLike[str] | None = None) -> Path:
    """기록 저장 — 소유자만 읽게(0600), 최근 30일만 남긴다."""
    days = dict(activity.get("days") or {})
    keys = sorted(days)
    for key in keys[:-30] if len(keys) > 30 else []:
        days.pop(key, None)
    target = state_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"days": days}, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return target


def day_record(activity: Mapping[str, Any], today: datetime | None = None) -> dict[str, list[str]]:
    day = (activity.get("days") or {}).get(today_key(today)) or {}
    return {
        "sent": [str(item) for item in day.get("sent") or []],
        "accepted": [str(item) for item in day.get("accepted") or []],
        "rejected": [str(item) for item in day.get("rejected") or []],
    }


def record_action(
    activity: dict[str, Any],
    action: str,
    targets: Iterable[str],
    *,
    today: datetime | None = None,
) -> dict[str, Any]:
    """오늘 기록에 한 건씩 더한다. 같은 아이디는 두 번 들어가지 않는다."""
    key = today_key(today)
    days = activity.setdefault("days", {})
    day = days.setdefault(key, {})
    bucket = day.setdefault(action, [])
    for target in targets:
        if target and target not in bucket:
            bucket.append(target)
    return activity


def daily_limit(value: int | str | None = None) -> int:
    """하루 신청 한도 — 넘지 않게 1~50 사이로 자른다."""
    raw: Any = value if value not in (None, "") else os.environ.get(ENV_LIMIT)
    try:
        number = int(str(raw).strip())
    except (TypeError, ValueError):
        number = DEFAULT_DAILY_LIMIT
    return max(1, min(MAX_DAILY_LIMIT, number))


def plan_sends(
    targets: Iterable[str],
    *,
    existing: Iterable[str] = (),
    done_today: Iterable[str] = (),
    limit: int = DEFAULT_DAILY_LIMIT,
) -> dict[str, Any]:
    """누구에게 보낼지 정한다 — 중복·한도에서 걸러낸 것과 이유를 같이 낸다."""
    existing_set = {str(item) for item in existing if item}
    done_set = {str(item) for item in done_today if item}
    chat: list[str] = []
    skipped: list[dict[str, str]] = []
    for raw in targets:
        blog_id = clean_blog_id(raw)
        if not blog_id:
            skipped.append({"blogId": str(raw), "reason": "블로그 아이디 모양이 아닙니다"})
            continue
        if blog_id in chat:
            skipped.append({"blogId": blog_id, "reason": "같은 아이디를 두 번 받았습니다"})
            continue
        chat.append(blog_id)
    send: list[str] = []
    for blog_id in chat:
        if blog_id in existing_set:
            skipped.append({"blogId": blog_id, "reason": "이미 이웃입니다"})
            continue
        if blog_id in done_set:
            skipped.append({"blogId": blog_id, "reason": "오늘 이미 신청했습니다"})
            continue
        if len(send) + len(done_set) >= limit:
            skipped.append({"blogId": blog_id, "reason": f"일일 한도({limit}건)를 넘습니다"})
            continue
        send.append(blog_id)
    return {
        "limit": limit,
        "sentToday": len(done_set),
        "remaining": max(0, limit - len(done_set) - len(send)),
        "send": send,
        "skipped": skipped,
    }


# ---------------------------------------------------------------------------
# 네트워크
# ---------------------------------------------------------------------------


def _cookie(storage_state: Mapping[str, Any] | str | None, cookie: str | None) -> str:
    value = net.cookie_header(cookie=cookie, storage_state=storage_state)
    if not value:
        from .session import cookies_from_env

        value = net.cookie_header(cookies=cookies_from_env())
    return value


def _headers(referer: str) -> dict[str, str]:
    return {
        "Referer": referer,
        "Accept": net.ACCEPT_JSON,
        "User-Agent": net.UA_PC,
        "X-Requested-With": "XMLHttpRequest",
        "Accept-Language": "ko-KR,ko;q=0.9",
    }


def _get_text(url: str, *, referer: str, cookie: str, timeout: float, fetcher: FETCH | None) -> str:
    fetch = fetcher or net.fetch_text
    try:
        return fetch(url, headers=_headers(referer), cookie=cookie, timeout=timeout)
    except net.NetError as error:
        raise NeighborError(str(error), status=error.status) from error


def _get_json(url: str, *, referer: str, cookie: str, timeout: float, fetcher: FETCH | None) -> Mapping[str, Any]:
    text = _get_text(url, referer=referer, cookie=cookie, timeout=timeout, fetcher=fetcher)
    try:
        data = net.parse_json(text)
    except net.NetError as error:
        raise NeighborError(f"네이버 응답을 읽지 못했습니다: {error}", status=error.status) from error
    if not isinstance(data, Mapping):
        raise NeighborError("네이버 응답이 사전이 아닙니다 — 모양이 바뀌었을 수 있어요")
    return data


def _post_json(
    path: str,
    fields: Mapping[str, Any],
    *,
    referer: str,
    cookie: str,
    timeout: float,
    poster: POST | None,
) -> Mapping[str, Any]:
    url = f"{SECTION}{path}"
    send = poster or net.post_form
    try:
        text = send(url, dict(fields), headers=_headers(referer), cookie=cookie, timeout=timeout)
    except net.NetError as error:
        raise NeighborError(str(error), status=error.status) from error
    try:
        data = net.parse_json(text)
    except net.NetError as error:
        raise NeighborError(f"네이버 응답을 읽지 못했습니다: {error}", status=error.status) from error
    return data if isinstance(data, Mapping) else {}


def _section() -> str:
    """섹션 화면 주소 — ajax 가 Referer 를 본다."""
    return f"{SECTION}/BlogHome.naver?directoryNo=0&currentPage=1&directoryType=NEWPOST"


# ---------------------------------------------------------------------------
# 읽기 — 이웃 목록·그룹·신청 수·새 글·받은 신청
# ---------------------------------------------------------------------------


def fetch_buddies(
    *,
    page: int = 1,
    count: int = 100,
    group_id: int = -1,
    search: str = "",
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """내 이웃 목록 — 페이지 하나."""
    cookie_value = _cookie(storage_state, cookie)
    kind = 5 if str(search or "").strip() else 1
    query = urllib.parse.urlencode(
        {
            "page": max(1, int(page)),
            "countPerPage": max(1, min(100, int(count))),
            "type": kind,
            "groupId": int(group_id),
            "searchText": str(search or "").strip(),
        }
    )
    data = _get_json(
        f"{SECTION}{BUDDY_LIST}?{query}",
        referer=_section(),
        cookie=cookie_value,
        timeout=timeout,
        fetcher=fetcher,
    )
    return parse_buddy_list(data)


def fetch_all_buddies(
    *,
    count: int = 100,
    group_id: int = -1,
    search: str = "",
    max_pages: int = 20,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    delay: float = 0.3,
    fetcher: FETCH | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """이웃 목록 전체 — 페이지를 끝까지 넘긴다(최대 ``max_pages``)."""
    buddies: list[dict[str, Any]] = []
    seen: set[str] = set()
    total = 0
    total_page = 1
    page = 1
    while page <= total_page and page <= max_pages:
        if page > 1 and delay:
            sleep(delay)
        chunk = fetch_buddies(
            page=page,
            count=count,
            group_id=group_id,
            search=search,
            storage_state=storage_state,
            cookie=cookie,
            timeout=timeout,
            fetcher=fetcher,
        )
        total = chunk["total"] or total
        total_page = max(1, chunk["totalPage"])
        for buddy in chunk["buddies"]:
            if buddy["blogId"] in seen:
                continue
            seen.add(buddy["blogId"])
            buddies.append(buddy)
        if not chunk["buddies"]:
            break
        page += 1
    return {
        "count": len(buddies),
        "total": total or len(buddies),
        "pages": page - 1,
        "mutual": sum(1 for item in buddies if item["relation"] == MUTUAL),
        "buddies": buddies,
    }


def fetch_groups(
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """이웃 그룹 — 전체/지정 그룹 고르기용."""
    data = _get_json(
        f"{SECTION}{BUDDY_GROUPS}",
        referer=_section(),
        cookie=_cookie(storage_state, cookie),
        timeout=timeout,
        fetcher=fetcher,
    )
    groups = parse_groups(data)
    return {"count": len(groups), "groups": groups}


def fetch_invite_count(
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> int:
    """받은 서로이웃 신청 수(알림 숫자)."""
    data = _get_json(
        f"{SECTION}{BUDDY_INVITES}",
        referer=_section(),
        cookie=_cookie(storage_state, cookie),
        timeout=timeout,
        fetcher=fetcher,
    )
    return parse_invite_count(data)


def fetch_posts(
    *,
    page: int = 1,
    group_id: int = 0,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """이웃 새 글 — 섹션 ajax(로그인 필요)."""
    query = urllib.parse.urlencode({"page": max(1, int(page)), "groupId": int(group_id)})
    data = _get_json(
        f"{SECTION}{BUDDY_POSTS}?{query}",
        referer=_section(),
        cookie=_cookie(storage_state, cookie),
        timeout=timeout,
        fetcher=fetcher,
    )
    return parse_buddy_posts(data)


def collect_rss_posts(
    blog_ids: Iterable[str],
    *,
    per_blog: int = 3,
    delay: float = 0.3,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """이웃 블로그 RSS 로 새 글을 모은다 — 로그인 없이도 된다."""
    fetch = fetcher or net.fetch_text
    blogs: list[dict[str, Any]] = []
    posts: list[dict[str, Any]] = []
    for index, raw in enumerate(blog_ids):
        blog_id = clean_blog_id(raw)
        if not blog_id:
            continue
        if index and delay:
            sleep(delay)
        try:
            text = fetch(
                RSS_TEMPLATE.format(blog_id=net.quote(blog_id)),
                headers={"Accept": "application/xml,text/xml,*/*", "User-Agent": net.UA_PC},
                cookie="",
                timeout=timeout,
            )
        except net.NetError as error:
            blogs.append({"blogId": blog_id, "ok": False, "error": str(error), "posts": []})
            continue
        parsed = parse_rss(text, blog_id=blog_id, per_blog=per_blog)
        blogs.append({"blogId": blog_id, "ok": True, "blogName": parsed["blogName"], "posts": parsed["posts"]})
        posts.extend(parsed["posts"])
    posts.sort(key=lambda post: post.get("publishedAt") or "", reverse=True)
    return {
        "source": "rss.blog.naver.com",
        "blogs": blogs,
        "count": len(posts),
        "failed": sum(1 for blog in blogs if not blog["ok"]),
        "posts": posts,
        "unread": len(posts),
    }


def fetch_pending_requests(
    blog_id: str,
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    timeout: float = 20.0,
    fetcher: FETCH | None = None,
) -> dict[str, Any]:
    """받은 서로이웃 신청 — 관리 화면에서 읽는다."""
    blog_id = clean_blog_id(blog_id)
    if not blog_id:
        raise NeighborError("블로그 아이디가 필요합니다(받은 신청은 내 블로그 관리 화면에 있습니다)")
    cookie_value = _cookie(storage_state, cookie)
    if not cookie_value:
        raise NeighborError(NOT_LOGGED_IN, status=401)
    url = request_url(blog_id)
    text = _get_text(
        url,
        referer=f"{ADMIN}/{blog_id}",
        cookie=cookie_value,
        timeout=timeout,
        fetcher=fetcher,
    )
    if "nidlogin.login" in text:
        raise NeighborError(NOT_LOGGED_IN, status=401)
    requests = parse_received_requests(text)
    return {"blogId": blog_id, "count": len(requests), "requests": requests, "source": url}


# ---------------------------------------------------------------------------
# 쓰기 — 신청·수락·거절
# ---------------------------------------------------------------------------


def _require_login(storage_state: Mapping[str, Any] | str | None, cookie: str | None) -> str:
    value = _cookie(storage_state, cookie)
    if not value:
        raise NeighborError(NOT_LOGGED_IN, status=401)
    return value


def _buddy_result(payload: Mapping[str, Any]) -> tuple[bool, str]:
    result = payload.get("result") if isinstance(payload.get("result"), Mapping) else payload
    result = result or {}
    if str(result.get("code") or "").lower() == "notlogined":
        raise NeighborError(NOT_LOGGED_IN, status=401)
    ok = bool(result.get("isSuccess"))
    nick = clean_text(result.get("buddyNickName") or "")
    return ok, nick


def send_requests(
    targets: Iterable[str],
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    limit: int | str | None = None,
    dry_run: bool = False,
    check_existing: bool = True,
    delay: float = DEFAULT_DELAY,
    state: str | os.PathLike[str] | None = None,
    today: datetime | None = None,
    timeout: float = 15.0,
    fetcher: FETCH | None = None,
    poster: POST | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """서로이웃 신청을 보낸다 — 한도·중복·대기를 지키고 결과를 하나씩 남긴다."""
    targets = [str(item) for item in targets]
    limit_value = daily_limit(limit)
    activity = load_activity(state)
    done = day_record(activity, today)["sent"]

    existing: set[str] = set()
    note = None
    if check_existing:
        try:
            existing = {
                buddy["blogId"]
                for buddy in fetch_all_buddies(
                    storage_state=storage_state,
                    cookie=cookie,
                    timeout=timeout,
                    fetcher=fetcher,
                    sleep=sleep,
                )["buddies"]
            }
        except NeighborError as error:
            if not dry_run:
                raise
            note = f"이웃 목록을 읽지 못해 중복 확인을 건너뜁니다: {error}"

    plan = plan_sends(targets, existing=existing, done_today=done, limit=limit_value)
    base = {
        "kind": "send",
        "limit": plan["limit"],
        "sentToday": plan["sentToday"],
        "remaining": plan["remaining"],
        "planned": plan["send"],
        "skipped": plan["skipped"],
    }
    if note:
        base["note"] = note
    if dry_run:
        return {"ok": True, "dryRun": True, **base, "sent": [], "failed": []}

    cookie_value = _require_login(storage_state, cookie)
    sent: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for index, blog_id in enumerate(plan["send"]):
        if index and delay:
            sleep(delay)
        try:
            data = _post_json(
                BUDDY_ADD,
                {"buddyBlogId": blog_id},
                referer=_section(),
                cookie=cookie_value,
                timeout=timeout,
                poster=poster,
            )
            ok, nick = _buddy_result(data)
        except NeighborError as error:
            failed.append({"blogId": blog_id, "error": str(error), "status": error.status})
            continue
        if ok:
            sent.append({"blogId": blog_id, "nickName": nick})
            record_action(activity, "sent", [blog_id], today=today)
        else:
            failed.append({"blogId": blog_id, "error": "네이버가 신청을 받지 않았습니다(이미 신청·차단 등)"})
    save_activity(activity, state)
    return {
        "ok": bool(sent) or not failed,
        **base,
        "sent": sent,
        "failed": failed,
        "sentToday": len(day_record(activity, today)["sent"]),
    }


def accept_requests(
    targets: Iterable[str],
    *,
    storage_state: Mapping[str, Any] | str | None = None,
    cookie: str | None = None,
    limit: int | str | None = None,
    dry_run: bool = False,
    delay: float = DEFAULT_DELAY,
    state: str | os.PathLike[str] | None = None,
    today: datetime | None = None,
    timeout: float = 15.0,
    poster: POST | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """받은 서로이웃 신청을 수락한다 — 이웃 추가와 같은 호출을 쓴다."""
    targets = [str(item) for item in targets]
    limit_value = daily_limit(limit)
    activity = load_activity(state)
    done = day_record(activity, today)["accepted"]
    plan = plan_sends(targets, done_today=done, limit=limit_value)
    base = {
        "kind": "accept",
        "limit": plan["limit"],
        "sentToday": plan["sentToday"],
        "remaining": plan["remaining"],
        "planned": plan["send"],
        "skipped": plan["skipped"],
    }
    if dry_run:
        return {"ok": True, "dryRun": True, **base, "accepted": [], "failed": []}

    cookie_value = _require_login(storage_state, cookie)
    accepted: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for index, blog_id in enumerate(plan["send"]):
        if index and delay:
            sleep(delay)
        try:
            data = _post_json(
                BUDDY_ADD,
                {"buddyBlogId": blog_id},
                referer=_section(),
                cookie=cookie_value,
                timeout=timeout,
                poster=poster,
            )
            ok, nick = _buddy_result(data)
        except NeighborError as error:
            failed.append({"blogId": blog_id, "error": str(error), "status": error.status})
            continue
        if ok:
            accepted.append({"blogId": blog_id, "nickName": nick})
            record_action(activity, "accepted", [blog_id], today=today)
        else:
            failed.append({"blogId": blog_id, "error": "수락이 처리되지 않았습니다(이미 이웃·신청 없음 등)"})
    save_activity(activity, state)
    return {
        "ok": bool(accepted) or not failed,
        **base,
        "accepted": accepted,
        "failed": failed,
    }


REJECT_SCRIPT = """(args) => {
  const pick = (node) => (node.getAttribute('data-blogid')
    || node.getAttribute('data-blog-id')
    || node.getAttribute('data-domainidorbblogid') || '').trim();
  const nodes = Array.from(document.querySelectorAll('[data-blogid], [data-blog-id], [data-domainidorbblogid]'));
  for (const node of nodes) {
    if (pick(node) !== args.blogId) continue;
    const row = node.closest('li, tr, .item, .buddy, .buddy_item') || node.parentElement;
    if (!row) continue;
    const button = Array.from(row.querySelectorAll('a, button'))
      .find((el) => (el.textContent || '').trim() === '거절');
    if (button) { button.click(); return {clicked: true}; }
  }
  return {clicked: false};
}"""


def reject_requests(
    targets: Iterable[str],
    *,
    session: Any,
    dry_run: bool = False,
    blog_id: str = "",
    delay: float = DEFAULT_DELAY,
    state: str | os.PathLike[str] | None = None,
    today: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """받은 신청을 거절한다 — 관리 화면에서 '거절' 단추를 누르는 길밖에 없다.

    ``session`` 은 :class:`components.browser.BrowserSession` (또는 ``goto``·``evaluate``·
    ``wait`` 만 있는 대역). 여는 사람이 세션을 열고 닫는다.
    """
    targets = [clean_blog_id(item) for item in targets]
    targets = [item for item in targets if item]
    activity = load_activity(state)
    base = {"kind": "reject", "planned": targets, "skipped": []}
    if dry_run:
        return {"ok": True, "dryRun": True, **base, "rejected": [], "failed": []}
    if not targets:
        return {"ok": False, "error": "거절할 블로그 아이디가 없습니다", **base}
    if not blog_id:
        raise NeighborError("거절은 관리 화면에서 하므로 --blog-id 가 필요합니다")
    session.goto(request_url(blog_id))
    session.wait(1.5)
    rejected: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for index, target in enumerate(targets):
        if index and delay:
            sleep(delay)
        result = session.evaluate(REJECT_SCRIPT, {"blogId": target}) or {}
        if result.get("clicked"):
            rejected.append({"blogId": target})
            record_action(activity, "rejected", [target], today=today)
        else:
            failed.append({"blogId": target, "error": "해당 신청 줄이나 '거절' 단추를 찾지 못했습니다"})
        session.wait(0.5)
    save_activity(activity, state)
    return {"ok": bool(rejected) or not failed, **base, "rejected": rejected, "failed": failed}


# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------


def summary_lines(result: Mapping[str, Any]) -> str:
    """CLI·MCP 가 곁들이는 한눈 요약."""
    kind = str(result.get("kind") or "")
    if kind == "list":
        lines = [f"이웃 {result.get('count', 0)}명 (서로이웃 {result.get('mutual', 0)}명 · 전체 {result.get('total', 0)}명)"]
        for buddy in (result.get("buddies") or [])[:15]:
            mark = "서로" if buddy.get("relation") == MUTUAL else "이웃"
            name = buddy.get("nickName") or buddy.get("blogId")
            lines.append(f"- {name} ({buddy.get('blogId')}) · {mark}")
        return "\n".join(lines)
    if kind == "groups":
        lines = [f"이웃 그룹 {result.get('count', 0)}개"]
        lines.extend(f"- {group['name']} ({group['groupId']})" for group in result.get("groups") or [])
        return "\n".join(lines)
    if kind == "requests":
        lines = [f"받은 서로이웃 신청 {result.get('count', 0)}건"]
        for item in (result.get("requests") or [])[:15]:
            lines.append(f"- {item.get('nickName') or item.get('blogId')} ({item.get('blogId')})")
        return "\n".join(lines)
    if kind == "posts":
        lines = [
            f"이웃 새 글 {result.get('count', 0)}편"
            + (f" · 안 읽음 {result.get('unread', 0)}편" if result.get("unread") else "")
        ]
        for post in (result.get("posts") or [])[:15]:
            when = post.get("publishedAt") or ""
            lines.append(f"- {post.get('title')} · {post.get('nickName') or post.get('blogId')} {when}".rstrip())
        return "\n".join(lines)
    if kind in ("send", "accept"):
        label = "신청" if kind == "send" else "수락"
        done_key = "sent" if kind == "send" else "accepted"
        done = list(result.get(done_key) or [])
        planned = list(result.get("planned") or [])
        head = (
            f"{label} 예정 {len(planned)}건"
            if result.get("dryRun")
            else f"{label} {len(done)}건"
        )
        lines = [
            f"{head} · 건너뜀 {len(result.get('skipped') or [])}건"
            f" (오늘 {result.get('sentToday', 0)}/{result.get('limit')}건)"
        ]
        for blog_id in planned if result.get("dryRun") else [item.get("blogId") for item in done]:
            lines.append(f"- {blog_id}")
        for item in result.get("skipped") or []:
            lines.append(f"- 건너뜀 {item.get('blogId')}: {item.get('reason')}")
        for item in result.get("failed") or []:
            lines.append(f"- 실패 {item.get('blogId')}: {item.get('error')}")
        if result.get("dryRun"):
            lines.append("(dry-run — 아무것도 보내지 않았습니다)")
        return "\n".join(lines)
    if kind == "reject":
        return f"거절 {len(result.get('rejected') or [])}건 · 실패 {len(result.get('failed') or [])}건"
    return ""
