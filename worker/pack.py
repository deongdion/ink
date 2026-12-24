"""확장 폴더를 ``ink.zip`` 하나로 묶는다 — ``GET /download`` 가 내려주는 파일.

    python worker/pack.py            # worker/public/ink.zip 다시 쓰기
    python worker/pack.py --check    # 커밋된 ink.zip 과 같은지만 확인 (다르면 exit 1)

zip 안에는 ``extension/`` 폴더 기준 상대 경로(``manifest.json`` 이 맨 위)로 들어간다.
압축을 풀면 그 폴더를 그대로 크롬·웨일의 "압축해제된 확장 프로그램 로드" 로 고르면 된다.

표준 라이브러리만 쓰고, 숨김 파일·``README.md``·``__pycache__``·``.pyc``·``.map`` 은 뺀다.
같은 소스면 같은 파일 목록·내용이 되고(``--check`` 는 압축 바이트가 아니라 목록과 내용을 비교한다 —
OS 마다 zlib 압축 결과가 조금씩 달라도 통과), zip 안 타임스탬프와 순서는 고정한다.
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "extension"
OUT = HERE / "public" / "ink.zip"
SKIP = {"README.md"}
SKIPSUFFIX = (".pyc", ".map")
STAMP = (2026, 1, 1, 0, 0, 0)


def files() -> list[Path]:
    picked: list[Path] = []
    for path in sorted(SRC.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(SRC)
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            continue
        if rel.name in SKIP or rel.suffix.lower() in SKIPSUFFIX:
            continue
        picked.append(path)
    return picked


def build() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files():
            rel = path.relative_to(SRC).as_posix()
            info = zipfile.ZipInfo(rel, date_time=STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


def check(target: Path) -> bool:
    """zip 안의 파일 목록과 내용이 지금 ``extension/`` 과 같은가."""
    if not target.exists():
        print(f"{target} 이 없습니다 — python worker/pack.py 를 돌려 주세요", file=sys.stderr)
        return False
    expected = [path.relative_to(SRC).as_posix() for path in files()]
    try:
        with zipfile.ZipFile(target) as archive:
            names = archive.namelist()
            if names != expected:
                print(f"{target} 의 파일 목록이 다릅니다 — python worker/pack.py 를 돌려 주세요", file=sys.stderr)
                return False
            for name in expected:
                if archive.read(name) != (SRC / name).read_bytes():
                    print(f"{target} 안 {name} 이 다릅니다 — python worker/pack.py 를 돌려 주세요", file=sys.stderr)
                    return False
    except zipfile.BadZipFile:
        print(f"{target} 이 zip 이 아닙니다 — python worker/pack.py 를 돌려 주세요", file=sys.stderr)
        return False
    print(f"ink.zip ok ({target.stat().st_size} bytes, {len(expected)} files)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="worker/pack.py", description="확장을 ink.zip 으로 묶는다")
    parser.add_argument("--check", action="store_true", help="커밋된 zip 과 같은지만 확인")
    parser.add_argument("--out", default=str(OUT), help="출력 경로 (기본 worker/public/ink.zip)")
    args = parser.parse_args(argv)
    target = Path(args.out)
    if args.check:
        return 0 if check(target) else 1
    data = build()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    print(f"{target} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
