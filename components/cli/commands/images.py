"""사진 명령 — 발행용 사진 후처리(sanitize)만."""

from __future__ import annotations

import argparse
from typing import Any

from ..common import emit


def cmd_sanitize(args: argparse.Namespace) -> int:
    from ...images import sanitize as images

    if not args.source:
        raise ValueError("--in 이 필요합니다")
    if args.kind == "thumb" or len(args.source) == 1:
        rows = [
            images.sanitize_file(src, args.out, kind=args.kind,
                                 seed=None if args.seed is None else args.seed + index).to_dict()
            for index, src in enumerate(args.source)
        ]
    else:
        rows = [item.to_dict() for item in images.sanitize_post(
            args.source, args.out, thumb_index=0, seed=args.seed)]
    return emit({"ok": True, "out": str(args.out), "images": rows})


def add_parsers(sub: Any) -> None:
    parser = sub.add_parser("sanitize", help="사진 지문·규격·메타 후처리(발행용)")
    parser.add_argument("--in", dest="source", action="append", default=[],
                        help="입력 사진(여러 번 줄 수 있다)")
    parser.add_argument("--out", default=".", help="출력 폴더")
    parser.add_argument("--kind", default="body", choices=("body", "thumb"))
    parser.add_argument("--seed", type=int, default=None)
    parser.set_defaults(func=cmd_sanitize)
