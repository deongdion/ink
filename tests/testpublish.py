from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from components.editor import jsbridge
from components import publish
from components.errors import Fault
from components.content.blocks import words
from components.publish import Publisher, Blocked, Plan, dialog, when

SEOUL = ZoneInfo("Asia/Seoul")


def document() -> dict:
    return {
        "components": [
            {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}]},
            words("SE-t", "본문"),
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }


def maker(records=None, broken=False):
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
        if "window.pen && window.pen.version" in script:
            return jsbridge.VERSION
        if "window.pen.probe()" in script:
            return {"ready": True, "stage": "editor"}
        if "window.pen.dismiss()" in script:
            return {"state": "none"}
        if "window.pen.upload(" in script:
            return records
        if "window.pen.fill(" in script:
            return {"total": 3, "skipped": 0}
        if "window.pen.dialog(" in script:
            page.url = "https://blog.naver.com/myblog/223999999999"
            return {"ok": True, "steps": ["open", "confirm"], "missed": 1,
                    "detail": {"input": True, "removed": 0, "kept": [], "added": [], "missed": ["가"]}}
        if "window.pen.draft(" in script:
            return {"ok": True}
        if "window.pen.step(" in script:
            return {"done": True}
        if "fetch(" in script:
            return {"isSuccess": True, "result": {"isLoggedIn": True, "domainIdOrUserId": "myblog"}}
        return None

    page.handler = handler
    return page


def testminute() -> None:
    plan = Plan(mode="schedule", at="2099-01-02 09:07", category="여행", tags=["#가", "나"])
    form = dialog(plan)
    assert form["date"] == "2099. 01. 02"
    assert form["hour"] == "09"
    assert form["minute"] == "00"
    assert form["tags"] == ["가", "나"]


def testrejected() -> None:
    soon = datetime.now(SEOUL) + timedelta(minutes=1)
    with pytest.raises(Fault) as error:
        when(soon)
    assert error.value.code == "schedule"


def testvalue() -> None:
    with pytest.raises(Fault) as error:
        dialog(Plan(mode="schedule"))
    assert error.value.code == "schedule"


def testvalidation() -> None:
    with pytest.raises(Fault) as error:
        Plan(visibility="everyone")
    assert error.value.code == "hidden"


def testmode() -> None:
    with pytest.raises(ValueError):
        Plan(mode="now")


def testrecord() -> None:
    publisher = Publisher("myblog", page=maker())
    publisher.open()
    uploads, failed = publisher.upload(document(), {"a.png": b"\x89PNG"})
    assert failed == []
    assert uploads["a.png"].url == "https://blogfiles.pstatic.net/a.png"


def testfile() -> None:
    publisher = Publisher("myblog", page=maker())
    publisher.open()
    uploads, failed = publisher.upload(document(), {})
    assert uploads == {}
    assert failed and "찾을 수 없습니다" in failed[0]


