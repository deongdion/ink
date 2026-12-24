"""세션 저장소 — ``storage_state.json`` 한 파일(Playwright 형식).

로그인 판정에 쓰는 쿠키는 **NID_AUT·NID_SES 두 개뿐**이다(:data:`ALLOWED_COOKIES`).
다른 쿠키는 저장하지 않는다(전체 쿠키 복사 금지). 값은 어떤 요약·로그·응답에도
싣지 않고, 파일은 소유자만 읽게(0600) 원자적으로(temp → ``os.replace``) 쓴다.

입수 경로는 둘이다.

1. 브라우저 확장 → PC loopback 수신기(:mod:`components.session.receiver`) → 저장
2. 수동 fallback — ``nbblog session import --file|--cookie`` (로컬 디버그용 ``session login``)

환경변수 쿠키(``NAVER_COOKIE`` / ``NAVER_NID_AUT`` / ``NAVER_NID_SES``) 경로는
없앴다 — 프로세스 환경과 로그로 새기 쉽다.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

from .. import config
from ..errors import EXIT_USAGE, SESSION_MISSING, ComponentError

NAVER_DOMAIN = ".naver.com"
ALLOWED_COOKIES = ("NID_AUT", "NID_SES")
ALLOWED_DOMAINS = (".naver.com", "naver.com", "www.naver.com")


class SessionError(ComponentError):
    """세션이 없거나 로그인이 안 됐을 때."""

    code = SESSION_MISSING
    exit_code = 1


def default_state_path() -> Path:
    return config.default_session_path()


def _cookie(
    name: str,
    value: str,
    domain: str = NAVER_DOMAIN,
    *,
    expires: Any = -1,
    **extra: Any,
) -> dict[str, Any]:
    cookie = {
        "name": name,
        "value": value,
        "domain": domain,
        "path": "/",
        "expires": expires,
        "httpOnly": True,
        "secure": True,
        "sameSite": "None",
    }
    cookie.update(extra)
    return cookie


def parse_cookie_header(text: str, domain: str = NAVER_DOMAIN) -> list[dict[str, Any]]:
    """``"NID_AUT=...; NID_SES=..."`` → Playwright 쿠키 목록.

    JSON 목록이나 ``storage_state.json`` 전문을 줘도 된다.
    """
    raw = (text or "").strip()
    if not raw:
        raise SessionError("쿠키 문자열이 비었습니다", exit_code=EXIT_USAGE)
    if raw.startswith("{") or raw.startswith("["):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise SessionError(f"쿠키 JSON 을 읽지 못했습니다: {error}", exit_code=EXIT_USAGE) from error
        if isinstance(data, Mapping) and isinstance(data.get("cookies"), list):
            return [dict(item) for item in data["cookies"] if isinstance(item, Mapping)]
        if isinstance(data, list):
            return [dict(item) for item in data if isinstance(item, Mapping)]
        raise SessionError("쿠키 JSON 은 목록이거나 {cookies: [...]} 여야 합니다", exit_code=EXIT_USAGE)
    cookies = []
    for part in raw.replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if not name:
            continue
        cookies.append(_cookie(name, value.strip(), domain))
    if not cookies:
        raise SessionError("쿠키 문자열에서 이름=값을 하나도 못 찾았습니다", exit_code=EXIT_USAGE)
    return cookies


def storage_state_from_cookies(cookies: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    return {"cookies": [dict(cookie) for cookie in cookies], "origins": []}


def is_allowed_cookie(cookie: Mapping[str, Any]) -> bool:
    name = str(cookie.get("name") or "")
    domain = str(cookie.get("domain") or "").lower()
    value = cookie.get("value")
    return name in ALLOWED_COOKIES and domain in ALLOWED_DOMAINS and isinstance(value, str) and bool(value)


def is_expired(cookie: Mapping[str, Any], now: float | None = None) -> bool:
    expires = cookie.get("expires", cookie.get("expirationDate"))
    try:
        value = float(expires)
    except (TypeError, ValueError):
        return False
    if value <= 0:  # 세션 쿠키(만료 없음)
        return False
    return value < (now if now is not None else time.time())


def filter_allowed(cookies: Iterable[Mapping[str, Any]], *, drop_expired: bool = False) -> list[dict[str, Any]]:
    """허용 쿠키(NID_AUT·NID_SES)만 골라 Playwright 모양으로 정규화한다."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for cookie in cookies:
        if not isinstance(cookie, Mapping) or not is_allowed_cookie(cookie):
            continue
        name = str(cookie["name"])
        if drop_expired and is_expired(cookie):
            continue
        if name in seen:
            continue
        seen.add(name)
        out.append(
            _cookie(
                name,
                str(cookie["value"]),
                str(cookie.get("domain") or NAVER_DOMAIN).lower(),
                expires=_expires_of(cookie),
                httpOnly=True,
                secure=True,
            )
        )
    return out


