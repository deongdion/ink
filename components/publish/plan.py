"""발행 계획 — 무엇을 할지(편집기까지/임시저장/즉시/예약)와 예약 시각·대화상자 값."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ..errors import (
    EXITBLOCKED,
    PLAYWRIGHTMISSING,
    PUBLISHBLOCKED,
    VISIBILITYNOTFOUND,
    ComponentError,
)

SEOUL = ZoneInfo("Asia/Seoul")
EDITORURL = "https://blog.naver.com/{blogid}/postwrite"

VISIBILITY = {
    "public": "전체공개",
    "neighbor": "이웃공개",
    "mutual": "서로이웃공개",
    "private": "비공개",
    "전체공개": "전체공개",
    "이웃공개": "이웃공개",
    "서로이웃공개": "서로이웃공개",
    "비공개": "비공개",
}


class PublishError(ComponentError):
    """발행이 안 됐을 때."""

    code = "PUBLISHFAILED"
    exitcode = 1


class NotConfigured(PublishError):
    """playwright·세션이 없어 시작조차 못 할 때."""

    code = PLAYWRIGHTMISSING
    exitcode = 1


class PublishBlocked(PublishError):
    """발행 직전에 멈춘 것 — 누르지 않았으니 다시 걸어도 안전하다."""

    code = PUBLISHBLOCKED
    exitcode = EXITBLOCKED


@dataclass
class PublishPlan:
    """무엇을 할지 — 편집기에 넣기만 / 임시저장 / 즉시발행 / 예약발행."""

    mode: str = "editor"  # editor | draft | publish | schedule
    category: str = ""
    categoryno: str = ""
    categoryparent: str = ""
    tags: list[str] = field(default_factory=list)
    visibility: str = ""  # public | neighbor | mutual | private (빈 값이면 건드리지 않음)
    scheduleat: str | datetime | None = None
    dwellseconds: int | None = None
    allowmissingimages: bool = False

    def __post_init__(self) -> None:
        if self.mode not in ("editor", "draft", "publish", "schedule"):
            raise ValueError(f"mode 는 editor/draft/publish/schedule 중 하나입니다: {self.mode}")
        if self.visibility and self.visibility not in VISIBILITY:
            raise ComponentError(
                f"visibility 는 public/neighbor/mutual/private 중 하나입니다: {self.visibility}",
                code=VISIBILITYNOTFOUND,
                exitcode=2,
            )


@dataclass
class PublishResult:
    ok: bool
    mode: str
    url: str | None = None
    uploaded: int = 0
    failedimages: list[str] = field(default_factory=list)
    skippedblocks: int = 0
    tagsmissed: int = 0
    tagdetail: dict[str, Any] = field(default_factory=dict)
    publishedtags: list[str] | None = None
    warnings: list[str] = field(default_factory=list)
    verified: bool = False
    screenshot: str | None = None

    def todict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mode": self.mode,
            "url": self.url,
            "uploaded": self.uploaded,
            "failedImages": self.failedimages,
            "skippedBlocks": self.skippedblocks,
            "tagsMissed": self.tagsmissed,
            "tagDetail": self.tagdetail,
            "publishedTags": self.publishedtags,
            "warnings": self.warnings,
            "verified": self.verified,
            "screenshot": self.screenshot,
        }


def parseschedule(value: str | datetime, *, now: datetime | None = None) -> datetime:
    """예약 시각 → 서울 시간. 지난 시각이거나 5분 안이면 거부한다."""
    if isinstance(value, datetime):
        at = value
    else:
        text = str(value).strip().replace(" ", "T")
        try:
            at = datetime.fromisoformat(text)
        except ValueError as error:
            raise ComponentError(
                f"예약 시각은 'YYYY-MM-DD HH:MM' 꼴입니다: {value!r}",
                code="SCHEDULEINVALID",
                exitcode=2,
            ) from error
    if at.tzinfo is None:
        at = at.replace(tzinfo=SEOUL)
    now = now or datetime.now(SEOUL)
    if at < now + timedelta(minutes=5):
        raise ComponentError(
            f"예약 시각이 너무 가깝거나 지났습니다: {at.strftime('%Y-%m-%d %H:%M')} "
            "(지금부터 5분 뒤 이후로 잡아 주세요)",
            code="SCHEDULEINVALID",
            exitcode=2,
        )
    return at.astimezone(SEOUL)


def dialogplan(plan: PublishPlan, *, now: datetime | None = None) -> dict[str, Any]:
    """발행 대화상자에 넘길 값 — 편집기는 분을 10분 단위로만 고른다."""
    tags = [str(tag).replace("#", "").strip() for tag in plan.tags]
    tags = [tag for tag in tags if tag][:30]
    out: dict[str, Any] = {
        "category": plan.category or "",
        "categoryNo": plan.categoryno or "",
        "categoryParent": plan.categoryparent or "",
        "tags": tags,
        "visibility": plan.visibility or "",
    }
    if plan.mode == "schedule":
        if not plan.scheduleat:
            raise ComponentError("예약발행에는 scheduleat 이 필요합니다", code="SCHEDULEINVALID", exitcode=2)
        at = parseschedule(plan.scheduleat, now=now)
        minute = (at.minute // 10) * 10
        out.update(
            {
                "date": f"{at.year}. {at.month:02d}. {at.day:02d}",
                "hour": f"{at.hour:02d}",
                "minute": f"{minute:02d}",
            }
        )
    return out


def postno(url: str) -> str:
    """글 주소에서 logNo 를 꺼낸다."""
    found = re.search(r"(?:logNo=|/)(\d{8,})", str(url))
    return found.group(1) if found else ""


def blockedcodefor(message: str) -> str:
    """대화상자에서 멈춘 메시지를 오류 코드로 나눈다."""
    if "공개 설정" in message:
        return VISIBILITYNOTFOUND
    if "카테고리" in message:
        return "CATEGORYNOTFOUND"
    return PUBLISHBLOCKED


__all__ = [
    "EDITORURL",
    "SEOUL",
    "VISIBILITY",
    "NotConfigured",
    "PublishBlocked",
    "PublishError",
    "PublishPlan",
    "PublishResult",
    "blockedcodefor",
    "dialogplan",
    "parseschedule",
]
