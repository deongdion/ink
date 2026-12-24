"""CLI 공통 — 입출력(JSON 1덩어리), 오류 응답, 공통 인자."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

from ..content.registry import BlockRegistry, default_registry
from ..content.theme import Theme, load_theme, parse_override
from ..errors import CONTENT_INVALID, USAGE_ERROR, ComponentError, bad_request


class JsonArgumentParser(argparse.ArgumentParser):
    """argparse 사용법 오류도 JSON 계약으로 낸다."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise bad_request(USAGE_ERROR, message)


def read_data(path: str | None) -> Any:
    """JSON/YAML 파일 또는 ``-``(표준입력)."""
    if path in (None, ""):
        return None
    if path == "-":
        text = sys.stdin.read()
        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            raise bad_request(CONTENT_INVALID, f"표준입력 JSON 을 읽지 못했습니다: {error}") from error
    file = Path(path).expanduser()
    try:
        raw = file.read_text(encoding="utf-8")
    except OSError as error:
        raise bad_request(CONTENT_INVALID, f"파일을 읽지 못했습니다: {file} ({error})") from error
    if file.suffix.lower() in (".yaml", ".yml"):
        import yaml

        return yaml.safe_load(raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        import yaml

        return yaml.safe_load(raw)


def write_json(data: Any, path: str | None) -> str | None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if not path or path == "-":
        print(text)
        return None
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return str(target)


def load_document(path: str) -> dict[str, Any]:
    data = read_data(path)
    if not isinstance(data, Mapping):
        raise bad_request(CONTENT_INVALID, f"문서 파일이 사전이 아닙니다: {path}")
    if "document" in data and isinstance(data["document"], Mapping):
        return dict(data["document"])
    if "components" not in data:
        raise bad_request(CONTENT_INVALID, "문서에 components 가 없습니다 — fill 결과나 SE 문서 JSON 을 주세요")
    return dict(data)


def emit(payload: Mapping[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def fail(
    message: str,
    code: int = 1,
    *,
    error_code: str | None = None,
    details: Mapping[str, Any] | None = None,
    **extra: Any,
) -> int:
    payload: dict[str, Any] = {"ok": False, "error": message}
    if error_code:
        payload["code"] = error_code
    if details:
        payload["details"] = dict(details)
    payload.update(extra)
    return emit(payload, code)


def emit_error(error: ComponentError) -> int:
    return emit(error.to_error(), error.exit_code)


def theme_from_args(args: argparse.Namespace) -> Theme:
    overrides = parse_override(getattr(args, "theme_override", None))
    return load_theme(getattr(args, "theme", None), overrides)


def registry_from_args(args: argparse.Namespace) -> BlockRegistry:
    registry = default_registry()
    for path in getattr(args, "registry", None) or []:
        registry.load(path)
    return registry


def normalize_uploads(document: Mapping[str, Any], data: Any) -> dict[str, Any]:
    """업로드 기록 → ``{문서 src: 기록}``. 목록이면 사진 순서대로 붙인다."""
    if data is None:
        return {}
    if isinstance(data, Mapping):
        if "uploads" in data and isinstance(data["uploads"], (list, Mapping)):
            return normalize_uploads(document, data["uploads"])
        return {str(key): value for key, value in data.items()}
    if isinstance(data, list):
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image" and not component.get("hiddenImage")
        ]
        out: dict[str, Any] = {}
        free = [item for item in data if isinstance(item, Mapping)]
        by_src = {str(item.get("src") or ""): item for item in free if item.get("src")}
        for src in sources:
            if src in by_src:
                out[src] = by_src[src]
        remaining = [item for item in free if not item.get("src")]
        for src in sources:
            if src not in out and remaining:
                out[src] = remaining.pop(0)
        if remaining:
            raise bad_request(CONTENT_INVALID, f"업로드 기록이 사진보다 많습니다 ({len(remaining)}개 남음)")
        return out
    raise bad_request(CONTENT_INVALID, "uploads 는 사전이거나 목록이어야 합니다")


def normalize_images(document: Mapping[str, Any], data: Any) -> dict[str, Any] | list[Any] | None:
    if data is None:
        return None
    if isinstance(data, Mapping):
        if "images" in data and isinstance(data["images"], (list, Mapping)):
            return normalize_images(document, data["images"])
        return {str(key): value for key, value in data.items()}
    if isinstance(data, list):
        return data
    raise bad_request(CONTENT_INVALID, "images 는 사전이거나 목록이어야 합니다")


def add_theme_args(sub: argparse.ArgumentParser, *, default: str | None = "default") -> None:
    sub.add_argument("--theme", default=default, help="default | classic | 테마 YAML/JSON 경로")
    sub.add_argument("--theme-override", action="append", metavar="KEY=VALUE", help="테마 값 하나 바꾸기")


def add_registry_args(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--registry", action="append", metavar="FILE", help="커스텀 블럭 정의 YAML/JSON")
