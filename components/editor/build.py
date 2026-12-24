"""편집기 브리지 빌드 — ``src/*.js`` 를 이어붙여 ``bridge.js`` 하나로 만든다.

    python -m components.editor.build          # bridge.js 다시 쓰기
    python -m components.editor.build --check  # 커밋된 bridge.js 와 같은지만 확인 (다르면 exit 1)

버전은 :mod:`components.editor.version` 한 곳에만 있고, 여기서 ``var VERSION = '…'`` 로 주입한다.
"""

from __future__ import annotations

import sys
from pathlib import Path

try:  # python -m components.editor.build
    from .version import VERSION
except ImportError:  # pragma: no cover - 직접 실행
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from components.editor.version import VERSION

EDITOR_DIR = Path(__file__).resolve().parent
SRC_DIR = EDITOR_DIR / "src"
OUT_FILE = EDITOR_DIR / "bridge.js"
MODULES = ("selects.js", "core.js", "images.js", "document.js", "dialog.js", "api.js")

HEADER = """/**
 * components 브라우저 브릿지 — 네이버 글쓰기 화면 안에서만 도는 순수 JS.
 *
 * 사용자 PC·크롬 확장이 필요 없다. 피클의 browser_evaluate(또는 Playwright의
 * page.evaluate)로 이 파일을 한 번 실행해 두면 window.__NB 가 생기고, 그 뒤로는
 * __NB.* 함수만 부르면 된다. chrome.* API 는 하나도 쓰지 않는다.
 *
 * 편집기는 보통 iframe(name="mainFrame") 안에 살고 SmartEditor 는 그 프레임의
 * 자바스크립트다. 다만 postwrite 로 바로 열면 iframe 없이 최상위 창에 그대로
 * 뜨는 경우가 있어, 이 파일은 **페이지에서도, 프레임 안에서도** 스스로 문맥을
 * 찾는다(ctx). 같은 출처(blog.naver.com)라 contentDocument 로
 * 닿는다 — 닿지 않으면 stage "frame-cross" 로 알린다.
 *
 * 이 파일은 components/editor/src/*.js 를 components/editor/build.py 가 이어붙인
 * 산출물이다. 고칠 때는 src 쪽을 고치고 `python -m components.editor.build` 를 돌린다.
 */
(function () {
  'use strict';
  var VERSION = '__VERSION__';
"""

FOOTER = "})();\n"


def build_source() -> str:
    parts = [HEADER.replace("__VERSION__", VERSION)]
    for name in MODULES:
        path = SRC_DIR / name
        text = path.read_text(encoding="utf-8").rstrip("\n")
        parts.append(f"\n  // ===== {name} =====\n")
        parts.append(text + "\n")
    parts.append(FOOTER)
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    source = build_source()
    if check:
        current = OUT_FILE.read_text(encoding="utf-8") if OUT_FILE.exists() else ""
        if current != source:
            print("bridge.js 가 src 와 다릅니다 — python -m components.editor.build 를 실행하세요", file=sys.stderr)
            return 1
        print(f"bridge.js ok (version {VERSION})")
        return 0
    OUT_FILE.write_text(source, encoding="utf-8")
    print(f"wrote {OUT_FILE.name} (version {VERSION}, {len(source)} bytes)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
