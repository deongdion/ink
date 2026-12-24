"""Blog 공개 API — blogid 자동 감지·캐시, me/categories, preview/payload, publish/post."""

from __future__ import annotations

import json
import time

import pytest

from components import Blog, fill, session
from components import blog as blogmodule
from components.content.publishform import DEFAULTFONT
from components.publish import PublishResult
from components.session import meta as metamod
from components.session import store as storemod


def savesession(path, aut: str = "secretaut", ses: str = "secretses") -> None:
    session.save(f"NID_AUT={aut}; NID_SES={ses}", path)


def doc(text: str = "본문") -> dict:
    return {
        "components": [
            {
                "@ctype": "documentTitle",
                "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}],
            },
            {
                "@ctype": "text",
                "value": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": text}]}],
            },
        ]
    }


class Checker:
    """Fake BlogUserInfo check — counts calls."""

    def __init__(self, *, loggedin: bool = True, blogid: str | None = "myblog", nickname: str | None = "나"):
        self.calls = 0
        self.loggedin = loggedin
        self.blogid = blogid
        self.nickname = nickname

    def __call__(self, state=None, **kwargs):
        self.calls += 1
        return {
            "loggedin": self.loggedin,
            "blogid": self.blogid if self.loggedin else None,
            "nickname": self.nickname if self.loggedin else None,
            "httpstatus": 200,
            **({} if self.loggedin else {"reason": "로그인이 만료됐습니다"}),
        }


# ---------------------------------------------------------------------------
# blogid — 우선순위 · 자동 감지 · 캐시
# ---------------------------------------------------------------------------


def testexplicitblogidwinsanddoesnottouchsession(tmp_path, monkeypatch) -> None:
    checker = Checker()
    monkeypatch.setattr(blogmodule, "checksession", checker)
    blog = Blog(sessionfile=tmp_path / "missing.json", blogid="explicit")
    assert blog.blogid == "explicit"
    assert checker.calls == 0
    assert not (tmp_path / "missing.meta.json").exists()


