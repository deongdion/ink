from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from nb_components import js_bridge, publish
from nb_components.blocks import text_block
from nb_components.publish import NaverBlogPublisher, PublishBlocked, PublishPlan, dialog_plan, parse_schedule

SEOUL = ZoneInfo("Asia/Seoul")


def document() -> dict:
    return {
        "components": [
            {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}]},
            text_block("SE-t", "본문"),
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }


def make_page(records=None, fail_upload=False):
    from tests.conftest import FakePage

    state = {"url": "https://blog.naver.com/deongdion/postwrite"}
    records = records if records is not None else [
        {
            "src": "a.png",
            "url": "https://blogfiles.pstatic.net/a.png",
            "path": "x",
            "fileName": "a.png",
            "width": 100,
            "height": 100,
            "originalWidth": 100,
            "originalHeight": 100,
            "fileSize": 1,
            "domain": "https://blogfiles.pstatic.net",
        }
    ]

    page = FakePage()

    def handler(script, arg):
        if script.startswith("/**"):
            return js_bridge.VERSION
        if "window.__NB && window.__NB.version" in script:
            return js_bridge.VERSION
        if "window.__NB.probe()" in script:
            return {"ready": True, "stage": "editor"}
        if "window.__NB.dismiss()" in script:
            return {"state": "none"}
        if "uploadBatch" in script:
            return records
        if "replaceDocument" in script:
            return {"total": 3, "skipped": 0}
        if "runDialog" in script:
            page.url = "https://blog.naver.com/deongdion/223999999999"
            return {"ok": True, "steps": ["open", "confirm"], "tagsMissed": 1}
        if "saveDraft" in script:
            return {"ok": True}
        if "dialogStep" in script:
            return {"done": True}
        if "fetch(" in script:
            return {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "deongdion"}}
        return None

    page.handler = handler
    return page


def test_dialog_plan_rounds_minutes() -> None:
    plan = PublishPlan(mode="schedule", schedule_at="2099-01-02 09:07", category="여행", tags=["#가", "나"])
    dialog = dialog_plan(plan)
    assert dialog["date"] == "2099. 01. 02"
    assert dialog["hour"] == "09"
    assert dialog["minute"] == "00"
    assert dialog["tags"] == ["가", "나"]


def test_schedule_too_close_rejected() -> None:
    soon = datetime.now(SEOUL) + timedelta(minutes=1)
    with pytest.raises(ValueError):
        parse_schedule(soon)


def test_schedule_requires_value() -> None:
    with pytest.raises(ValueError):
        dialog_plan(PublishPlan(mode="schedule"))


def test_visibility_validation() -> None:
    with pytest.raises(ValueError):
        PublishPlan(visibility="everyone")


def test_mode_validation() -> None:
    with pytest.raises(ValueError):
        PublishPlan(mode="now")


def test_upload_images_reads_records() -> None:
    publisher = NaverBlogPublisher("deongdion", page=make_page())
    publisher.open_editor()
    uploads, failed = publisher.upload_images(document(), {"a.png": b"\x89PNG"})
    assert failed == []
    assert uploads["a.png"].url == "https://blogfiles.pstatic.net/a.png"


def test_upload_images_missing_local_file() -> None:
    publisher = NaverBlogPublisher("deongdion", page=make_page())
    publisher.open_editor()
    uploads, failed = publisher.upload_images(document(), {})
    assert uploads == {}
    assert failed and "찾을 수 없습니다" in failed[0]


def test_run_publish_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("deongdion", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.ok is True
    assert result.mode == "publish"
    assert result.uploaded == 1
    assert result.tags_missed == 1
    assert result.url.startswith("https://blog.naver.com/deongdion/")
    script = page.script_for("window.__NB.runDialog(")
    assert script and '"tags": ["가"]' in script


def test_run_blocks_when_images_missing() -> None:
    publisher = NaverBlogPublisher("deongdion", page=make_page())
    with pytest.raises(PublishBlocked):
        publisher.run(document(), PublishPlan(mode="publish"), images={})


def test_run_editor_mode_allows_missing_images() -> None:
    publisher = NaverBlogPublisher("deongdion", page=make_page())
    result = publisher.run(document(), PublishPlan(mode="editor"), images={})
    assert result.ok is True
    assert result.failed_images


def test_run_draft_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("deongdion", page=page)
    result = publisher.run(document(), PublishPlan(mode="draft"), images={"a.png": b"\x89PNG"})
    assert result.mode == "draft"
    assert page.scripts("saveDraft")


def test_run_schedule_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("deongdion", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="schedule", schedule_at="2099-01-02 09:07"),
        images={"a.png": b"\x89PNG"},
    )
    assert result.mode == "schedule"
    script = page.script_for("window.__NB.runDialog(")
    assert script and '"date": "2099. 01. 02"' in script


def test_no_session_raises_configured(monkeypatch) -> None:
    monkeypatch.delenv("NAVER_COOKIE", raising=False)
    monkeypatch.delenv("NAVER_NID_AUT", raising=False)
    monkeypatch.delenv("NAVER_NID_SES", raising=False)
    monkeypatch.delenv("NB_STORAGE_STATE", raising=False)
    from nb_components import session

    monkeypatch.setattr(session, "DEFAULT_STATE", "/nonexistent/state.json")
    publisher = NaverBlogPublisher("deongdion", storage_state="/nonexistent/state.json")
    with pytest.raises(publish.NotConfigured):
        publisher.start()
