from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from components.editor import jsbridge
from components import publish
from components.errors import ComponentError
from components.content.blocks import text_block
from components.publish import NaverBlogPublisher, PublishBlocked, PublishPlan, dialog_plan, parse_schedule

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
    from conftest import FakePage

    state = {"url": "https://blog.naver.com/myblog/postwrite"}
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
            return jsbridge.VERSION
        if "window.__NB && window.__NB.version" in script:
            return jsbridge.VERSION
        if "window.__NB.probe()" in script:
            return {"ready": True, "stage": "editor"}
        if "window.__NB.dismiss()" in script:
            return {"state": "none"}
        if "uploadBatch" in script:
            return records
        if "replaceDocument" in script:
            return {"total": 3, "skipped": 0}
        if "runDialog" in script:
            page.url = "https://blog.naver.com/myblog/223999999999"
            return {"ok": True, "steps": ["open", "confirm"], "tagsMissed": 1,
                    "tagDetail": {"input": True, "staleRemoved": 0, "kept": [], "added": [], "missed": ["가"]}}
        if "saveDraft" in script:
            return {"ok": True}
        if "dialogStep" in script:
            return {"done": True}
        if "fetch(" in script:
            return {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog"}}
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
    with pytest.raises(ComponentError) as error:
        parse_schedule(soon)
    assert error.value.code == "SCHEDULE_INVALID"


def test_schedule_requires_value() -> None:
    with pytest.raises(ComponentError) as error:
        dialog_plan(PublishPlan(mode="schedule"))
    assert error.value.code == "SCHEDULE_INVALID"


def test_visibility_validation() -> None:
    with pytest.raises(ComponentError) as error:
        PublishPlan(visibility="everyone")
    assert error.value.code == "VISIBILITY_NOT_FOUND"


def test_mode_validation() -> None:
    with pytest.raises(ValueError):
        PublishPlan(mode="now")


def test_upload_images_reads_records() -> None:
    publisher = NaverBlogPublisher("myblog", page=make_page())
    publisher.open_editor()
    uploads, failed = publisher.upload_images(document(), {"a.png": b"\x89PNG"})
    assert failed == []
    assert uploads["a.png"].url == "https://blogfiles.pstatic.net/a.png"


def test_upload_images_missing_local_file() -> None:
    publisher = NaverBlogPublisher("myblog", page=make_page())
    publisher.open_editor()
    uploads, failed = publisher.upload_images(document(), {})
    assert uploads == {}
    assert failed and "찾을 수 없습니다" in failed[0]


def test_run_publish_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.ok is True
    assert result.mode == "publish"
    assert result.uploaded == 1
    assert result.tags_missed == 1
    assert result.url.startswith("https://blog.naver.com/myblog/")
    script = page.script_for("window.__NB.runDialog(")
    assert script and '"tags": ["가"]' in script


def test_publish_carries_tag_detail_and_warns_about_missed_tags() -> None:
    """빠진 태그가 있으면 결과(tagDetail)와 경고에 이름이 남아야 다음에 진단할 수 있다."""
    page = make_page()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.tag_detail["missed"] == ["가"]
    assert result.tag_detail["input"] is True
    assert result.to_dict()["tagDetail"]["missed"] == ["가"]
    assert any("태그 1개를 넣지 못했습니다" in warning and "가" in warning for warning in result.warnings)


def test_run_blocks_when_images_missing() -> None:
    publisher = NaverBlogPublisher("myblog", page=make_page())
    with pytest.raises(PublishBlocked):
        publisher.run(document(), PublishPlan(mode="publish"), images={})


def test_run_editor_mode_allows_missing_images() -> None:
    publisher = NaverBlogPublisher("myblog", page=make_page())
    result = publisher.run(document(), PublishPlan(mode="editor"), images={})
    assert result.ok is True
    assert result.failed_images


def test_run_draft_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(document(), PublishPlan(mode="draft"), images={"a.png": b"\x89PNG"})
    assert result.mode == "draft"
    assert page.scripts("saveDraft")


def test_run_schedule_mode() -> None:
    page = make_page()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="schedule", schedule_at="2099-01-02 09:07"),
        images={"a.png": b"\x89PNG"},
    )
    assert result.mode == "schedule"
    script = page.script_for("window.__NB.runDialog(")
    assert script and '"date": "2099. 01. 02"' in script


def test_no_session_raises_configured() -> None:
    publisher = NaverBlogPublisher("myblog", storage_state="/nonexistent/state.json")
    with pytest.raises(publish.NotConfigured) as error:
        publisher.start()
    assert error.value.code in ("SESSION_MISSING", "PLAYWRIGHT_MISSING")


def test_reconcile_tags_uses_published_post_as_truth() -> None:
    """팝업의 칩이 아니라 글로 옮겨진 태그가 사실이다(2026-12-10 tagsMissed 10 오판)."""
    result = publish.PublishResult(ok=True, mode="publish", tags_missed=0,
                                   published_tags=["루브르 박물관 입장료", "파리뮤지엄패스 가격"])
    plan = PublishPlan(mode="publish", tags=["루브르 박물관 입장료", "파리 뮤지엄패스 가격",
                                             "오르세 미술관 입장료"])
    publish.reconcile_tags(result, plan)
    assert result.tags_missed == 1
    assert any("오르세 미술관 입장료" in warning for warning in result.warnings)


def test_reconcile_tags_flags_post_without_tags() -> None:
    result = publish.PublishResult(ok=True, mode="publish", published_tags=[])
    publish.reconcile_tags(result, PublishPlan(mode="publish", tags=["가", "나"]))
    assert result.tags_missed == 2
    assert any("붙지 않은 태그 2개" in warning for warning in result.warnings)


def test_reconcile_tags_reports_tags_that_were_not_planned() -> None:
    result = publish.PublishResult(ok=True, mode="publish", published_tags=["가", "지난태그"])
    publish.reconcile_tags(result, PublishPlan(mode="publish", tags=["가"]))
    assert result.tags_missed == 0
    assert any("지난태그" in warning for warning in result.warnings)


def test_published_tags_read_from_rss_not_the_post_html() -> None:
    """글 HTML 의 tagNames 는 태그가 있어도 비어 있었다(2026-12-10 실측) — RSS 를 읽는다."""
    publisher = NaverBlogPublisher("myblog", page=make_page())
    feed = (
        "<rss><channel>"
        "<item><guid>https://blog.naver.com/myblog/224511154952</guid>"
        "<tag><![CDATA[가,나 다]]></tag></item>"
        "<item><guid>https://blog.naver.com/myblog/224511154953</guid><tag><![CDATA[]]></tag></item>"
        "</channel></rss>"
    )
    publisher._rss = lambda: feed  # type: ignore[method-assign]
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.published_tags("https://blog.naver.com/myblog/224511154952") == ["가", "나 다"]
    assert publisher.published_tags("https://blog.naver.com/PostView.naver?blogId=myblog&logNo=224511154953") == []
    assert publisher.published_tags("https://blog.naver.com/myblog/224511154999") is None
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.published_tags("https://blog.naver.com/myblog/224511154999", tries=1) is None


def test_log_no_from_post_url() -> None:
    assert publish._log_no("https://blog.naver.com/deongdion/224511154952") == "224511154952"
    assert publish._log_no("https://blog.naver.com/PostView.naver?blogId=x&logNo=224511154952") == "224511154952"
    assert publish._log_no("https://blog.naver.com/x/postwrite") == ""
