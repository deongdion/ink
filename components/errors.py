"""오류 코드와 예외 — :class:`ComponentError` 는 ``code`` 와 종료 코드를 들고 다닌다.

종료 코드 규칙::

* ``0`` 성공
* ``1`` 실행 오류 (세션·네트워크·환경)
* ``2`` 입력·사용법 오류 (인자·파일·템플릿·예약 시각)
* ``3`` 발행 차단 — 발행 단추를 누르지 않았으니 다시 걸어도 안전하다
"""

from __future__ import annotations

from typing import Any, Mapping

EXITOK = 0
EXITERROR = 1
EXITUSAGE = 2
EXITBLOCKED = 3

#: 설계에 고정한 에러 코드
BLOGIDMISSING = "BLOGIDMISSING"
TEMPLATEINVALID = "TEMPLATEINVALID"
CONTENTINVALID = "CONTENTINVALID"
SESSIONMISSING = "SESSIONMISSING"
SESSIONEXPIRED = "SESSIONEXPIRED"
IMAGEMISSING = "IMAGEMISSING"
IMAGEUPLOADFAILED = "IMAGEUPLOADFAILED"
CATEGORYNOTFOUND = "CATEGORYNOTFOUND"
VISIBILITYNOTFOUND = "VISIBILITYNOTFOUND"
SCHEDULEINVALID = "SCHEDULEINVALID"
PUBLISHBLOCKED = "PUBLISHBLOCKED"
PLAYWRIGHTMISSING = "PLAYWRIGHTMISSING"
PCAGENTUNREACHABLE = "PCAGENTUNREACHABLE"
PCJOBFAILED = "PCJOBFAILED"
RECEIVERAUTHFAILED = "RECEIVERAUTHFAILED"
RECEIVERBADPAYLOAD = "RECEIVERBADPAYLOAD"
#: 위 코드로 분류되지 않은 일반 오류의 기본값
USAGEERROR = "USAGEERROR"
ERROR = "ERROR"


class ComponentError(RuntimeError):
    """이 패키지의 모든 오류 — ``code`` 와 종료 코드를 들고 다닌다."""

    code = ERROR
    exitcode = EXITERROR

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Mapping[str, Any] | None = None,
        exitcode: int | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        if code:
            self.code = code
        if exitcode is not None:
            self.exitcode = exitcode
        self.details: dict[str, Any] = dict(details or {})
        self.status = status

    def toerror(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"ok": False, "error": str(self), "code": self.code}
        if self.details:
            payload["details"] = dict(self.details)
        if self.status is not None:
            payload["status"] = self.status
        return payload


def badrequest(code: str, message: str, *, details: Mapping[str, Any] | None = None) -> ComponentError:
    """입력·사용법 오류(exit 2)."""
    return ComponentError(message, code=code, details=details, exitcode=EXITUSAGE)


def blocked(code: str, message: str, *, details: Mapping[str, Any] | None = None) -> ComponentError:
    """발행 차단(exit 3) — 아무것도 발행되지 않았다."""
    return ComponentError(message, code=code, details=details, exitcode=EXITBLOCKED)