def _expires_of(cookie: Mapping[str, Any]) -> Any:
    value = cookie.get("expires", cookie.get("expirationDate", -1))
    try:
        number = float(value)
    except (TypeError, ValueError):
        return -1
    return int(number) if number > 0 else -1


def validate(cookies: Iterable[Mapping[str, Any]], *, now: float | None = None) -> None:
    """허용 쿠키만 있고, NID_AUT·NID_SES 가 둘 다 살아 있는지 확인한다."""
    picked = list(cookies)
    for cookie in picked:
        if not isinstance(cookie, Mapping):
            raise SessionError("쿠키 항목이 사전이 아닙니다", exit_code=EXIT_USAGE)
        name = str(cookie.get("name") or "")
        if name not in ALLOWED_COOKIES:
            raise SessionError(f"허용하지 않는 쿠키입니다: {name or '(이름 없음)'}", exit_code=EXIT_USAGE)
        if not isinstance(cookie.get("value"), str) or not cookie.get("value"):
            raise SessionError(f"쿠키 값이 비었습니다: {name}", exit_code=EXIT_USAGE)
        if str(cookie.get("domain") or "").lower() not in ALLOWED_DOMAINS:
            raise SessionError(f"허용하지 않는 도메인입니다: {cookie.get('domain')}", exit_code=EXIT_USAGE)
        if is_expired(cookie, now):
            raise SessionError(f"쿠키가 만료됐습니다: {name}", code="SESSION_EXPIRED", exit_code=EXIT_USAGE)
    names = {str(cookie.get("name")) for cookie in picked if isinstance(cookie, Mapping)}
    missing = [name for name in ALLOWED_COOKIES if name not in names]
    if missing:
        raise SessionError(
            f"로그인 쿠키가 빠졌습니다: {', '.join(missing)} (NID_AUT·NID_SES 둘 다 필요합니다)",
            exit_code=EXIT_USAGE,
        )


def has_all_login(cookies: Iterable[Mapping[str, Any]]) -> bool:
    """쿠키 목록에 NID_AUT·NID_SES 가 둘 다 있는가."""
    names = {str(cookie.get("name")) for cookie in cookies if isinstance(cookie, Mapping)}
    return all(name in names for name in ALLOWED_COOKIES)


def has_login_cookies(state: Mapping[str, Any] | None) -> bool:
    if not state:
        return False
    cookies = [cookie for cookie in state.get("cookies") or [] if isinstance(cookie, Mapping)]
    names = {str(cookie.get("name")) for cookie in filter_allowed(cookies)}
    return all(name in names for name in ALLOWED_COOKIES)


def cookie_summary(state: Mapping[str, Any] | None) -> dict[str, Any]:
    """세션 파일의 쿠키 이름·만료만 — 값은 절대 내보내지 않는다."""
    if not state:
        return {"has_login": False, "cookies": 0, "names": [], "expires_at": None}
    cookies = [cookie for cookie in state.get("cookies") or [] if isinstance(cookie, Mapping)]
    allowed = filter_allowed(cookies)
    soonest: float | None = None
    for cookie in allowed:
        value = cookie.get("expires")
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number and number > 0:
            soonest = number if soonest is None else min(soonest, number)
    return {
        "has_login": all(name in {c["name"] for c in allowed} for name in ALLOWED_COOKIES),
        "cookies": len(allowed),
        "names": sorted({str(cookie["name"]) for cookie in allowed}),
        "expires_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(soonest)) if soonest else None,
    }


