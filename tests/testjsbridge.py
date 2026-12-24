from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

import pytest

from components.content.blocks import text_block
from components.editor import build as bridge_build
from components.editor import jsbridge


def node_binary() -> str | None:
    try:
        from playwright._impl._driver import compute_driver_executable

        return compute_driver_executable()[0]
    except Exception:  # noqa: BLE001
        pass
    return shutil.which("node")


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


def test_bridge_is_built_from_src() -> None:
    """bridge.js 는 src/*.js 의 산출물이다 — 손으로 고치고 끝내면 어긋난다."""
    assert jsbridge.bridge_source() == bridge_build.build_source()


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


def test_selectors_are_centralised() -> None:
    source = jsbridge.bridge_source()
    assert "var SELECTORS = {" in source
    assert "var TEXT = {" in source
    assert "var TIMEOUT = {" in source
    assert "var STAGE_DEFAULTS = {" in source


def test_replace_script_passes_stage_options() -> None:
    script = jsbridge.replace_script([{"@ctype": "text"}], "제목", "nanumgothic",
                                     {"chunks": 4, "dwellMs": 3000})
    assert "replaceDocument" in script and "\"chunks\": 4" in script
    assert jsbridge.stage_script([], "t").startswith("window.__NB.stage(")


def test_probe_returns_ready_without_mainframe() -> None:
    """postwrite 로 바로 열면 mainFrame 없이 최상위 SmartEditor 가 뜬다."""
    source = jsbridge.bridge_source()
    probe = source[source.index("function probe()") : source.index("function dismiss()")]
    assert "SELECTORS.mainFrame" in probe
    assert "iframe[name=\"mainFrame\"]" in source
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
    source = jsbridge.bridge_source()
    found = re.search(r"var VERSION = '([^']+)'", source)
    assert found, "bridge.js 에 VERSION 선언이 없다"
    assert found.group(1) == jsbridge.VERSION, (found.group(1), jsbridge.VERSION)


def dialog_part() -> str:
    """발행 팝업을 모는 부분 — 태그 단계는 여기에만 있다."""
    source = jsbridge.bridge_source()
    return source[source.index("// 발행 대화상자 — 단계 이름") : source.index("window.__NB = {")]


def all_source() -> str:
    return jsbridge.bridge_source()


def test_tag_input_lookup_does_not_depend_on_one_selector() -> None:
    """2026-12-10 'tagsMissed: 10' — 셀렉터 하나가 빗나가면 태그가 조용히 전부 빠졌다."""
    source = all_source()
    assert "var SELECTORS = {" in source
    for selector in ("input[placeholder*='태그 입력']", "input#tag-input",
                     "[class*='tag_area'] input[type='text']"):
        assert selector in source
    # 숨은 보조 입력(fake-input)은 건드리지 않는다
    assert "aria-hidden" in dialog_part()
    assert "readOnly" in dialog_part()


def test_tag_success_requires_a_chip() -> None:
    """입력칸이 비기만 한 것을 성공으로 치던 예전 판정은 실패를 숨겼다."""
    dialog = dialog_part()
    assert "done: chips > (arg.before || 0)" in dialog
    assert "by: 'cleared'" not in dialog


def test_tag_step_waits_for_input_resets_stale_chips_and_retries() -> None:
    dialog = dialog_part()
    for step in ("'tagReady?'", "'tagCount?'", "'tagReset'", "'tagRetry'", "'tagClear'"):
        assert step in dialog
    for handler in ("stepTagReady", "stepTagCount", "stepTagReset", "stepTagRetry", "stepTagClear"):
        assert f"function {handler}(" in dialog
    run = dialog[dialog.index("async function runDialog") :]
    for needle in ("tagReady?", "tagCount?", "tagReset", "tagRetry", "tagDetail"):
        assert needle in run
    # Enter 를 한 번만 누르고 포기하지 않는다
    assert "retries < TIMEOUT.tagRetries" in run
    # 칩 비교는 공백을 걷어낸다(편집기가 '가을 여행'을 '가을여행'으로 넣는다)
    assert "function chipKey(el)" in dialog and "return dLoose(label)" in dialog


def test_tag_detail_is_reported_with_the_dialog_result() -> None:
    dialog = dialog_part()
    assert "tagDetail: tagDetail" in dialog
    assert "tagDetail.missed" in dialog


def test_tag_step_reports_leftover_chips_outside_the_plan() -> None:
    """계획에 없는 칩(초안에서 따라온 태그)이 남으면 결과에 이름이 있어야 한다."""
    dialog = dialog_part()
    assert "'tagList': stepTagList" in dialog
    assert "extra:" in dialog
    run = dialog[dialog.index("async function runDialog") :]
    assert "tagDetail.extra" in run
    assert "tagDetail.staleLeft" in run
    # 지워지지 않는 칩에 걸려 끝없이 돌지 않는다
    assert "stall < 3" in run


def test_tag_step_leaves_the_plan_in_place_and_only_clears_what_differs() -> None:
    """계획한 태그가 이미 다 달려 있으면 지우지 않는다 — 괜한 삭제로 태그를 잃지 않게."""
    dialog = dialog_part()
    run = dialog[dialog.index("async function runDialog") :]
    run = run[: run.index("if (plan.date)")]
    assert "pre.missing" in run and "pre.extra" in run
    assert "지울 필요 없이 그대로 둔다" in run
    # 계획에 없는 칩이 있을 때만 지운다
    assert "tagReset" in run


def test_tag_step_waits_and_can_open_a_collapsed_tag_area() -> None:
    """태그 칸이 아예 없을 때: 기다리고, 발행 팝업 안의 '태그' 제목만 눌러 펴 본다."""
    source = all_source()
    assert "'tagOpen': stepTagOpen" in source
    assert "layer_publish" in source  # 편집기 본문은 누르지 않는다
    run = dialog_part()[dialog_part().index("async function runDialog") :]
    assert "tagOpen" in run


def test_dialog_steps_are_a_state_machine() -> None:
    source = all_source()
    assert "var DIALOG_STEPS = {" in source
    for step in ("'open': stepOpen", "'dialog?': stepDialogOpen", "'pick': stepPick", "'confirm': stepConfirm",
                 "'visibility': stepVisibility", "'calendar': stepCalendar", "'month': stepMonth", "'day': stepDay",
                 "'time': stepTime", "'reserve': stepReserve"):
        assert step in source
