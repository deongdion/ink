"""확장 전용 loopback 수신기 — 같은 PC의 브라우저 확장이 세션을 넘기는 유일한 길.

* 바인딩은 ``127.0.0.1`` 뿐이다(0.0.0.0 금지, 터널로 노출하지 않는다).
* ``POST /v1/session`` 하나만 받는다: ``Origin: chrome-extension://…``, ``Bearer``
  페어링 토큰, ``application/json`` ≤ 8KB, NID_AUT·NID_SES 두 쿠키만.
* 받은 쿠키는 :class:`components.session.store.SessionStore` 로 원자적 0600 저장.
  응답·로그에는 쿠키 값을 절대 싣지 않는다(이름·만료 메타만).
* ``GET /v1/health`` 는 토큰 없이 생존만 알린다.
"""

from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import re
import secrets
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .. import config
from ..errors import RECEIVER_AUTH_FAILED, RECEIVER_BAD_PAYLOAD
from .store import (
    ALLOWED_COOKIES,
    SessionError,
    SessionStore,
    _restrict,
    _cookie,
    cookie_summary,
    storage_state_from_cookies,
)

LOGGER = logging.getLogger("nbcomponents.receiver")
SERVICE = "nbcomponents-session-receiver"
SCHEMA_VERSION = 1
MAX_BODY_BYTES = 8192
MAX_COOKIE_VALUE = 4096
RECEIVER_DOMAINS = (".naver.com", "naver.com")
EXTENSION_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
SEOUL = ZoneInfo("Asia/Seoul")
TOKEN_MIN_LENGTH = 32


