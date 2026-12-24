from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from components.editor import jsbridge
from components import publish
from components.errors import ComponentError
from components.content.blocks import textblock
from components.publish import NaverBlogPublisher, PublishBlocked, PublishPlan, dialogplan, parseschedule

SEOUL = ZoneInfo("Asia/Seoul")


def document() -> dict:
    return {
        "components": [
            {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}]},
            textblock("SE-t", "본문"),
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }


def makepage(records=None, failupload=False):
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
        if "window.nbBridge && window.nbBridge.version" in script:
            return jsbridge.VERSION
        if "window.nbBridge.probe()" in script:
            return {"ready": True, "stage": "editor"}
        if "window.nbBridge.dismiss()" in script:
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


def testdialogplanroundsminutes() -> None:
    plan = PublishPlan(mode="schedule", scheduleat="2099-01-02 09:07", category="여행", tags=["#가", "나"])
    dialog = dialogplan(plan)
    assert dialog["date"] == "2099. 01. 02"
    assert dialog["hour"] == "09"
    assert dialog["minute"] == "00"
    assert dialog["tags"] == ["가", "나"]


def testscheduletoocloserejected() -> None:
    soon = datetime.now(SEOUL) + timedelta(minutes=1)
    with pytest.raises(ComponentError) as error:
        parseschedule(soon)
    assert error.value.code == "SCHEDULEINVALID"


def testschedulerequiresvalue() -> None:
    with pytest.raises(ComponentError) as error:
        dialogplan(PublishPlan(mode="schedule"))
    assert error.value.code == "SCHEDULEINVALID"


def testvisibilityvalidation() -> None:
    with pytest.raises(ComponentError) as error:
        PublishPlan(visibility="everyone")
    assert error.value.code == "VISIBILITYNOTFOUND"


def testmodevalidation() -> None:
    with pytest.raises(ValueError):
        PublishPlan(mode="now")


def testuploadimagesreadsrecords() -> None:
    publisher = NaverBlogPublisher("myblog", page=makepage())
    publisher.openeditor()
    uploads, failed = publisher.uploadimages(document(), {"a.png": b"\x89PNG"})
    assert failed == []
    assert uploads["a.png"].url == "https://blogfiles.pstatic.net/a.png"


def testuploadimagesmissinglocalfile() -> None:
    publisher = NaverBlogPublisher("myblog", page=makepage())
    publisher.openeditor()
    uploads, failed = publisher.uploadimages(document(), {})
    assert uploads == {}
    assert failed and "찾을 수 없습니다" in failed[0]


def testrunpublishmode() -> None:
    page = makepage()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.ok is True
    assert result.mode == "publish"
    assert result.uploaded == 1
    assert result.tagsmissed == 1
    assert result.url.startswith("https://blog.naver.com/myblog/")
    script = page.scriptfor("window.nbBridge.runDialog(")
    assert script and '"tags": ["가"]' in script


def testpublishcarriestagdetailandwarnsaboutmissedtags() -> None:
    """빠진 태그가 있으면 결과(tagDetail)와 경고에 이름이 남아야 다음에 진단할 수 있다."""
    page = makepage()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.tagdetail["missed"] == ["가"]
    assert result.tagdetail["input"] is True
    assert result.todict()["tagDetail"]["missed"] == ["가"]
    assert any("태그 1개를 넣지 못했습니다" in warning and "가" in warning for warning in result.warnings)


def testrunblockswhenimagesmissing() -> None:
    publisher = NaverBlogPublisher("myblog", page=makepage())
    with pytest.raises(PublishBlocked):
        publisher.run(document(), PublishPlan(mode="publish"), images={})


def testruneditormodeallowsmissingimages() -> None:
    publisher = NaverBlogPublisher("myblog", page=makepage())
    result = publisher.run(document(), PublishPlan(mode="editor"), images={})
    assert result.ok is True
    assert result.failedimages


def testrundraftmode() -> None:
    page = makepage()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(document(), PublishPlan(mode="draft"), images={"a.png": b"\x89PNG"})
    assert result.mode == "draft"
    assert page.scripts("saveDraft")


def testrunschedulemode() -> None:
    page = makepage()
    publisher = NaverBlogPublisher("myblog", page=page)
    result = publisher.run(
        document(),
        PublishPlan(mode="schedule", scheduleat="2099-01-02 09:07"),
        images={"a.png": b"\x89PNG"},
    )
    assert result.mode == "schedule"
    script = page.scriptfor("window.nbBridge.runDialog(")
    assert script and '"date": "2099. 01. 02"' in script


def testnosessionraisesconfigured() -> None:
    publisher = NaverBlogPublisher("myblog", storagestate="/nonexistent/state.json")
    with pytest.raises(publish.NotConfigured) as error:
        publisher.start()
    assert error.value.code in ("SESSIONMISSING", "PLAYWRIGHTMISSING")


def testreconciletagsusespublishedpostastruth() -> None:
    """팝업의 칩이 아니라 글로 옮겨진 태그가 사실이다(2026-12-10 tagsMissed 10 오판)."""
    result = publish.PublishResult(ok=True, mode="publish", tagsmissed=0,
                                   publishedtags=["루브르 박물관 입장료", "파리뮤지엄패스 가격"])
    plan = PublishPlan(mode="publish", tags=["루브르 박물관 입장료", "파리 뮤지엄패스 가격",
                                             "오르세 미술관 입장료"])
    publish.reconciletags(result, plan)
    assert result.tagsmissed == 1
    assert any("오르세 미술관 입장료" in warning for warning in result.warnings)


def testreconciletagsflagspostwithouttags() -> None:
    result = publish.PublishResult(ok=True, mode="publish", publishedtags=[])
    publish.reconciletags(result, PublishPlan(mode="publish", tags=["가", "나"]))
    assert result.tagsmissed == 2
    assert any("붙지 않은 태그 2개" in warning for warning in result.warnings)


def testreconciletagsreportstagsthatwerenotplanned() -> None:
    result = publish.PublishResult(ok=True, mode="publish", publishedtags=["가", "지난태그"])
    publish.reconciletags(result, PublishPlan(mode="publish", tags=["가"]))
    assert result.tagsmissed == 0
    assert any("지난태그" in warning for warning in result.warnings)


def testpublishedtagsreadfromrssnottheposthtml() -> None:
    """글 HTML 의 tagNames 는 태그가 있어도 비어 있었다(2026-12-10 실측) — RSS 를 읽는다."""
    publisher = NaverBlogPublisher("myblog", page=makepage())
    feed = (
        "<rss><channel>"
        "<item><guid>https://blog.naver.com/myblog/224511154952</guid>"
        "<tag><![CDATA[가,나 다]]></tag></item>"
        "<item><guid>https://blog.naver.com/myblog/224511154953</guid><tag><![CDATA[]]></tag></item>"
        "</channel></rss>"
    )
    publisher.rss = lambda: feed  # type: ignore[method-assign]
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.publishedtags("https://blog.naver.com/myblog/224511154952") == ["가", "나 다"]
    assert publisher.publishedtags("https://blog.naver.com/PostView.naver?blogId=myblog&logNo=224511154953") == []
    assert publisher.publishedtags("https://blog.naver.com/myblog/224511154999") is None
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.publishedtags("https://blog.naver.com/myblog/224511154999", tries=1) is None


def testlognofromposturl() -> None:
    assert publish.postno("https://blog.naver.com/deongdion/224511154952") == "224511154952"
    assert publish.postno("https://blog.naver.com/PostView.naver?blogId=x&logNo=224511154952") == "224511154952"
    assert publish.postno("https://blog.naver.com/x/postwrite") == ""
