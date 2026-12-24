"""발행 계획 — 무엇을 할지(편집기까지/임시저장/즉시/예약)와 예약 시각·대화상자 값."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ..errors import (
    STOP,
    UNINSTALLED,
    BLOCKED,
    HIDDEN,
    Fault,
)

SEOUL = ZoneInfo("Asia/Seoul")
URL = "https://blog.naver.com/{id}/postwrite"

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


class Error(Fault):
    """발행이 안 됐을 때."""

    code = "broken"
    exitcode = 1


class Missing(Error):
    """playwright·세션이 없어 시작조차 못 할 때."""

    code = UNINSTALLED
    exitcode = 1


class Blocked(Error):
    """발행 직전에 멈춘 것 — 누르지 않았으니 다시 걸어도 안전하다."""

    code = BLOCKED
    exitcode = STOP


@dataclass
class Plan:
    """무엇을 할지 — 편집기에 넣기만 / 임시저장 / 즉시발행 / 예약발행."""

    mode: str = "editor"  # editor | draft | publish | schedule
    category: str = ""
    number: str = ""
    parent: str = ""
    tags: list[str] = field(default_factory=list)
    visibility: str = ""  # public | neighbor | mutual | private (빈 값이면 건드리지 않음)
    at: str | datetime | None = None
    dwell: int | None = None
    partial: bool = False

    def __post_init__(self) -> None:
        if self.mode not in ("editor", "draft", "publish", "schedule"):
            raise ValueError(f"mode 는 editor/draft/publish/schedule 중 하나입니다: {self.mode}")
        if self.visibility and self.visibility not in VISIBILITY:
            raise Fault(
                f"visibility 는 public/neighbor/mutual/private 중 하나입니다: {self.visibility}",
                code=HIDDEN,
                exitcode=2,
            )


@dataclass
class Result:
    ok: bool
    mode: str
    url: str | None = None
    uploaded: int = 0
    failed: list[str] = field(default_factory=list)
    skipped: int = 0
    missed: int = 0
    detail: dict[str, Any] = field(default_factory=dict)
    published: list[str] | None = None
    warnings: list[str] = field(default_factory=list)
    verified: bool = False
    screenshot: str | None = None

    def dump(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mode": self.mode,
            "url": self.url,
            "uploaded": self.uploaded,
            "failed": self.failed,
            "skipped": self.skipped,
            "missed": self.missed,
            "detail": self.detail,
            "tags": self.published,
            "warnings": self.warnings,
            "verified": self.verified,
            "screenshot": self.screenshot,
        }


def when(value: str | datetime, *, now: datetime | None = None) -> datetime:
    """예약 시각 → 서울 시간. 지난 시각이거나 5분 안이면 거부한다."""
    if isinstance(value, datetime):
        at = value
    else:
        text = str(value).strip().replace(" ", "T")
        try:
            at = datetime.fromisoformat(text)
        except ValueError as error:
            raise Fault(
                f"예약 시각은 'YYYY-MM-DD HH:MM' 꼴입니다: {value!r}",
                code="schedule",
                exitcode=2,
            ) from error
    if at.tzinfo is None:
        at = at.replace(tzinfo=SEOUL)
    now = now or datetime.now(SEOUL)
    if at < now + timedelta(minutes=5):
        raise Fault(
            f"예약 시각이 너무 가깝거나 지났습니다: {at.strftime('%Y-%m-%d %H:%M')} "
            "(지금부터 5분 뒤 이후로 잡아 주세요)",
            code="schedule",
            exitcode=2,
        )
    return at.astimezone(SEOUL)


def dialog(plan: Plan, *, now: datetime | None = None) -> dict[str, Any]:
    """발행 대화상자에 넘길 값 — 편집기는 분을 10분 단위로만 고른다."""
    tags = [str(tag).replace("#", "").strip() for tag in plan.tags]
    tags = [tag for tag in tags if tag][:30]
    out: dict[str, Any] = {
        "category": plan.category or "",
        "categoryNo": plan.number or "",
        "parent": plan.parent or "",
        "tags": tags,
        "visibility": plan.visibility or "",
    }
    if plan.mode == "schedule":
        if not plan.at:
            raise Fault("예약발행에는 scheduleat 이 필요합니다", code="schedule", exitcode=2)
        at = when(plan.at, now=now)
        minute = (at.minute // 10) * 10
        out.update(
            {
                "date": f"{at.year}. {at.month:02d}. {at.day:02d}",
                "hour": f"{at.hour:02d}",
                "minute": f"{minute:02d}",
            }
        )
    return out


def log(url: str) -> str:
    """글 주소에서 logNo 를 꺼낸다."""
    found = re.search(r"(?:logNo=|/)(\d{8,})", str(url))
    return found.group(1) if found else ""


def code(message: str) -> str:
    """대화상자에서 멈춘 메시지를 오류 코드로 나눈다."""
    if "공개 설정" in message:
        return HIDDEN
    if "카테고리" in message:
        return "category"
    return BLOCKED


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
