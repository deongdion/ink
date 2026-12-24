"""집 PC 명령 — 진짜 크롬·한국 IP로 확인·로그인·발행."""

from __future__ import annotations

import argparse
from typing import Any

from ... import config
from ..common import emit, fail, read_data

BLOCK_EXIT_CODES = ("PUBLISH_BLOCKED", "IMAGE_MISSING", "IMAGE_UPLOAD_FAILED", "VISIBILITY_NOT_FOUND", "CATEGORY_NOT_FOUND")


def cmd_pc(args: argparse.Namespace) -> int:
    from ...pc import publish as pc_publish

    settings = config.settings()
    if args.check:
        blog_id = settings.require_blog_id(args.blog_id)
        check = pc_publish.check_pc(args.token, blog_id=blog_id, remote_root=args.remote_root)
        if not check.get("ok"):
            payload = {"ok": False, "check": check, "code": check.get("code") or "PC_JOB_FAILED",
                       "error": check.get("error") or "PC 확인이 실패했습니다"}
            return emit(payload, 3 if payload["code"] in BLOCK_EXIT_CODES else 1)
        return emit({"ok": True, "check": check})
    if args.login:
        blog_id = settings.require_blog_id(args.blog_id)
        login = pc_publish.login_pc(
            args.token,
            blog_id=blog_id,
            wait_seconds=args.wait,
            local_shot=args.shot,
            remote_root=args.remote_root,
        )
        if not login.get("ok"):
            return emit({"ok": False, "login": login, "code": login.get("code") or "PC_JOB_FAILED",
                         "error": login.get("error") or "PC 로그인이 끝나지 않았습니다"}, 1)
        return emit({"ok": True, "login": login})
    if not args.document:
        return fail("--document 또는 --check 가 필요합니다", 2, error_code="USAGE_ERROR")
    blog_id = settings.require_blog_id(args.blog_id)
    document = read_data(args.document)
    result = pc_publish.publish_on_pc(
        document,
        args.images or None,
        token=args.token,
        blog_id=blog_id,
        title=args.title,
        mode=args.mode,
        remote_root=args.remote_root,
    )
    ok = bool(result.get("ok"))
    payload: dict[str, Any] = {"ok": ok, "result": result}
    if not ok:
        payload["code"] = result.get("code") or "PC_JOB_FAILED"
        payload["error"] = result.get("error") or "PC 발행이 실패했습니다"
        code = 3 if payload["code"] in BLOCK_EXIT_CODES else 1
        return emit(payload, code)
    return emit(payload)


def add_parsers(sub: Any) -> None:
    pc_parser = sub.add_parser("pc", help="집 PC(진짜 크롬·한국 IP)로 확인·발행")
    pc_parser.add_argument("--check", action="store_true", help="PC 로그인·브라우저 상태만 확인")
    pc_parser.add_argument("--login", action="store_true", help="PC 크롬 로그인 창을 열어 둔다(사람이 직접 로그인)")
    pc_parser.add_argument("--wait", type=int, default=240, help="로그인 기다리는 초")
    pc_parser.add_argument("--shot", default=None, help="로그인 창 그림을 저장할 작업 공간 경로")
    pc_parser.add_argument("--document", default=None, help="doc.json 경로")
    pc_parser.add_argument("--images", action="append", default=[], metavar="FILE",
                           help="문서의 사진 자리 순서대로 주는 사진 경로 (여러 번 줄 수 있다)")
    pc_parser.add_argument("--title", default="")
    pc_parser.add_argument("--mode", default="editor", choices=("editor", "draft", "publish", "schedule"))
    pc_parser.add_argument("--blog-id", default=None, help="내 블로그 아이디 (없으면 NB_BLOG_ID)")
    pc_parser.add_argument("--token", default=None, help="PC 토큰(없으면 PC_AGENT_TOKEN)")
    pc_parser.add_argument("--remote-root", default=None, help="PC 작업 폴더(기본 blogauto, NB_PC_REMOTE_ROOT)")
    pc_parser.set_defaults(func=cmd_pc)