def testpublish() -> None:
    page = maker()
    publisher = Publisher("myblog", page=page)
    result = publisher.run(
        document(),
        Plan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.ok is True
    assert result.mode == "publish"
    assert result.uploaded == 1
    assert result.missed == 1
    assert result.url.startswith("https://blog.naver.com/myblog/")
    script = page.find("window.pen.dialog(")
    assert script and '"tags": ["가"]' in script


def testinformation() -> None:
    """빠진 태그가 있으면 결과(tagDetail)와 경고에 이름이 남아야 다음에 진단할 수 있다."""
    page = maker()
    publisher = Publisher("myblog", page=page)
    result = publisher.run(
        document(),
        Plan(mode="publish", tags=["가"]),
        images={"a.png": b"\x89PNG"},
    )
    assert result.detail["missed"] == ["가"]
    assert result.detail["input"] is True
    assert result.dump()["detail"]["missed"] == ["가"]
    assert any("태그 1개를 넣지 못했습니다" in warning and "가" in warning for warning in result.warnings)


def testmissing() -> None:
    publisher = Publisher("myblog", page=maker())
    with pytest.raises(Blocked):
        publisher.run(document(), Plan(mode="publish"), images={})


def testimage() -> None:
    publisher = Publisher("myblog", page=maker())
    result = publisher.run(document(), Plan(mode="editor"), images={})
    assert result.ok is True
    assert result.failed


def testdraft() -> None:
    page = maker()
    publisher = Publisher("myblog", page=page)
    result = publisher.run(document(), Plan(mode="draft"), images={"a.png": b"\x89PNG"})
    assert result.mode == "draft"
    assert page.scripts("window.pen.draft(")


def testschedule() -> None:
    page = maker()
    publisher = Publisher("myblog", page=page)
    result = publisher.run(
        document(),
        Plan(mode="schedule", at="2099-01-02 09:07"),
        images={"a.png": b"\x89PNG"},
    )
    assert result.mode == "schedule"
    script = page.find("window.pen.dialog(")
    assert script and '"date": "2099. 01. 02"' in script


def testcontact() -> None:
    publisher = Publisher("myblog", state="/nonexistent/state.json")
    with pytest.raises(publish.Missing) as error:
        publisher.start()
    assert error.value.code in ("missing", "uninstalled")


def testbusiness() -> None:
    """팝업의 칩이 아니라 글로 옮겨진 태그가 사실이다(2026-12-10 tagsMissed 10 오판)."""
    result = publish.Result(ok=True, mode="publish", missed=0,
                                   published=["루브르 박물관 입장료", "파리뮤지엄패스 가격"])
    plan = Plan(mode="publish", tags=["루브르 박물관 입장료", "파리 뮤지엄패스 가격",
                                             "오르세 미술관 입장료"])
    publish.tags(result, plan)
    assert result.missed == 1
    assert any("오르세 미술관 입장료" in warning for warning in result.warnings)


def testonline() -> None:
    result = publish.Result(ok=True, mode="publish", published=[])
    publish.tags(result, Plan(mode="publish", tags=["가", "나"]))
    assert result.missed == 2
    assert any("붙지 않은 태그 2개" in warning for warning in result.warnings)


def testservices() -> None:
    result = publish.Result(ok=True, mode="publish", published=["가", "지난태그"])
    publish.tags(result, Plan(mode="publish", tags=["가"]))
    assert result.missed == 0
    assert any("지난태그" in warning for warning in result.warnings)


def testhtml() -> None:
    """글 HTML 의 tagNames 는 태그가 있어도 비어 있었다(2026-12-10 실측) — RSS 를 읽는다."""
    publisher = Publisher("myblog", page=maker())
    feed = (
        "<rss><channel>"
        "<item><guid>https://blog.naver.com/myblog/224511154952</guid>"
        "<tag><![CDATA[가,나 다]]></tag></item>"
        "<item><guid>https://blog.naver.com/myblog/224511154953</guid><tag><![CDATA[]]></tag></item>"
        "</channel></rss>"
    )
    publisher.rss = lambda: feed  # type: ignore[method-assign]
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.published("https://blog.naver.com/myblog/224511154952") == ["가", "나 다"]
    assert publisher.published("https://blog.naver.com/PostView.naver?blogId=myblog&logNo=224511154953") == []
    assert publisher.published("https://blog.naver.com/myblog/224511154999") is None
    publisher.page.wait = lambda seconds: None  # type: ignore[attr-defined]
    assert publisher.published("https://blog.naver.com/myblog/224511154999", tries=1) is None


def testsome() -> None:
    assert publish.log("https://blog.naver.com/deongdion/224511154952") == "224511154952"
    assert publish.log("https://blog.naver.com/PostView.naver?blogId=x&logNo=224511154952") == "224511154952"
    assert publish.log("https://blog.naver.com/x/postwrite") == ""