def testblogidautodetectsfromsessionandcaches(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    checker = Checker()
    monkeypatch.setattr(blogmodule, "checksession", checker)

    blog = Blog(path)
    assert blog.blogid == "myblog"
    assert checker.calls == 1
    metafile = tmp_path / "state.meta.json"
    assert metafile.exists()
    text = metafile.read_text(encoding="utf-8")
    assert "secretaut" not in text and "secretses" not in text
    assert json.loads(text)["blogid"] == "myblog"
    assert json.loads(text)["nickname"] == "나"

    # 캐시 적중 — 두 번째 인스턴스는 HTTP 확인 없이 같은 아이디
    again = Blog(path)
    assert again.blogid == "myblog"
    assert checker.calls == 1


def testblogidcacheinvalidatedbysessionsaveandclear(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    checker = Checker()
    monkeypatch.setattr(blogmodule, "checksession", checker)
    blog = Blog(path)
    assert blog.blogid == "myblog"
    assert checker.calls == 1

    # 세션 재저장 → 캐시 삭제 → 다음 조회는 다시 확인
    session.save("NID_AUT=new-a; NID_SES=new-b", path)
    assert not (tmp_path / "state.meta.json").exists()
    checker.blogid = "otherblog"
    assert Blog(path).blogid == "otherblog"
    assert checker.calls == 2

    # 세션 삭제 → 캐시도 사라지고 SESSIONMISSING
    session.clear(path)
    assert not (tmp_path / "state.meta.json").exists()
    with pytest.raises(session.SessionError) as error:
        Blog(path).blogid
    assert error.value.code == "SESSIONMISSING"


def testblogidcachetiedtocookiesevenwithoutexplicitclear(tmp_path) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    state = session.SessionStore(path).load()
    metamod.writemeta(path, state["cookies"], "myblog")
    # 쿠키가 바뀐 세션이면(외부에서 파일 교체) 지문이 달라 캐시를 버린다
    other = storemod.storagestatefromcookies(
        [storemod.makecookie("NID_AUT", "x"), storemod.makecookie("NID_SES", "y")]
    )
    path.write_text(json.dumps(other), encoding="utf-8")
    assert metamod.readmeta(path, other["cookies"]) is None


def testblogidmissingwithoutsessionorexplicit(tmp_path) -> None:
    blog = Blog(tmp_path / "missing.json")
    with pytest.raises(session.SessionError) as error:
        blog.blogid
    assert error.value.code == "SESSIONMISSING"
    with pytest.raises(session.SessionError) as error:
        blog.categories()
    assert error.value.code == "SESSIONMISSING"


def testblogidexpiredcookiesraisesessionexpired(tmp_path) -> None:
    path = tmp_path / "state.json"
    state = storemod.storagestatefromcookies(
        [storemod.makecookie("NID_AUT", "a"), storemod.makecookie("NID_SES", "b", expires=time.time() - 60)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.SessionError) as error:
        Blog(path).blogid
    assert error.value.code == "SESSIONEXPIRED"


def testblogidloggedoutraisessessionexpired(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    monkeypatch.setattr(blogmodule, "checksession", Checker(loggedin=False))
    with pytest.raises(session.SessionError) as error:
        Blog(path).blogid
    assert error.value.code == "SESSIONEXPIRED"


def testblogidloggedinwithoutblogidisblogidmissing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    monkeypatch.setattr(blogmodule, "checksession", Checker(blogid=None))
    with pytest.raises(blogmodule.ComponentError) as error:
        Blog(path).blogid
    assert error.value.code == "BLOGIDMISSING"


def testblogusesnbsessionfileenv(tmp_path, monkeypatch) -> None:
    path = tmp_path / "envstate.json"
    monkeypatch.setenv("NB_SESSION_FILE", str(path))
    assert Blog().sessionpath == path
    assert Blog(tmp_path / "explicit.json").sessionpath == tmp_path / "explicit.json"


# ---------------------------------------------------------------------------
# me · categories
# ---------------------------------------------------------------------------


def testmelocal(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    checker = Checker()
    monkeypatch.setattr(blogmodule, "checksession", checker)
    me = Blog(path).me()
    assert me["loggedin"] is True and me["blogid"] == "myblog" and me["nickname"] == "나"
    assert me["via"] == "local" and me["httpstatus"] == 200
    assert "secretaut" not in json.dumps(me)
    assert metamod.readmeta(path)["blogid"] == "myblog"


def testmelocalerrors(tmp_path, monkeypatch) -> None:
    with pytest.raises(session.SessionError) as missing:
        Blog(tmp_path / "none.json").me()
    assert missing.value.code == "SESSIONMISSING"

    path = tmp_path / "state.json"
    savesession(path)
    monkeypatch.setattr(blogmodule, "checksession", Checker(loggedin=False))
    with pytest.raises(session.SessionError) as expired:
        Blog(path).me()
    assert expired.value.code == "SESSIONEXPIRED"


def testmeviapc(monkeypatch) -> None:
    calls: list[dict] = []

    def fakestatus(token=None, **kwargs):
        calls.append({"token": token, **kwargs})
        return {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "sessionFile": "C:\\blogauto\\state.json",
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        }

    from components.pc import publish as pcpublish

    monkeypatch.setattr(pcpublish, "sessionstatusonpc", fakestatus)
    blog = Blog(viapc=True, pcurl="https://pc.example/", pctoken="tok")
    me = blog.me()
    assert me["loggedin"] is True and me["blogid"] == "pcblog" and me["nickname"] == "피시"
    assert me["via"] == "pc"
    assert calls[0]["token"] == "tok" and calls[0]["baseurl"] == "https://pc.example"

    monkeypatch.setattr(pcpublish, "sessionstatusonpc", lambda *a, **k: {"ok": True, "found": False})
    with pytest.raises(session.SessionError) as missing:
        Blog(viapc=True).me()
    assert missing.value.code == "SESSIONMISSING"

    monkeypatch.setattr(
        pcpublish,
        "sessionstatusonpc",
        lambda *a, **k: {"ok": True, "found": True, "hasLogin": True, "checked": {"loggedIn": False}},
    )
    with pytest.raises(session.SessionError) as expired:
        Blog(viapc=True).me()
    assert expired.value.code == "SESSIONEXPIRED"


def testblogidviapcautodetect(monkeypatch) -> None:
    from components.pc import publish as pcpublish

    monkeypatch.setattr(
        pcpublish,
        "sessionstatusonpc",
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        },
    )
    assert Blog(viapc=True, pctoken="t").blogid == "pcblog"

    monkeypatch.setattr(
        pcpublish,
        "sessionstatusonpc",
        lambda *a, **k: {"ok": True, "found": True, "hasLogin": True, "checked": {"loggedIn": True, "blogId": None}},
    )
    with pytest.raises(blogmodule.ComponentError) as error:
        Blog(viapc=True, pctoken="t").blogid
    assert error.value.code == "BLOGIDMISSING"


def testcategories(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    monkeypatch.setattr(blogmodule, "checksession", Checker())
    captured: dict = {}

    def fakefetch(blogid, **kwargs):
        captured["blogid"] = blogid
        captured["kwargs"] = kwargs
        return {
            "blogId": blogid,
            "count": 2,
            "flat": [
                {"no": "1", "name": "여행 준비", "depth": 0, "path": "여행 준비"},
                {"no": "24", "name": "출국 준비", "depth": 1, "path": "여행 준비 > 출국 준비"},
            ],
            "tree": [],
        }

    monkeypatch.setattr(blogmodule.categoriesmod, "fetchcategories", fakefetch)
    categories = Blog(path).categories()
    assert [item["name"] for item in categories] == ["여행 준비", "출국 준비"]
    assert captured["blogid"] == "myblog"
    assert captured["kwargs"]["storagestate"]["cookies"]

    # 명시 blogid + 세션 없음 → 공개 조회(세션 없이)
    monkeypatch.setattr(blogmodule.categoriesmod, "fetchcategories",
                        lambda blogid, **kw: (captured.update(public=kw), {"flat": [{"name": blogid}]})[1])
    assert Blog(tmp_path / "none.json", blogid="pub").categories() == [{"name": "pub"}]
    assert captured["public"]["storagestate"] is None


# ---------------------------------------------------------------------------
# preview · payload
# ---------------------------------------------------------------------------


def testpreviewreturnshtmlandwritesfile(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blogid="myblog")
    document = fill("simple", {"title": "테스트 글", "texts": ["첫째 칸", "둘째 칸"]}).document
    html = blog.preview(document)
    assert html.startswith("<!doctype html>") and "테스트 글" in html and "첫째 칸" in html
    out = tmp_path / "preview.html"
    html2 = blog.preview({"document": document}, out)
    assert out.exists() and out.read_text(encoding="utf-8") == html2
    # 문서가 아니면 CONTENTINVALID
    with pytest.raises(blogmodule.ComponentError) as error:
        blog.preview({"nope": 1})
    assert error.value.code == "CONTENTINVALID"


def testpayloadconvertsdocument(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blogid="myblog")
    document = doc()
    result = blog.payload(document)
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    types = [component["@ctype"] for component in result["document"]["components"]]
    assert "documentTitle" in types
    assert "warnings" in result

    documentwithimage = {
        "components": [
            {
                "@ctype": "documentTitle",
                "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}],
            },
            {"@ctype": "image", "id": "i1", "src": "a.png", "width": 100, "height": 100},
        ]
    }
    upload = {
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
    converted = blog.payload(documentwithimage, uploads=[upload], font=DEFAULTFONT)
    assert any(component["@ctype"] == "image" for component in converted["document"]["components"])
    assert converted["warnings"]["noUpload"] == []


def testpayloadacceptsfillresultanduploadmapping() -> None:
    blog = Blog(blogid="myblog")
    result = fill("simple", {"title": "제목", "texts": ["본문"]})
    payload = blog.payload(result)
    assert payload["document"]["components"][0]["@ctype"] == "documentTitle"
    with pytest.raises(blogmodule.ComponentError) as error:
        blog.payload(result, uploads="nope")
    assert error.value.code == "CONTENTINVALID"


# ---------------------------------------------------------------------------
# publish — dry run · 로컬 · PC
# ---------------------------------------------------------------------------


def testpublishdryrunautodetectsblogid(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    checker = Checker()
    monkeypatch.setattr(blogmodule, "checksession", checker)
    blog = Blog(path)
    result = blog.publish(
        doc(),
        mode="schedule",
        schedule="2099-01-02 09:07",
        category="여행",
        tags="가,나",
        visibility="public",
        dryrun=True,
    )
    assert result["ok"] is True and result["dryrun"] is True
    assert result["blogid"] == "myblog" and result["via"] == "local"
    assert result["dialog"]["date"] == "2099. 01. 02"
    assert result["dialog"]["hour"] == "09" and result["dialog"]["minute"] == "00"
    assert result["dialog"]["tags"] == ["가", "나"]
    assert result["plan"]["category"] == "여행" and result["mode"] == "schedule"
    assert result["blocks"] and result["blocks"][0]["type"] == "documentTitle"
    assert result["images"] == 0


def testpublishdryrunwithexplicitblogidneedsnosession(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blogid="explicit")
    result = blog.publish(doc(), mode="editor", dryrun=True)
    assert result["ok"] is True and result["blogid"] == "explicit"


def testpublishdryrunwithoutanyblogsourceraisessessionmissing(tmp_path) -> None:
    with pytest.raises(session.SessionError) as error:
        Blog(tmp_path / "none.json").publish(doc(), dryrun=True)
    assert error.value.code == "SESSIONMISSING"


def testpublishvalidatesplanerrors(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blogid="myblog")
    with pytest.raises(blogmodule.ComponentError) as schedule:
        blog.publish(doc(), mode="schedule", schedule="2020-01-01 09:00", dryrun=True)
    assert schedule.value.code == "SCHEDULEINVALID"
    with pytest.raises(blogmodule.ComponentError) as visibility:
        blog.publish(doc(), mode="draft", visibility="everyone", dryrun=True)
    assert visibility.value.code == "VISIBILITYNOTFOUND"
    with pytest.raises(ValueError):
        blog.publish(doc(), mode="now", dryrun=True)


def testpublishlocalcallspublishdocument(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    captured: dict = {}

    def fakepublish(document, blogid, plan, **kwargs):
        captured.update({"document": document, "blogid": blogid, "plan": plan, **kwargs})
        return PublishResult(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/123", uploaded=1)

    monkeypatch.setattr(blogmodule, "publishdocument", fakepublish)
    result = Blog(path, blogid="myblog").publish(
        doc(),
        mode="draft",
        category="여행",
        categoryno="27",
        tags=["가", "나"],
        title="제목",
        dwellseconds=5,
    )
    assert result["ok"] is True and result["via"] == "local" and result["blogid"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/123"
    assert result["failedImages"] == [] and result["uploaded"] == 1
    assert captured["blogid"] == "myblog"
    assert captured["plan"].mode == "draft" and captured["plan"].category == "여행"
    assert captured["plan"].categoryno == "27" and captured["plan"].tags == ["가", "나"]
    assert captured["storagestate"]["cookies"]
    assert captured["title"] == "제목" and captured["dwellseconds"] == 5
    assert captured["font"] == DEFAULTFONT and captured["align"] == "left"


def testpublishlocalthemesetsfontalign(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    captured: dict = {}

    def fakepublish(document, blogid, plan, **kwargs):
        captured.update(kwargs)
        captured["document"] = document
        return PublishResult(ok=True, mode=plan.mode)

    monkeypatch.setattr(blogmodule, "publishdocument", fakepublish)
    blog = Blog(path, blogid="myblog")
    blog.publish(doc(), mode="editor", theme="classic")
    assert captured["font"] == "nanumgothic"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumgothic"


def testpublishlocalsessionpreflight(tmp_path, monkeypatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(blogmodule, "publishdocument", lambda *a, **k: called.append(1))

    with pytest.raises(session.SessionError) as missing:
        Blog(tmp_path / "none.json", blogid="myblog").publish(doc(), mode="draft")
    assert missing.value.code == "SESSIONMISSING"

    path = tmp_path / "expired.json"
    state = storemod.storagestatefromcookies(
        [storemod.makecookie("NID_AUT", "a"), storemod.makecookie("NID_SES", "b", expires=time.time() - 10)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.SessionError) as expired:
        Blog(path, blogid="myblog").publish(doc(), mode="draft")
    assert expired.value.code == "SESSIONEXPIRED"
    assert called == []


def testpublishviapcpassessettingsandplan(tmp_path, monkeypatch) -> None:
    from components.pc import publish as pcpublish

    captured: dict = {}

    def fakemakeagent(token=None, baseurl=None, **kwargs):
        captured["agent"] = {"token": token, "baseurl": baseurl}
        return {"fake": "agent"}

    class FakePcPublish:
        def __init__(self, agent=None, **kwargs):
            captured["client"] = {"agent": agent, **kwargs}

        def ensurereceiver(self):
            captured["receiver"] = True

        def publish(self, document, images, **kwargs):
            captured["publish"] = {"document": document, "images": images, **kwargs}
            return {"ok": True, "mode": kwargs["mode"], "url": "https://blog.naver.com/myblog/9", "uploaded": 0}

    monkeypatch.setattr(pcpublish, "makeagent", fakemakeagent)
    monkeypatch.setattr(pcpublish, "PcPublish", FakePcPublish)

    blog = Blog(
        tmp_path / "state.json",
        blogid="myblog",
        viapc=True,
        pcurl="https://pc.example/",
        pctoken="tok",
        pcchannel="chrome",
        pcheadless=True,
    )
    result = blog.publish(doc(), mode="draft", category="여행", tags=["가"], dwellseconds=30)
    assert result["ok"] is True and result["via"] == "pc" and result["blogid"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/9"
    assert captured["agent"] == {"token": "tok", "baseurl": "https://pc.example"}
    assert captured["client"]["channel"] == "chrome" and captured["client"]["headless"] is True
    assert captured["receiver"] is True
    publishcall = captured["publish"]
    assert publishcall["blogid"] == "myblog" and publishcall["mode"] == "draft"
    assert publishcall["plan"]["category"] == "여행" and publishcall["plan"]["tags"] == ["가"]
    assert publishcall["dwellseconds"] == 30


def testpublishviapcautodetectsblogid(monkeypatch) -> None:
    from components.pc import publish as pcpublish

    captured: dict = {}

    monkeypatch.setattr(
        pcpublish,
        "sessionstatusonpc",
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        },
    )
    monkeypatch.setattr(pcpublish, "makeagent", lambda *a, **k: object())

    class FakePcPublish:
        def __init__(self, agent=None, **kwargs):
            pass

        def ensurereceiver(self):
            pass

        def publish(self, document, images, **kwargs):
            captured.update(kwargs)
            return {"ok": True, "mode": kwargs["mode"]}

    monkeypatch.setattr(pcpublish, "PcPublish", FakePcPublish)
    result = Blog(viapc=True, pctoken="tok").publish(doc(), mode="editor")
    assert result["ok"] is True and result["blogid"] == "pcblog"
    assert captured["blogid"] == "pcblog"


# ---------------------------------------------------------------------------
# post — fill + publish
# ---------------------------------------------------------------------------


def testpostfillsandpublishes(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    captured: dict = {}

    def fakepublish(document, blogid, plan, **kwargs):
        captured.update({"document": document, "blogid": blogid, "plan": plan, **kwargs})
        return PublishResult(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/77")

    monkeypatch.setattr(blogmodule, "publishdocument", fakepublish)
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "hashtags": ["태그"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    result = Blog(path, blogid="myblog").post("simple", content, mode="draft", category="여행", tags="가,나")
    assert result["ok"] is True and result["complete"] is True
    assert result["unfilled"] == [] and result["fillwarnings"] == []
    assert result["components"] >= 3
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    assert result["url"] == "https://blog.naver.com/myblog/77"
    assert captured["blogid"] == "myblog" and captured["plan"].category == "여행"
    assert captured["plan"].tags == ["가", "나"]
    # 테마 기본값(nanumsquare)이 발행 폰트로 이어지고 문서에도 입혀진다
    assert captured["font"] == "nanumsquare"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumsquare"


def testpostdryrunreturnsdocumentwithoutpublishing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    savesession(path)
    called: list[int] = []
    monkeypatch.setattr(blogmodule, "publishdocument", lambda *a, **k: called.append(1))
    result = Blog(path, blogid="myblog").post(
        "simple",
        {
            "title": "제목",
            "texts": ["하나", "둘"],
            "hashtags": ["태그"],
            "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
        },
        mode="draft",
        dryrun=True,
    )
    assert result["ok"] is True and result["dryrun"] is True
    assert result["complete"] is True and result["document"]["components"]
    assert result["blogid"] == "myblog" and result["mode"] == "draft"
    assert called == []


def testpostrejectsnonmappingcontent(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blogid="myblog")
    with pytest.raises(blogmodule.ComponentError) as error:
        blog.post("simple", ["not", "a", "mapping"], dryrun=True)
    assert error.value.code == "CONTENTINVALID"
