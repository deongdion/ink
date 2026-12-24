"""옛 loopback 수신기 — 0.3 이하 확장이 같은 PC로 세션을 넘기던 길. 지금 확장은 ink.bloub.app 만 쓴다.

* 바인딩은 ``127.0.0.1`` 뿐이다(0.0.0.0 금지, 터널로 노출하지 않는다).
* ``PUT /session`` 하나만 받는다(옛 확장 호환 별칫 ``POST /v1/session``):
  ``Origin: chrome-extension://…``, ``Bearer`` 페어링 토큰, ``application/json`` ≤ 8KB,
  NID_AUT·NID_SES 두 쿠키만.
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
from ..errors import DENIED, CORRUPT
from .store import (
    COOKIES,
    Error as Native,
    Store,
    restrict,
    cookie,
    summary,
    wrap,
)

LOGGER = logging.getLogger("ink.receiver")
SERVICE = "receiver"
SCHEMA = 1
BODY = 8192
COOKIE = 4096
DOMAINS = (".naver.com", "naver.com")
ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
SEOUL = ZoneInfo("Asia/Seoul")
LENGTH = 32


class Error(Exception):
    """수신기가 요청을 거절할 때 — 상태 코드와 에러 코드를 들고 다닌다."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


# ---------------------------------------------------------------------------
# 페어링 토큰
# ---------------------------------------------------------------------------


def where(path: str | Path | None = None) -> Path:
    return Path(path).expanduser() if path else config.pair()


def read(path: str | Path | None = None) -> str | None:
    target = where(path)
    if not target.exists():
        return None
    token = target.read_text(encoding="utf-8").strip()
    return token or None


