"""발행할 사진 — 문서의 사진 자리와 이미지 입력(경로·URL·bytes)을 붙여넣기 항목으로."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from ..content import publishform
from ..editor import jsbridge
from ..content.publishform import Upload
from .plan import PublishBlocked, PublishError


def makeitem(key: str, value: Any) -> dict[str, Any]:
    """사진 하나를 붙여넣기 항목으로 — 경로·URL·bytes·{path|url|base64}."""
    if isinstance(value, (bytes, bytearray)):
        data = bytes(value)
        name = Path(key).name or "image"
        return {
            "key": key,
            "base64": base64.b64encode(data).decode("ascii"),
            "mime": jsbridge.guessmime(data, name),
            "name": name,
        }
    if isinstance(value, Mapping):
        item = dict(value)
        item.setdefault("key", key)
        return item
    text = str(value)
    if text.startswith("data:"):
        header, unused, payload = text.partition(",")
        return {"key": key, "base64": payload, "mime": header[5:].split(";")[0] or "image/png", "name": Path(key).name}
    if text.startswith("http://") or text.startswith("https://"):
        return {"key": key, "url": text}
    return {"key": key, "path": str(Path(text).expanduser())}


def documentimagesources(document: Mapping[str, Any]) -> list[str]:
    """문서에서 올릴 사진 자리의 src 목록(히든 사진은 뺀다)."""
    sources = [
        str(component.get("src") or "")
        for component in document.get("components") or []
        if component.get("@ctype") == "image"
        and not component.get("hiddenImage")
        and not publishform.ishiddenimage(component)
    ]
    return list(dict.fromkeys(src for src in sources if src))


def collectimageitems(
    document: Mapping[str, Any],
    images: Mapping[str, Any] | Iterable[Any] | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """문서 사진 자리 → 붙여넣기 항목과 못 찾은 src 목록."""
    sources = documentimagesources(document)
    given: dict[str, Any] = {}
    if isinstance(images, Mapping):
        given = {str(key): value for key, value in images.items()}
    elif images is not None:
        values = list(images)
        if len(values) != len(sources):
            raise PublishBlocked(
                f"사진 {len(sources)}자리에 값 {len(values)}개를 받았습니다 — 개수를 맞춰 주세요",
                code="IMAGEMISSING",
            )
        given = dict(zip(sources, values))

    items: list[dict[str, Any]] = []
    missing: list[str] = []
    for src in sources:
        if src in given:
            items.append(makeitem(src, given[src]))
        elif src.startswith("data:"):
            header = src[5:].split(";")[0] or "image/png"
            items.append({"key": src, "base64": src.partition(",")[2], "mime": header})
        elif src.startswith("http://") or src.startswith("https://"):
            items.append({"key": src, "url": src})
        elif Path(src).expanduser().exists():
            items.append({"key": src, "path": str(Path(src).expanduser())})
        else:
            missing.append(f"{src}: 사진 파일을 찾을 수 없습니다")
    return items, missing


def uploadimages(
    call: Callable[..., Any],
    document: Mapping[str, Any],
    images: Mapping[str, Any] | Iterable[Any] | None = None,
) -> tuple[dict[str, Upload], list[str]]:
    """문서의 사진 자리 → 붙여넣기 업로드. ``(src→업로드기록, 실패한 src)``."""
    items, missing = collectimageitems(document, images)
    if missing:
        return {}, missing
    if not items:
        return {}, []
    try:
        records = call(jsbridge.uploadbatchscript(items))
    except Exception as error:  # noqa: BLE001
        raise PublishError(
            f"사진 업로드 중 오류: {error}",
            code="IMAGEUPLOADFAILED",
        ) from error
    uploads: dict[str, Upload] = {}
    failed: list[str] = []
    for record in records or []:
        key = str(record.get("src") or "")
        if record.get("error") or not record.get("url"):
            failed.append(f"{key}: {record.get('error') or '주소를 못 받았어요'}")
            continue
        uploads[key] = Upload.frommapping(record)
    return uploads, failed


__all__ = ["collectimageitems", "documentimagesources", "uploadimages"]
