"""세션 명령 — status · import · login · pair · serve · clear."""

from __future__ import annotations

import argparse
from typing import Any

from ... import session
from ...errors import SESSION_EXPIRED, SESSION_MISSING, ComponentError
from ..common import emit, fail


def _summary_payload(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "hasLogin": bool(summary.get("has_login")),
        "names": list(summary.get("names") or []),
        "cookies": int(summary.get("cookies") or 0),
        "expiresAt": summary.get("expires_at"),
    }


def cmd_session(args: argparse.Namespace) -> int:
    action = args.session_action

    if action == "status":
        if getattr(args, "via", "local") == "pc":
            from ...pc.publish import session_status_on_pc

            result = session_status_on_pc(token=args.token, remote_root=args.remote_root)
            payload: dict[str, Any] = {
                "ok": bool(result.get("ok", True)),
                "via": "pc",
                "found": bool(result.get("found")),
                "hasLogin": bool(result.get("hasLogin")),
                "names": list(result.get("names") or []),
                "cookies": int(result.get("cookies") or 0),
                "expiresAt": result.get("expiresAt"),
            }
            if result.get("checked") is not None:
                payload["checked"] = result["checked"]
            if not payload["ok"]:
                payload["code"] = result.get("code") or SESSION_MISSING
                payload["error"] = result.get("error") or "PC 세션을 읽지 못했습니다"
                return emit(payload, 1)
            return emit(payload)

        store = session.SessionStore(args.storage_state)
        summary = store.summary()
        payload = {"ok": True, "via": "local", "found": bool(summary["found"]), "path": str(store.path), **_summary_payload(summary)}
        if not args.check:
            return emit(payload)
        if not summary["found"]:
            return emit(
                {
                    **payload,
                    "ok": False,
                    "code": SESSION_MISSING,
                    "error": "세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달하거나 `nbblog session import` 로 넣어 주세요",
                },
                1,
            )
        try:
            checked = session.check_session(path=str(store.path))
        except ComponentError as error:
            payload.update({"ok": False, "code": error.code, "error": str(error)})
            return emit(payload, error.exit_code)
        payload["checked"] = {
            "loggedIn": bool(checked.get("logged_in")),
            "blogId": checked.get("blog_id"),
            "nickName": checked.get("nick_name"),
        }
        if not payload["checked"]["loggedIn"]:
            payload.update(
                {
                    "ok": False,
                    "code": SESSION_EXPIRED,
                    "error": checked.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                }
            )
            return emit(payload, 1)
        return emit(payload)

    if action == "import":
        if args.cookie:
            state = session.storage_state_from_cookies(session.parse_cookie_header(args.cookie))
        elif args.file:
            from pathlib import Path

            try:
                state = session.state_from_cookies_file(args.file)
            except OSError as error:
                return fail(f"쿠키 파일을 읽지 못했습니다: {error}", 2, error_code="CONTENT_INVALID")
        else:
            return fail("--cookie 문자열이나 --file 경로가 필요합니다", 2, error_code="USAGE_ERROR")
        store = session.SessionStore(args.out, allow_legacy=False)
        saved = store.save(state)
        summary = session.cookie_summary(store.load())
        return emit({"ok": True, "path": str(saved), "session": _summary_payload(summary)})

    if action == "login":
        from ...session.login import login_interactive

        path = login_interactive(args.out, headless=not args.headed, timeout=args.timeout)
        store = session.SessionStore(path, allow_legacy=False)
        return emit({"ok": True, "path": str(path), "session": _summary_payload(store.summary())})

    if action == "pair":
        from ...session import receiver

        token_file = receiver.token_path(args.token_file)
        if args.rotate:
            token = receiver.rotate_token(args.token_file)
            created, rotated = True, True
        else:
            token, created = receiver.ensure_token(args.token_file)
            rotated = False
        payload = {
            "ok": True,
            "tokenFile": str(token_file),
            "created": created,
            "rotated": rotated,
            "hint": "확장 옵션(옵션 페이지)의 '페어링 토큰' 칸에 토큰을 붙여넣으세요. 토큰 원문은 파일에만 있습니다.",
        }
        if getattr(args, "print_", False):
            payload["token"] = token
        return emit(payload)

    if action == "serve":
        from ...session import receiver

        return receiver.serve(args.port, session_path=args.session_file, token_file=args.token_file)

    if action == "clear":
        store = session.SessionStore(args.storage_state)
        removed = store.clear()
        return emit({"ok": True, "removed": bool(removed), "path": str(store.path)})

    return fail("알 수 없는 session 동작", 2, error_code="USAGE_ERROR")


def add_parsers(sub: Any) -> None:
    session_parser = sub.add_parser("session", help="로그인 세션 — 상태·확장 수신기·페어링·가져오기")
    session_sub = session_parser.add_subparsers(dest="session_action", required=True)

    status = session_sub.add_parser("status", help="세션 유무·만료 메타만(값 없음)")
    status.add_argument("--storage-state", help="세션 파일 경로")
    status.add_argument("--check", action="store_true", help="네이버에 실제로 로그인되는지 HTTP 로 확인")
    status.add_argument("--via", choices=("local", "pc"), default="local", help="PC 의 세션 파일을 볼지")
    status.add_argument("--token", default=None, help="PC 토큰(--via pc)")
    status.add_argument("--remote-root", default=None, help="PC 작업 폴더(--via pc)")
    status.set_defaults(func=cmd_session)

    import_parser = session_sub.add_parser("import", help="쿠키 문자열·파일에서 세션 저장(수동 fallback)")
    import_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
    import_parser.add_argument("--file", help="쿠키 문자열이나 storage_state.json 파일")
    import_parser.add_argument("--out", help="저장 경로")
    import_parser.set_defaults(func=cmd_session)

    login_parser = session_sub.add_parser("login", help="[로컬 디버그] 브라우저로 로그인하고 세션 저장")
    login_parser.add_argument("--out")
    login_parser.add_argument("--headed", action="store_true", help="화면 있는 브라우저를 연다")
    login_parser.add_argument("--timeout", type=int, default=300)
    login_parser.set_defaults(func=cmd_session)

    pair_parser = session_sub.add_parser("pair", help="확장 페어링 토큰 발급(토큰은 파일에만)")
    pair_parser.add_argument("--rotate", action="store_true", help="새 토큰으로 바꾼다")
    pair_parser.add_argument("--token-file", default=None, help="토큰 파일 경로")
    pair_parser.add_argument("--print", action="store_true", dest="print_", default=False, help="터미널에 토큰 원문을 찍는다(로컬에서만)")
    pair_parser.set_defaults(func=cmd_session)

    serve_parser = session_sub.add_parser("serve", help="확장 세션 loopback 수신기(127.0.0.1:8766)")
    serve_parser.add_argument("--port", type=int, default=None)
    serve_parser.add_argument("--session-file", default=None)
    serve_parser.add_argument("--token-file", default=None)
    serve_parser.set_defaults(func=cmd_session)

    clear_parser = session_sub.add_parser("clear", help="세션 파일 삭제")
    clear_parser.add_argument("--storage-state", help="세션 파일 경로")
    clear_parser.set_defaults(func=cmd_session)
