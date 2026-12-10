from __future__ import annotations

import json
import subprocess
import sys

import pytest

from components import jsbridge
from components.blocks import text_block


def node_binary() -> str | None:
    try:
        from playwright._impl._driver import compute_driver_executable

        return compute_driver_executable()[0]
    except Exception:  # noqa: BLE001
        return None


def test_bridge_source_has_no_extension_api() -> None:
    source = jsbridge.bridge_source()
    assert "window.__NB" in source
    for forbidden in ("chrome.runtime", "chrome.tabs", "chrome.scripting", "chrome.cookies"):
        assert forbidden not in source


def test_bridge_source_has_all_functions() -> None:
    source = jsbridge.bridge_source()
    for name in (
        "probe",
        "dismiss",
        "modelImages",
        "pasteImage",
        "uploadBatch",
        "replaceDocument",
        "stage",
        "newId",
        "dialogStep",
        "runDialog",
        "saveDraft",
    ):
        assert name in source


def test_bridge_uses_se_uuid_ids() -> None:
    """순차 번호(p-d10cp11) 대신 SE-<uuid4> 만 만든다."""
    source = jsbridge.bridge_source()
    assert "crypto.randomUUID" in source
    assert "function newId()" in source
    assert "SE-' + uuidV4()" in source
    assert "id: 'p-'" not in source
    assert "nid('p')" not in source


def test_stage_is_staged_not_instant() -> None:
    """문서를 0초에 한 번에 갈아치우지 않고 클릭·키·스크롤·대기를 섞는다."""
    source = jsbridge.bridge_source()
    stage = source[source.index("async function stageDocument") : source.index("function replaceDocument")]
    for needle in ("setComponentList(structuredClone(fresh.slice(0, upto)))", "execCommand('insertText'",
                   "KeyboardEvent('keydown'", "mousemove", "scroll", "sleep(Math.round(rnd("):
        assert needle in stage
    assert "stats.chunks" in stage


def test_replace_script_passes_stage_options() -> None:
    script = jsbridge.replace_script([{"@ctype": "text"}], "제목", "nanumgothic",
                                     {"chunks": 4, "dwellMs": 3000})
    assert "replaceDocument" in script and "\"chunks\": 4" in script
    assert jsbridge.stage_script([], "t").startswith("window.__NB.stage(")


def test_probe_returns_ready_without_mainframe() -> None:
    """postwrite 로 바로 열면 mainFrame 없이 최상위 SmartEditor 가 뜬다."""
    source = jsbridge.bridge_source()
    probe = source[source.index("function probe()") : source.index("function dismiss()")]
    assert "iframe[name=\"mainFrame\"]" in probe
    assert "window.SmartEditor" in probe
    assert "framed: false" in probe
    assert "page-" in probe


def test_js_escapes_script_tag() -> None:
    assert "</script" not in jsbridge.js({"x": "</script>"})


def test_build_scripts_without_uploads() -> None:
    document = {"components": [{"@ctype": "documentTitle", "title": []}, text_block("SE-t", "본문")]}
    scripts = jsbridge.build_browser_scripts(document)
    assert scripts["version"] == jsbridge.VERSION
    assert "window.__NB" in scripts["install"]
    assert scripts["replace"] is None
    assert scripts["payload"] == document


def test_build_scripts_with_uploads_and_plan() -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": []},
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }
    uploads = {"a.png": {"url": "https://blogfiles.pstatic.net/a.png", "width": 100, "height": 100}}
    scripts = jsbridge.build_browser_scripts(
        document,
        uploads=uploads,
        title="제목",
        plan={"category": "여행", "tags": ["가"], "visibility": "public"},
    )
    assert scripts["payload"]["document"]["components"][1]["@ctype"] == "image"
    assert "replaceDocument" in scripts["replace"]
    assert scripts["dialog"]["run"].startswith("window.__NB.runDialog")
    assert scripts["upload"] is None  # 사진 경로를 안 줬고 src 가 이미지 URL 도 아니다


def test_upload_batch_script_with_base64() -> None:
    script = jsbridge.upload_batch_script([{"key": "a.png", "base64": "AAA", "mime": "image/png"}])
    assert "uploadBatch" in script
    assert "AAA" in script


def test_export_bridge_writes_files(tmp_path) -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": []},
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }
    uploads = {"a.png": {"url": "https://blogfiles.pstatic.net/a.png", "width": 100, "height": 100}}
    files = jsbridge.export_bridge(tmp_path / "bridge", document, uploads=uploads, title="제목")
    names = {path.name for path in files}
    assert {"bridge.js", "payload.json", "scripts.json", "uploads.json", "RUN.md"} <= names
    payload = json.loads((tmp_path / "bridge" / "payload.json").read_text(encoding="utf-8"))
    assert payload["document"]["components"][1]["src"].startswith("https://blogfiles.pstatic.net")


def test_bridge_js_syntax() -> None:
    node = node_binary()
    if not node:
        pytest.skip("node 실행 파일을 찾지 못했습니다")
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "bridge.js"
        path.write_text(jsbridge.bridge_source(), encoding="utf-8")
        result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_image_items_from_document(tmp_path) -> None:
    photo = tmp_path / "a.png"
    photo.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    document = {
        "components": [
            {"@ctype": "image", "src": str(photo)},
            {"@ctype": "image", "src": "https://blogfiles.pstatic.net/h.png?type=w1", "hiddenImage": True},
            {"@ctype": "image", "src": "https://example.com/x.jpg"},
        ]
    }
    items = jsbridge.image_items_from_document(document)
    assert items[0]["path"] == str(photo)
    assert items[1]["url"] == "https://example.com/x.jpg"
    assert len(items) == 2


def test_bridge_version_matches_python() -> None:
    """bridge.js 의 VERSION 과 jsbridge.VERSION 이 다르면 발행이 통째로 막힌다(2026-12-10 겪음)."""
    import re

    source = jsbridge.bridge_source()
    found = re.search(r"var VERSION = '([^']+)'", source)
    assert found, "bridge.js 에 VERSION 선언이 없다"
    assert found.group(1) == jsbridge.VERSION, (found.group(1), jsbridge.VERSION)
