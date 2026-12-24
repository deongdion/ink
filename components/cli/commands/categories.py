"""카테고리 명령 — 글을 넣을 자리(분류)를 번호·부모와 함께 읽는다."""

from __future__ import annotations

import argparse
from typing import Any

from ... import config
from ... import categories as categories_mod
from ..common import emit, write_json


def cmd_categories(args: argparse.Namespace) -> int:
    blog_id = config.settings().require_blog_id(args.blog_id)
    data = categories_mod.fetch_categories(blog_id, storage_state=args.storage_state, cookie=args.cookie)
    payload = {"ok": True, **data, "text": categories_mod.summary_lines(data)}
    if args.out:
        write_json(payload, args.out)
    return emit(payload)


def add_parsers(sub: Any) -> None:
    parser = sub.add_parser("categories", help="블로그 카테고리 목록 — 부모·글 수까지")
    parser.add_argument("--blog-id", default=None, help="내 블로그 아이디 (없으면 NB_BLOG_ID 환경변수)")
    parser.add_argument("--storage-state", help="비공개·이웃공개 블로그용 세션")
    parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=... (수동 fallback)")
    parser.add_argument("--out")
    parser.set_defaults(func=cmd_categories)