class ReceiverError(Exception):
    """수신기가 요청을 거절할 때 — 상태 코드와 에러 코드를 들고 다닌다."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


# ---------------------------------------------------------------------------
# 페어링 토큰
# ---------------------------------------------------------------------------


def token_path(path: str | Path | None = None) -> Path:
    return Path(path).expanduser() if path else config.default_token_path()


def read_token(path: str | Path | None = None) -> str | None:
    target = token_path(path)
    if not target.exists():
        return None
    token = target.read_text(encoding="utf-8").strip()
    return token or None


def _write_secret(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.parent.chmod(0o700)
    except OSError:
        pass
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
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


def rotate_token(path: str | Path | None = None) -> str:
    """새 페어링 토큰(32바이트 랜덤, URL-safe base64)."""
    target = token_path(path)
    token = secrets.token_urlsafe(32)
    _write_secret(target, token + "\n")
    return token


def ensure_token(path: str | Path | None = None) -> tuple[str, bool]:
    """토큰을 읽고, 없으면 하나 만든다 → ``(토큰, 새로 만들었나)``."""
    existing = read_token(path)
    if existing and len(existing) >= TOKEN_MIN_LENGTH:
        return existing, False
    return rotate_token(path), True


# ---------------------------------------------------------------------------
# 요청 검증
# ---------------------------------------------------------------------------


def _now_iso(now: float | None = None) -> str:
    moment = datetime.fromtimestamp(now if now is not None else time.time(), SEOUL)
    return moment.isoformat(timespec="seconds")


def parse_payload(payload: Any, *, now: float | None = None) -> dict[str, Any]:
    """확장이 보낸 JSON → Playwright storage_state. 잘못되면 :class:`ReceiverError`(400)."""
    stamp = now if now is not None else time.time()
    if not isinstance(payload, Mapping):
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "본문이 JSON 객체가 아닙니다")
    if payload.get("schema") != SCHEMA_VERSION:
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "schema 는 1 이어야 합니다")
    raw_cookies = payload.get("cookies")
    if not isinstance(raw_cookies, list) or not (1 <= len(raw_cookies) <= len(ALLOWED_COOKIES)):
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "cookies 는 1~2개 목록이어야 합니다")

    cookies: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_cookies:
        if not isinstance(item, Mapping):
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "쿠키 항목이 사전이 아닙니다")
        name = item.get("name")
        if name not in ALLOWED_COOKIES:
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "허용하지 않는 쿠키입니다")
        if name in seen:
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, f"쿠키가 중복입니다: {name}")
        seen.add(name)
        value = item.get("value")
        if not isinstance(value, str) or not value:
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, f"쿠키 값이 비었습니다: {name}")
        if len(value) > MAX_COOKIE_VALUE:
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, f"쿠키 값이 너무 깁니다: {name}")
        domain = str(item.get("domain") or "").lower()
        if domain not in RECEIVER_DOMAINS:
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "허용하지 않는 도메인입니다")
        if str(item.get("path") or "") != "/":
            raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "cookie path 는 '/' 여야 합니다")
        session_cookie = bool(item.get("session"))
        expires = -1
        if not session_cookie:
            raw_expiry = item.get("expirationDate")
            if raw_expiry is not None:
                if isinstance(raw_expiry, bool) or not isinstance(raw_expiry, (int, float)):
                    raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "expirationDate 가 숫자가 아닙니다")
                if float(raw_expiry) <= stamp:
                    raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, f"만료된 쿠키입니다: {name}")
                expires = int(float(raw_expiry))
        cookies.append(
            _cookie(
                str(name),
                value,
                domain,
                expires=expires,
                httpOnly=True,
                secure=True,
            )
        )
    missing = [name for name in ALLOWED_COOKIES if name not in seen]
    if missing:
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, f"로그인 쿠키가 빠졌습니다: {', '.join(missing)}")
    return storage_state_from_cookies(cookies)


def _parse_content_length(headers: Any) -> int:
    raw = headers.get("Content-Length")
    if raw is None:
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "Content-Length 가 필요합니다")
    try:
        length = int(str(raw).strip())
    except ValueError as error:
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "Content-Length 가 숫자가 아닙니다") from error
    if length <= 0:
        raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "본문이 비었습니다")
    if length > MAX_BODY_BYTES:
        raise ReceiverError(413, RECEIVER_BAD_PAYLOAD, f"본문이 너무 큽니다(최대 {MAX_BODY_BYTES}바이트)")
    return length


class ReceiverServer(ThreadingHTTPServer):
    """127.0.0.1 에만 열리는 수신기 서버."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        port: int,
        *,
        session_path: str | Path | None = None,
        token_file: str | Path | None = None,
        expected_origin: str | None = None,
    ) -> None:
        self.session_path = Path(session_path).expanduser() if session_path else config.default_session_path()
        self.token_file = token_path(token_file)
        self.expected_origin = expected_origin
        super().__init__(("127.0.0.1", int(port)), ReceiverHandler)

    @property
    def port(self) -> int:
        return int(self.server_address[1])