def write(target: Path, text: str) -> None:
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
        restrict(tmp)
        os.replace(tmp, target)
        restrict(target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def rotate(path: str | Path | None = None) -> str:
    """새 페어링 토큰(32바이트 랜덤, URL-safe base64)."""
    target = where(path)
    token = secrets.token_urlsafe(32)
    write(target, token + "\n")
    return token


def ensure(path: str | Path | None = None) -> tuple[str, bool]:
    """토큰을 읽고, 없으면 하나 만든다 → ``(토큰, 새로 만들었나)``."""
    existing = read(path)
    if existing and len(existing) >= LENGTH:
        return existing, False
    return rotate(path), True


# ---------------------------------------------------------------------------
# 요청 검증
# ---------------------------------------------------------------------------


def stamp(now: float | None = None) -> str:
    moment = datetime.fromtimestamp(now if now is not None else time.time(), SEOUL)
    return moment.isoformat(timespec="seconds")


def payload(payload: Any, *, now: float | None = None) -> dict[str, Any]:
    """확장이 보낸 JSON → Playwright storage_state. 잘못되면 :class:`ReceiverError`(400)."""
    stamp = now if now is not None else time.time()
    if not isinstance(payload, Mapping):
        raise Error(400, CORRUPT, "본문이 JSON 객체가 아닙니다")
    if payload.get("schema") != SCHEMA:
        raise Error(400, CORRUPT, "schema 는 1 이어야 합니다")
    items = payload.get("cookies")
    if not isinstance(items, list) or not (1 <= len(items) <= len(COOKIES)):
        raise Error(400, CORRUPT, "cookies 는 1~2개 목록이어야 합니다")

    cookies: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            raise Error(400, CORRUPT, "쿠키 항목이 사전이 아닙니다")
        name = item.get("name")
        if name not in COOKIES:
            raise Error(400, CORRUPT, "허용하지 않는 쿠키입니다")
        if name in seen:
            raise Error(400, CORRUPT, f"쿠키가 중복입니다: {name}")
        seen.add(name)
        value = item.get("value")
        if not isinstance(value, str) or not value:
            raise Error(400, CORRUPT, f"쿠키 값이 비었습니다: {name}")
        if len(value) > COOKIE:
            raise Error(400, CORRUPT, f"쿠키 값이 너무 깁니다: {name}")
        domain = str(item.get("domain") or "").lower()
        if domain not in DOMAINS:
            raise Error(400, CORRUPT, "허용하지 않는 도메인입니다")
        if str(item.get("path") or "") != "/":
            raise Error(400, CORRUPT, "cookie path 는 '/' 여야 합니다")
        soft = bool(item.get("session"))
        expires = -1
        if not soft:
            until = item.get("expirationDate")
            if until is not None:
                if isinstance(until, bool) or not isinstance(until, (int, float)):
                    raise Error(400, CORRUPT, "expirationDate 가 숫자가 아닙니다")
                if float(until) <= stamp:
                    raise Error(400, CORRUPT, f"만료된 쿠키입니다: {name}")
                expires = int(float(until))
        cookies.append(
            cookie(
                str(name),
                value,
                domain,
                expires=expires,
                httpOnly=True,
                secure=True,
            )
        )
    missing = [name for name in COOKIES if name not in seen]
    if missing:
        raise Error(400, CORRUPT, f"로그인 쿠키가 빠졌습니다: {', '.join(missing)}")
    return wrap(cookies)


def length(headers: Any) -> int:
    raw = headers.get("Content-Length")
    if raw is None:
        raise Error(400, CORRUPT, "Content-Length 가 필요합니다")
    try:
        length = int(str(raw).strip())
    except ValueError as error:
        raise Error(400, CORRUPT, "Content-Length 가 숫자가 아닙니다") from error
    if length <= 0:
        raise Error(400, CORRUPT, "본문이 비었습니다")
    if length > BODY:
        raise Error(413, CORRUPT, f"본문이 너무 큽니다(최대 {BODY}바이트)")
    return length


class Server(ThreadingHTTPServer):
    """127.0.0.1 에만 열리는 수신기 서버."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        port: int,
        *,
        session: str | Path | None = None,
        token: str | Path | None = None,
        origin: str | None = None,
    ) -> None:
        self.session = Path(session).expanduser() if session else config.path()
        self.token = where(token)
        self.origin = origin
        super().__init__(("127.0.0.1", int(port)), Handler)

    @property
    def port(self) -> int:
        return int(self.server_address[1])


class Handler(BaseHTTPRequestHandler):
    server: Server  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    server_version = "receiver"
    sys_version = ""

    # -- 공통 --------------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        # 기본 핸들러는 요청 줄 전체를 남긴다 — 여기서는 짧게 남긴다(쿠키 값 금지)
        LOGGER.info("%s %s", self.address_string(), fmt % args)

    def send(self, status: int, payload: Mapping[str, Any], *, headers: Mapping[str, str] | None = None) -> None:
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

    def reject(self, error: Error, *, headers: Mapping[str, str] | None = None) -> None:
        LOGGER.info("reject %s %s -> %s %s", self.command, self.path, error.status, error.code)
        self.send(error.status, {"ok": False, "code": error.code, "error": str(error)}, headers=headers)

    def host(self) -> None:
        host = str(self.headers.get("Host") or "").strip().lower()
        allowed = {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}
        if host not in allowed:
            raise Error(403, DENIED, "허용하지 않는 Host 입니다")

    def origin(self) -> str:
        origin = str(self.headers.get("Origin") or "").strip()
        if not ORIGIN.match(origin):
            raise Error(403, DENIED, "브라우저 확장 출처가 아닙니다")
        if self.server.origin and origin != self.server.origin:
            raise Error(403, DENIED, "페어링된 확장이 아닙니다")
        return origin

    def token(self) -> None:
        header = str(self.headers.get("Authorization") or "")
        scheme, unused, value = header.partition(" ")
        token = read(self.server.token)
        if scheme.lower() != "bearer" or not token or not value:
            raise Error(401, DENIED, "페어링 토큰이 필요합니다")
        if not hmac.compare_digest(value.strip(), token):
            raise Error(401, DENIED, "페어링 토큰이 맞지 않습니다")

    # -- 메서드 ------------------------------------------------------------
    def session_route(self) -> bool:
        """세션 경로인가 — ``/session`` · ``/v1/session`` 둘 다 받는다."""
        return self.path.split("?", 1)[0] in ("/session", "/v1/session")

    def do_OPTIONS(self) -> None:  # noqa: N802
        try:
            self.host()
            origin = self.origin()
        except Error as error:
            self.reject(error)
            return
        if not self.session_route():
            self.send(404, {"ok": False, "code": "unknown", "error": "없는 경로입니다"})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "PUT, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        try:
            self.host()
        except Error as error:
            self.reject(error)
            return
        if self.path.split("?", 1)[0] == "/v1/health":
            self.send(200, {"ok": True, "service": SERVICE})
            return
        self.send(404, {"ok": False, "code": "unknown", "error": "없는 경로입니다"})

    def do_PUT(self) -> None:  # noqa: N802
        self.do_POST()

    def do_POST(self) -> None:  # noqa: N802
        try:
            self.host()
            self.origin()
            self.token()
            if not self.session_route():
                raise Error(404, "unknown", "없는 경로입니다")
            size = length(self.headers)
            kind = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if kind != "application/json":
                raise Error(400, CORRUPT, "Content-Type 은 application/json 이어야 합니다")
            raw = self.rfile.read(size)
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise Error(400, CORRUPT, "본문 JSON 을 읽지 못했습니다") from error
            state = payload(body)
        except Error as error:
            self.reject(error)
            return

        store = Store(self.server.session)
        try:
            saved = store.save(state)
        except Native as error:
            self.reject(Error(400, CORRUPT, str(error)))
            return
        meta = summary(state)
        LOGGER.info("saved session cookies=%d names=%s", meta["cookies"], ",".join(meta["names"]))
        self.send(
            200,
            {
                "ok": True,
                "saved": stamp(),
                "valid": True,
                "names": meta["names"],
                "expires": meta["expires"],
            },
        )


def make(
    port: int = config.PORT,
    *,
    session: str | Path | None = None,
    token: str | Path | None = None,
    origin: str | None = None,
) -> Server:
    """수신기 서버를 만든다(아직 돌리지 않음). 토큰이 없으면 만든다."""
    ensure(token)
    return Server(
        int(port),
        session=session,
        token=token,
        origin=origin,
    )


def serve(
    port: int | None = None,
    *,
    session: str | Path | None = None,
    token: str | Path | None = None,
) -> int:
    """수신기를 이 프로세스에서 계속 돌린다(``components.session.serve()``)."""
    server = make(config.PORT if port is None else int(port),
                         session=session, token=token)
    info = {
        "ok": True,
        "service": SERVICE,
        "url": f"http://127.0.0.1:{server.port}",
        "session": str(server.session),
        "token": str(server.token),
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
    parser.add_argument("--sessionfile", default=None)
    parser.add_argument("--tokenfile", default=None)
    args = parser.parse_args(argv)
    return serve(args.port, session=args.session, token=args.token)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
