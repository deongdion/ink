"""발행 확인 · 태그 재확인 — 팝업 칩이 아니라 글에 실제로 붙은 태그로 본다."""

from __future__ import annotations

import re
import time
from typing import Any, Callable, TYPE_CHECKING
from urllib.parse import unquote

from .. import net
from .plan import Plan, Result, log

if TYPE_CHECKING:  # pragma: no cover
    from .publisher import Publisher


def parse(feed: str, log: str) -> list[str] | None:
    """RSS 에서 그 글의 ``<tag>`` 를 읽는다 — 글을 못 찾으면 ``None``."""
    for item in re.findall(r"<item>(.*?)</item>", feed, re.S):
        guid = re.search(r"<guid>(.*?)</guid>", item, re.S)
        if not guid or log not in guid.group(1):
            continue
        tag = re.search(r"<tag><!\[CDATA\[(.*?)\]\]></tag>", item, re.S)
        if not tag:
            return []
        return [part.strip() for part in tag.group(1).split(",") if part.strip()]
    return None


def listed(raw: Any, no: str) -> list[str] | None:
    """``BlogTagListInfo.naver`` 응답 → 태그. 글이 목록에 없으면 ``None``(모름)."""
    try:
        rows = net.parse(raw)["taglist"]
    except (net.Error, KeyError, TypeError, AttributeError):
        return None
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and str(row.get("logno")) == no:
            return [part.strip() for part in unquote(str(row.get("tagName") or "")).split(",") if part.strip()]
    return None


def key(value: str) -> str:
    """편집기는 태그의 띄어쓰기를 지우기도 한다 — 비교는 공백을 걷어내고 한다."""
    return re.sub(r"\s+", "", str(value).replace("#", "")).lower()


def tags(result: Result, plan: Plan) -> None:
    """발행된 글의 태그와 계획을 맞춰 본다 — 팝업의 칩이 아니라 글에 붙은 값으로.

    2026-12-10 발행은 팝업 단계에서 tagsMissed 10 을 보고했지만 글에는 태그 10개가 다 붙어
    있었다(본문 해시태그가 발행 폼의 태그로 미리 채워져 같은 태그 입력이 중복으로 거절된 것).
    그래서 팝업의 칩이 아니라 글에서 확인한 값(``publishedtags``)을 사실로 삼는다.
    """
    planned = [str(tag).replace("#", "").strip() for tag in plan.tags if str(tag).strip()]
    published = result.published
    if published is None:
        if planned:
            result.warnings.append("발행된 글에서 태그 목록을 확인하지 못했습니다 — 글에서 직접 확인해 주세요")
        return
    have = {key(tag) for tag in published}
    want = {key(tag) for tag in planned}
    missing = [tag for tag in planned if key(tag) not in have]
    extra = [tag for tag in published if key(tag) not in want]
    if planned:
        result.missed = len(missing)
    if missing:
        result.warnings.append("글에 붙지 않은 태그 %d개: %s" % (len(missing), ", ".join(missing)))
    if extra:
        result.warnings.append("계획에 없던 태그가 글에 붙었습니다: " + ", ".join(extra))


def rss(id: str, *, timeout: float = 20.0) -> str | None:
    """블로그 RSS 원문 — 같은 PC(한국 IP)에서 받는다."""
    url = "https://rss.blog.naver.com/%s.xml" % id
    try:
        return net.text(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    except Exception:  # noqa: BLE001 — 확인은 덤이다
        return None


def published(
    feed: Callable[[], str | None],
    url: str,
    *,
    tries: int = 4,
    pause: float = 4.0,
    wait: Callable[[float], None] | None = None,
) -> list[str] | None:
    """발행된 글에 실제로 붙은 태그 — RSS 의 ``<tag>`` 로 확인한다.

    2026-12-10 실측: 태그 10개가 붙은 글에서도 글 HTML 의 ``tagNames``·``tagList_`` 는
    비어 있었다. 믿을 수 있는 곳은 RSS 다 — 글마다 ``<tag>가,나</tag>`` 를 싣는다.
    글이 아직 RSS 에 안 올라왔으면 ``None``(모름).
    """
    no = log(url)
    if not no:
        return None
    for attempt in range(max(1, tries)):
        raw = feed()
        if raw:
            parsed = parse(raw, no)
            if parsed is not None:
                return parsed
        if attempt + 1 < tries:
            if wait is not None:
                wait(pause)
            else:
                time.sleep(pause)
    return None


def confirm(publisher: "Publisher", source: str, plan: Plan, *, timeout: float = 60.0) -> bool:
    """발행 단추를 누른 뒤 — 편집기 주소를 떠나 블로그 글로 갔는가."""
    from ..editor import jsbridge

    deadline = time.time() + timeout
    while time.time() < deadline:
        publisher.page.wait(0.5)
        url = publisher.page.url
        if url != source and "/postwrite" not in url and "GoBlogWrite" not in url:
            return True
        try:
            state = publisher.call(jsbridge.step("dialog?", {}))
            if isinstance(state, dict) and state.get("done") is False:
                # 대화상자가 닫혔다 — 받아들여진 쪽이지만 주소 이동이 늦을 수 있다
                pass
        except Exception:  # noqa: BLE001
            pass
    if plan.mode == "schedule":
        publisher.warnings.append(
            "예약 창은 닫혔지만 블로그로 넘어가는 것을 보지 못했습니다 — 네이버 글 관리 › 예약 글에서 확인해 주세요"
        )
    else:
        publisher.warnings.append("발행 단추를 눌렀지만 글로 넘어가는 것을 보지 못했습니다 — 블로그에서 확인해 주세요")
    return False


__all__ = [
    "parse",
    "listed",
    "key",
    "tags",
    "rss",
    "published",
    "confirm",
]