def _restrict(path: Path) -> None:
    """소유자만 읽게 — Unix 0600, Windows 는 상속을 걷어내고 본인만 허용(가능하면)."""
    try:
        path.chmod(0o600)
    except OSError:
        pass
    if sys.platform != "win32":
        return
    user = (os.environ.get("USERNAME") or "").strip()
    if not user:
        return
    try:
        import subprocess

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        startup = None
        if hasattr(subprocess, "STARTUPINFO"):
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
            startup.wShowWindow = 0
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
            capture_output=True,
            timeout=10,
            creationflags=flags,
            startupinfo=startup,
            check=False,
        )
    except Exception:  # noqa: BLE001 — ACL 은 가능하면 거는 덤이다
        pass


class SessionStore:
    """``storage_state.json`` 하나를 읽고 원자적으로 쓴다."""

    def __init__(self, path: str | Path | None = None, *, allow_legacy: bool = True) -> None:
        self._explicit = path is not None
        self.path = Path(path).expanduser() if path is not None else config.default_session_path()
        self.allow_legacy = allow_legacy

    def candidates(self) -> list[Path]:
        paths = [self.path]
        if self.allow_legacy and not self._explicit:
            for legacy in config.legacy_session_paths():
                if legacy not in paths:
                    paths.append(legacy)
        return paths

    def load(self) -> dict[str, Any] | None:
        for candidate in self.candidates():
            if not candidate.exists():
                continue
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise SessionError(f"세션 파일을 읽지 못했습니다: {candidate} ({error})") from error
            if not isinstance(data, Mapping) or not isinstance(data.get("cookies"), list):
                raise SessionError(f"세션 파일 모양이 아닙니다: {candidate}")
            return dict(data)
        return None

    def save(self, state: Mapping[str, Any]) -> Path:
        """허용 쿠키만 정규화해 원자적으로 저장한다(temp → 0600 → os.replace)."""
        cookies = filter_allowed(state.get("cookies") or [])
        validate(cookies)
        payload = storage_state_from_cookies(cookies)
        target = self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.parent.chmod(0o700)
        except OSError:
            pass
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            _restrict(tmp)
            os.replace(tmp, target)
            _restrict(target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        return target

    def cookies_for_playwright(self, state: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """Playwright ``add_cookies``/``storage_state`` 에 그대로 넣을 쿠키 — 만료된 것은 뺀다."""
        state = state if state is not None else self.load()
        if not state:
            return []
        return filter_allowed(state.get("cookies") or [], drop_expired=True)

    def summary(self) -> dict[str, Any]:
        state = self.load()
        return {"found": bool(state), **cookie_summary(state)}

    def clear(self) -> bool:
        """세션 파일을 지운다 — 있으면 True."""
        if self.path.exists():
            self.path.unlink()
            return True
        return False


# ---------------------------------------------------------------------------
# 옛 자리에서 쓰던 이름들 — 얇게 남긴다
# ---------------------------------------------------------------------------


def save_storage_state(state: Mapping[str, Any], path: str | Path | None = None) -> Path:
    return SessionStore(path, allow_legacy=False).save(state)


def import_cookie_header(cookie: str, path: str | Path | None = None) -> Path:
    return save_storage_state(storage_state_from_cookies(parse_cookie_header(cookie)), path)


def state_from_cookies_file(path: str | Path) -> dict[str, Any]:
    return storage_state_from_cookies(parse_cookie_header(Path(path).read_text(encoding="utf-8")))


def load_storage_state(
    path: str | Path | None = None,
    cookies: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """세션을 읽는다 — 인자 쿠키가 있으면 그것, 아니면 파일. 없으면 ``None``."""
    if cookies:
        return storage_state_from_cookies(list(cookies))
    return SessionStore(path).load()


def summarize_cookie_header(cookie: str) -> list[str]:
    """쿠키 문자열의 이름만 — 로그·보고에 값을 남기지 않기 위해."""
    return [str(item.get("name")) for item in parse_cookie_header(cookie)]