class ReceiverHandler(BaseHTTPRequestHandler):
    server: ReceiverServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    server_version = "nbcomponents-session-receiver"
    sys_version = ""

    # -- 공통 --------------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        # 기본 핸들러는 요청 줄 전체를 남긴다 — 여기서는 짧게 남긴다(쿠키 값 금지)
        LOGGER.info("%s %s", self.address_string(), fmt % args)

    def _send(self, status: int, payload: Mapping[str, Any], *, headers: Mapping[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, error: ReceiverError, *, headers: Mapping[str, str] | None = None) -> None:
        LOGGER.info("reject %s %s -> %s %s", self.command, self.path, error.status, error.code)
        self._send(error.status, {"ok": False, "code": error.code, "error": str(error)}, headers=headers)

    def _check_host(self) -> None:
        host = str(self.headers.get("Host") or "").strip().lower()
        allowed = {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}
        if host not in allowed:
            raise ReceiverError(403, RECEIVER_AUTH_FAILED, "허용하지 않는 Host 입니다")

    def _check_origin(self) -> str:
        origin = str(self.headers.get("Origin") or "").strip()
        if not EXTENSION_ORIGIN.match(origin):
            raise ReceiverError(403, RECEIVER_AUTH_FAILED, "브라우저 확장 출처가 아닙니다")
        if self.server.expected_origin and origin != self.server.expected_origin:
            raise ReceiverError(403, RECEIVER_AUTH_FAILED, "페어링된 확장이 아닙니다")
        return origin

    def _check_token(self) -> None:
        header = str(self.headers.get("Authorization") or "")
        scheme, _, value = header.partition(" ")
        token = read_token(self.server.token_file)
        if scheme.lower() != "bearer" or not token or not value:
            raise ReceiverError(401, RECEIVER_AUTH_FAILED, "페어링 토큰이 필요합니다")
        if not hmac.compare_digest(value.strip(), token):
            raise ReceiverError(401, RECEIVER_AUTH_FAILED, "페어링 토큰이 맞지 않습니다")

    # -- 메서드 ------------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        try:
            self._check_host()
            origin = self._check_origin()
        except ReceiverError as error:
            self._error(error)
            return
        if self.path.split("?", 1)[0] != "/v1/session":
            self._send(404, {"ok": False, "code": "NOT_FOUND", "error": "없는 경로입니다"})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._check_host()
        except ReceiverError as error:
            self._error(error)
            return
        if self.path.split("?", 1)[0] == "/v1/health":
            self._send(200, {"ok": True, "service": SERVICE})
            return
        self._send(404, {"ok": False, "code": "NOT_FOUND", "error": "없는 경로입니다"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            self._check_host()
            self._check_origin()
            self._check_token()
            if self.path.split("?", 1)[0] != "/v1/session":
                raise ReceiverError(404, "NOT_FOUND", "없는 경로입니다")
            length = _parse_content_length(self.headers)
            content_type = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "Content-Type 은 application/json 이어야 합니다")
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ReceiverError(400, RECEIVER_BAD_PAYLOAD, "본문 JSON 을 읽지 못했습니다") from error
            state = parse_payload(payload)
        except ReceiverError as error:
            self._error(error)
            return

        store = SessionStore(self.server.session_path)
        try:
            saved = store.save(state)
        except SessionError as error:
            self._error(ReceiverError(400, RECEIVER_BAD_PAYLOAD, str(error)))
            return
        summary = cookie_summary(state)
        LOGGER.info("saved session cookies=%d names=%s", summary["cookies"], ",".join(summary["names"]))
        self._send(
            200,
            {
                "ok": True,
                "savedAt": _now_iso(),
                "hasLogin": True,
                "names": summary["names"],
                "expiresAt": summary["expires_at"],
            },
        )


def make_server(
    port: int = config.DEFAULT_RECEIVER_PORT,
    *,
    session_path: str | Path | None = None,
    token_file: str | Path | None = None,
    expected_origin: str | None = None,
) -> ReceiverServer:
    """수신기 서버를 만든다(아직 돌리지 않음). 토큰이 없으면 만든다."""
    ensure_token(token_file)
    return ReceiverServer(
        int(port),
        session_path=session_path,
        token_file=token_file,
        expected_origin=expected_origin,
    )


def serve(
    port: int | None = None,
    *,
    session_path: str | Path | None = None,
    token_file: str | Path | None = None,
) -> int:
    """수신기를 이 프로세스에서 계속 돌린다(``components.session.serve()``)."""
    server = make_server(config.DEFAULT_RECEIVER_PORT if port is None else int(port),
                         session_path=session_path, token_file=token_file)
    info = {
        "ok": True,
        "service": SERVICE,
        "url": f"http://127.0.0.1:{server.port}",
        "sessionFile": str(server.session_path),
        "tokenFile": str(server.token_file),
    }
    print(json.dumps(info, ensure_ascii=False), flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="components.session.receiver", description="확장 세션 loopback 수신기")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--session-file", default=None)
    parser.add_argument("--token-file", default=None)
    args = parser.parse_args(argv)
    return serve(args.port, session_path=args.session_file, token_file=args.token_file)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
