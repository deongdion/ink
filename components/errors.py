"""오류 코드와 예외 — CLI JSON 계약의 한 곳.

모든 CLI 실패는 ``{"ok": false, "error": "...", "code": "...", "details": {...}}``
꼴로 나가고, 종료 코드는 오류 종류를 따른다.

* ``0`` 성공
* ``1`` 실행 오류 (세션·네트워크·환경)
* ``2`` 입력·사용법 오류 (인자·파일·템플릿·예약 시각)
* ``3`` 발행 차단 — 발행 단추를 누르지 않았으니 다시 걸어도 안전하다
"""

from __future__ import annotations

from typing import Any, Mapping

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3

#: 설계에 고정한 에러 코드
BLOG_ID_MISSING = "BLOG_ID_MISSING"
TEMPLATE_INVALID = "TEMPLATE_INVALID"
CONTENT_INVALID = "CONTENT_INVALID"
SESSION_MISSING = "SESSION_MISSING"
SESSION_EXPIRED = "SESSION_EXPIRED"
IMAGE_MISSING = "IMAGE_MISSING"
IMAGE_UPLOAD_FAILED = "IMAGE_UPLOAD_FAILED"
CATEGORY_NOT_FOUND = "CATEGORY_NOT_FOUND"
VISIBILITY_NOT_FOUND = "VISIBILITY_NOT_FOUND"
SCHEDULE_INVALID = "SCHEDULE_INVALID"
PUBLISH_BLOCKED = "PUBLISH_BLOCKED"
PLAYWRIGHT_MISSING = "PLAYWRIGHT_MISSING"
PC_AGENT_UNREACHABLE = "PC_AGENT_UNREACHABLE"
PC_JOB_FAILED = "PC_JOB_FAILED"
RECEIVER_AUTH_FAILED = "RECEIVER_AUTH_FAILED"
RECEIVER_BAD_PAYLOAD = "RECEIVER_BAD_PAYLOAD"
#: 위 코드로 분류되지 않은 일반 오류의 기본값
USAGE_ERROR = "USAGE_ERROR"
ERROR = "ERROR"


class ComponentError(RuntimeError):
    """이 패키지의 모든 오류 — ``code`` 와 종료 코드를 들고 다닌다."""

    code = ERROR
    exit_code = EXIT_ERROR

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
        exit_code: int | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        if code:
            self.code = code
        if exit_code is not None:
            self.exit_code = exit_code
        self.details: dict[str, Any] = dict(details or {})
        self.status = status

    def to_error(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"ok": False, "error": str(self), "code": self.code}
        if self.details:
            payload["details"] = dict(self.details)
        if self.status is not None:
            payload["status"] = self.status
        return payload


def bad_request(code: str, message: str, *, details: Mapping[str, Any] | None = None) -> ComponentError:
    """입력·사용법 오류(exit 2)."""
    return ComponentError(message, code=code, details=details, exit_code=EXIT_USAGE)


def blocked(code: str, message: str, *, details: Mapping[str, Any] | None = None) -> ComponentError:
    """발행 차단(exit 3) — 아무것도 발행되지 않았다."""
    return ComponentError(message, code=code, details=details, exit_code=EXIT_BLOCKED)
