"""명령줄 — 피클이 ``shell`` 에서 JSON 으로 바로 쓰는 도구.

모든 명령은 표준출력에 JSON 한 덩어리를 낸다.

* 성공: ``{"ok": true, ...}``
* 실패: ``{"ok": false, "error": "사람용 메시지", "code": "SESSION_EXPIRED", "details": {...}}``
* 종료 코드: ``0`` 성공 / ``1`` 실행 오류 / ``2`` 입력·사용법 오류 / ``3`` 발행 차단(아무것도 발행되지 않음)

    nbblog blocks
    nbblog template list
    nbblog fill --template review --content content.yaml --out doc.json --preview preview.html
    nbblog preview --document doc.json --out preview.html
    nbblog payload --document doc.json --uploads uploads.json --out payload.json
    nbblog bridge-js --document doc.json --out bridge/
    nbblog session status [--via pc] [--check]
    nbblog session pair [--rotate]
    nbblog session serve
    nbblog categories --blog-id myblog
    nbblog publish --document doc.json --blog-id myblog --mode draft --images images.json
    nbblog pc --check --blog-id myblog
    nbblog pc --document doc.json --blog-id myblog --mode editor
    nbblog post --template review --content content.yaml --mode draft --via-pc
    nbblog sanitize --in a.png --out out/ --kind body
    nbblog example --out nbexample
"""

from __future__ import annotations

import sys

from .. import __version__
from ..errors import EXIT_USAGE, USAGE_ERROR, ComponentError
from .common import JsonArgumentParser, emit_error, fail


def build_parser() -> JsonArgumentParser:
    from .commands import categories, content, images, pc, publish, session

    parser = JsonArgumentParser(
        prog="nbblog",
        description="네이버 블로그 스마트에디터 ONE 블럭 컴포넌트 · 템플릿 · 채우기 · 발행",
    )
    parser.add_argument("--version", action="version", version=f"nbcomponents {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    content.add_parsers(sub)
    session.add_parsers(sub)
    publish.add_parsers(sub)
    categories.add_parsers(sub)
    pc.add_parsers(sub)
    images.add_parsers(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except ComponentError as error:
        return emit_error(error)
    try:
        return int(args.func(args) or 0)
    except ComponentError as error:
        return emit_error(error)
    except (ValueError, KeyError) as error:
        return fail(str(error), EXIT_USAGE, error_code=USAGE_ERROR)
    except KeyboardInterrupt:  # pragma: no cover
        return fail("중단했습니다", 130, error_code="INTERRUPTED")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
