"""Blog 공개 API — blogid 자동 감지·캐시, me/categories, preview/payload, publish/post."""

from __future__ import annotations

import json
import time

import pytest

from components import Blog, fill, session
from components import blog as unit
from components.content.publishform import FONT
from components.publish import Result
from components.session import meta as meta
from components.session import store as store


def seed(path, aut: str = "secretaut", ses: str = "secretses") -> None:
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

    def __init__(self, *, signed: bool = True, id: str | None = "myblog", nickname: str | None = "나"):
        self.calls = 0
        self.signed = signed
        self.id = id
        self.nickname = nickname

    def __call__(self, state=None, **kwargs):
        self.calls += 1
        return {
            "signed": self.signed,
            "id": self.id if self.signed else None,
            "nick": self.nickname if self.signed else None,
            "status": 200,
            **({} if self.signed else {"reason": "로그인이 만료됐습니다"}),
        }


# ---------------------------------------------------------------------------
# blogid — 우선순위 · 자동 감지 · 캐시
# ---------------------------------------------------------------------------


def testsession(tmp_path, monkeypatch) -> None:
    checker = Checker()
    monkeypatch.setattr(unit, 'verify', checker)
    blog = Blog(session=tmp_path / "missing.json", id="explicit")
    assert blog.id == "explicit"
    assert checker.calls == 0
    assert not (tmp_path / "missing.meta.json").exists()


def testcache(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    checker = Checker()
    monkeypatch.setattr(unit, 'verify', checker)

    blog = Blog(path)
    assert blog.id == "myblog"
    assert checker.calls == 1
    sidecar = tmp_path / "state.meta.json"
    assert sidecar.exists()
    text = sidecar.read_text(encoding="utf-8")
    assert "secretaut" not in text and "secretses" not in text
    assert json.loads(text)["id"] == "myblog"
    assert json.loads(text)["nick"] == "나"

    # 캐시 적중 — 두 번째 인스턴스는 HTTP 확인 없이 같은 아이디
    again = Blog(path)
    assert again.id == "myblog"
    assert checker.calls == 1


def testinformation(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    checker = Checker()
    monkeypatch.setattr(unit, 'verify', checker)
    blog = Blog(path)
    assert blog.id == "myblog"
    assert checker.calls == 1

    # 세션 재저장 → 캐시 삭제 → 다음 조회는 다시 확인
    session.save("NID_AUT=new-a; NID_SES=new-b", path)
    assert not (tmp_path / "state.meta.json").exists()
    checker.id = "otherblog"
    assert Blog(path).id == "otherblog"
    assert checker.calls == 2

    # 세션 삭제 → 캐시도 사라지고 MISSING
    session.clear(path)
    assert not (tmp_path / "state.meta.json").exists()
    with pytest.raises(session.Error) as error:
        Blog(path).id
    assert error.value.code == "missing"


def testcontact(tmp_path) -> None:
    path = tmp_path / "state.json"
    seed(path)
    state = session.Store(path).load()
    meta.write(path, state["cookies"], "myblog")
    # 쿠키가 바뀐 세션이면(외부에서 파일 교체) 지문이 달라 캐시를 버린다
    other = store.wrap(
        [store.cookie("NID_AUT", "x"), store.cookie("NID_SES", "y")]
    )
    path.write_text(json.dumps(other), encoding="utf-8")
    assert meta.read(path, other["cookies"]) is None


def testbusiness(tmp_path) -> None:
    blog = Blog(tmp_path / "missing.json")
    with pytest.raises(session.Error) as error:
        blog.id
    assert error.value.code == "missing"
    with pytest.raises(session.Error) as error:
        blog.categories()
    assert error.value.code == "missing"


def testexpired(tmp_path) -> None:
    path = tmp_path / "state.json"
    state = store.wrap(
        [store.cookie("NID_AUT", "a"), store.cookie("NID_SES", "b", expires=time.time() - 60)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.Error) as error:
        Blog(path).id
    assert error.value.code == "expired"


def testraise(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    monkeypatch.setattr(unit, 'verify', Checker(signed=False))
    with pytest.raises(session.Error) as error:
        Blog(path).id
    assert error.value.code == "expired"


def testonline(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    monkeypatch.setattr(unit, 'verify', Checker(id=None))
    with pytest.raises(unit.Fault) as error:
        Blog(path).id
    assert error.value.code == "unset"


def testservices(tmp_path, monkeypatch) -> None:
    path = tmp_path / "envstate.json"
    monkeypatch.setenv("NB_SESSION_FILE", str(path))
    assert Blog().path == path
    assert Blog(tmp_path / "explicit.json").path == tmp_path / "explicit.json"


# ---------------------------------------------------------------------------
# me · categories
# ---------------------------------------------------------------------------


def testsome(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    checker = Checker()
    monkeypatch.setattr(unit, 'verify', checker)
    me = Blog(path).me()
    assert me["signed"] is True and me["id"] == "myblog" and me["nick"] == "나"
    assert me["via"] == "local" and me["status"] == 200
    assert "secretaut" not in json.dumps(me)
    assert meta.read(path)["id"] == "myblog"


def testclick(tmp_path, monkeypatch) -> None:
    with pytest.raises(session.Error) as missing:
        Blog(tmp_path / "none.json").me()
    assert missing.value.code == "missing"

    path = tmp_path / "state.json"
    seed(path)
    monkeypatch.setattr(unit, 'verify', Checker(signed=False))
    with pytest.raises(session.Error) as expired:
        Blog(path).me()
    assert expired.value.code == "expired"


def testservice(monkeypatch) -> None:
    calls: list[dict] = []

    def probe(token=None, **kwargs):
        calls.append({"token": token, **kwargs})
        return {
            "ok": True,
            "found": True,
            "valid": True,
            "session": "C:\\blogauto\\state.json",
            "checked": {"signed": True, "blog": "pcblog", "nick": "피시"},
        }

    from components.pc import publish as pcpublish

    monkeypatch.setattr(pcpublish, 'status', probe)
    blog = Blog(pc=True, url="https://pc.example/", token="tok")
    me = blog.me()
    assert me["signed"] is True and me["id"] == "pcblog" and me["nick"] == "피시"
    assert me["via"] == "pc"
    assert calls[0]["token"] == "tok" and calls[0]['url'] == "https://pc.example"

    monkeypatch.setattr(pcpublish, 'status', lambda *a, **k: {"ok": True, "found": False})
    with pytest.raises(session.Error) as missing:
        Blog(pc=True).me()
    assert missing.value.code == "missing"

    monkeypatch.setattr(
        pcpublish,
        'status',
        lambda *a, **k: {"ok": True, "found": True, "valid": True, "checked": {"signed": False}},
    )
    with pytest.raises(session.Error) as expired:
        Blog(pc=True).me()
    assert expired.value.code == "expired"


def testfind(monkeypatch) -> None:
    from components.pc import publish as pcpublish

    monkeypatch.setattr(
        pcpublish,
        'status',
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "valid": True,
            "checked": {"signed": True, "blog": "pcblog", "nick": "피시"},
        },
    )
    assert Blog(pc=True, token="t").id == "pcblog"

    monkeypatch.setattr(
        pcpublish,
        'status',
        lambda *a, **k: {"ok": True, "found": True, "valid": True, "checked": {"signed": True, "blog": None}},
    )
    with pytest.raises(unit.Fault) as error:
        Blog(pc=True, token="t").id
    assert error.value.code == "unset"


def testprice(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    monkeypatch.setattr(unit, 'verify', Checker())
    captured: dict = {}

    def stub(id, **kwargs):
        captured["id"] = id
        captured["kwargs"] = kwargs
        return {
            "blog": id,
            "count": 2,
            "flat": [
                {"no": "1", "name": "여행 준비", "depth": 0, "path": "여행 준비"},
                {"no": "24", "name": "출국 준비", "depth": 1, "path": "여행 준비 > 출국 준비"},
            ],
            "tree": [],
        }

    monkeypatch.setattr(unit.cats, 'fetch', stub)
    categories = Blog(path).categories()
    assert [item["name"] for item in categories] == ["여행 준비", "출국 준비"]
    assert captured["id"] == "myblog"
    assert captured["kwargs"]['state']["cookies"]

    # 명시 blogid + 세션 없음 → 공개 조회(세션 없이)
    monkeypatch.setattr(unit.cats, 'fetch',
                        lambda id, **kw: (captured.update(public=kw), {"flat": [{"name": id}]})[1])
    assert Blog(tmp_path / "none.json", id="pub").categories() == [{"name": "pub"}]
    assert captured["public"]['state'] is None


# ---------------------------------------------------------------------------
# preview · payload
# ---------------------------------------------------------------------------


def testfile(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", id="myblog")
    document = fill("simple", {"title": "테스트 글", "texts": ["첫째 칸", "둘째 칸"]}).document
    html = blog.preview(document)
    assert html.startswith("<!doctype html>") and "테스트 글" in html and "첫째 칸" in html
    out = tmp_path / "preview.html"
    html2 = blog.preview({"document": document}, out)
    assert out.exists() and out.read_text(encoding="utf-8") == html2
    # 문서가 아니면 CONTENT
    with pytest.raises(unit.Fault) as error:
        blog.preview({"nope": 1})
    assert error.value.code == "content"


def testdocument(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", id="myblog")
    document = doc()
    result = blog.payload(document)
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    types = [component["@ctype"] for component in result["document"]["components"]]
    assert "documentTitle" in types
    assert "warnings" in result

    illustrated = {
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
    converted = blog.payload(illustrated, uploads=[upload], font=FONT)
    assert any(component["@ctype"] == "image" for component in converted["document"]["components"])
    assert converted["warnings"]["missing"] == []


def testmapping() -> None:
    blog = Blog(id="myblog")
    result = fill("simple", {"title": "제목", "texts": ["본문"]})
    payload = blog.payload(result)
    assert payload["document"]["components"][0]["@ctype"] == "documentTitle"
    with pytest.raises(unit.Fault) as error:
        blog.payload(result, uploads="nope")
    assert error.value.code == "content"


# ---------------------------------------------------------------------------
# publish — dry run · 로컬 · PC
# ---------------------------------------------------------------------------


def testblogid(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    checker = Checker()
    monkeypatch.setattr(unit, 'verify', checker)
    blog = Blog(path)
    result = blog.publish(
        doc(),
        mode="schedule",
        schedule="2099-01-02 09:07",
        category="여행",
        tags="가,나",
        visibility="public",
        dry=True,
    )
    assert result["ok"] is True and result["dry"] is True
    assert result["id"] == "myblog" and result["via"] == "local"
    assert result["dialog"]["date"] == "2099. 01. 02"
    assert result["dialog"]["hour"] == "09" and result["dialog"]["minute"] == "00"
    assert result["dialog"]["tags"] == ["가", "나"]
    assert result["plan"]["category"] == "여행" and result["mode"] == "schedule"
    assert result["blocks"] and result["blocks"][0]["type"] == "documentTitle"
    assert result["images"] == 0


def testback(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", id="explicit")
    result = blog.publish(doc(), mode="editor", dry=True)
    assert result["ok"] is True and result["id"] == "explicit"


def testmissing(tmp_path) -> None:
    with pytest.raises(session.Error) as error:
        Blog(tmp_path / "none.json").publish(doc(), dry=True)
    assert error.value.code == "missing"


def testpeople(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", id="myblog")
    with pytest.raises(unit.Fault) as schedule:
        blog.publish(doc(), mode="schedule", schedule="2020-01-01 09:00", dry=True)
    assert schedule.value.code == "schedule"
    with pytest.raises(unit.Fault) as visibility:
        blog.publish(doc(), mode="draft", visibility="everyone", dry=True)
    assert visibility.value.code == "hidden"
    with pytest.raises(ValueError):
        blog.publish(doc(), mode="now", dry=True)


def testpublish(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    captured: dict = {}

    def launcher(document, id, plan, **kwargs):
        captured.update({"document": document, "id": id, "plan": plan, **kwargs})
        return Result(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/123", uploaded=1)

    monkeypatch.setattr(unit, 'run', launcher)
    result = Blog(path, id="myblog").publish(
        doc(),
        mode="draft",
        category="여행",
        number="27",
        tags=["가", "나"],
        title="제목",
        dwell=5,
    )
    assert result["ok"] is True and result["via"] == "local" and result["id"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/123"
    assert result["failed"] == [] and result["uploaded"] == 1
    assert captured["id"] == "myblog"
    assert captured["plan"].mode == "draft" and captured["plan"].category == "여행"
    assert captured["plan"].number == "27" and captured["plan"].tags == ["가", "나"]
    assert captured['state']["cookies"]
    assert captured["title"] == "제목" and captured["dwell"] == 5
    assert captured["font"] == FONT and captured["align"] == "left"


def testalign(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    captured: dict = {}

    def launcher(document, id, plan, **kwargs):
        captured.update(kwargs)
        captured["document"] = document
        return Result(ok=True, mode=plan.mode)

    monkeypatch.setattr(unit, 'run', launcher)
    blog = Blog(path, id="myblog")
    blog.publish(doc(), mode="editor", theme="classic")
    assert captured["font"] == "nanumgothic"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumgothic"


def testflight(tmp_path, monkeypatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(unit, 'run', lambda *a, **k: called.append(1))

    with pytest.raises(session.Error) as missing:
        Blog(tmp_path / "none.json", id="myblog").publish(doc(), mode="draft")
    assert missing.value.code == "missing"

    path = tmp_path / "expired.json"
    state = store.wrap(
        [store.cookie("NID_AUT", "a"), store.cookie("NID_SES", "b", expires=time.time() - 10)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.Error) as expired:
        Blog(path, id="myblog").publish(doc(), mode="draft")
    assert expired.value.code == "expired"
    assert called == []


def testemail(tmp_path, monkeypatch) -> None:
    from components.pc import publish as pcpublish

    captured: dict = {}

    def connector(token=None, url=None, **kwargs):
        captured["agent"] = {"token": token, 'url': url}
        return {"fake": "agent"}

    class FakeRemote:
        def __init__(self, agent=None, **kwargs):
            captured["client"] = {"agent": agent, **kwargs}

        def receiver(self):
            captured["receiver"] = True

        def publish(self, document, images, **kwargs):
            captured["publish"] = {"document": document, "images": images, **kwargs}
            return {"ok": True, "mode": kwargs["mode"], "url": "https://blog.naver.com/myblog/9", "uploaded": 0}

    monkeypatch.setattr(pcpublish, 'connect', connector)
    monkeypatch.setattr(pcpublish, 'Remote', FakeRemote)

    blog = Blog(
        tmp_path / "state.json",
        id="myblog",
        pc=True,
        url="https://pc.example/",
        token="tok",
        channel="chrome",
        headless=True,
    )
    result = blog.publish(doc(), mode="draft", category="여행", tags=["가"], dwell=30)
    assert result["ok"] is True and result["via"] == "pc" and result["id"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/9"
    assert captured["agent"] == {"token": "tok", 'url': "https://pc.example"}
    assert captured["client"]["channel"] == "chrome" and captured["client"]["headless"] is True
    assert captured["receiver"] is True
    call = captured["publish"]
    assert call["id"] == "myblog" and call["mode"] == "draft"
    assert call["plan"]["category"] == "여행" and call["plan"]["tags"] == ["가"]
    assert call["dwell"] == 30


def testhealth(monkeypatch) -> None:
    from components.pc import publish as pcpublish

    captured: dict = {}

    monkeypatch.setattr(
        pcpublish,
        'status',
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "valid": True,
            "checked": {"signed": True, "blog": "pcblog", "nick": "피시"},
        },
    )
    monkeypatch.setattr(pcpublish, 'connect', lambda *a, **k: object())

    class FakeRemote:
        def __init__(self, agent=None, **kwargs):
            pass

        def receiver(self):
            pass

        def publish(self, document, images, **kwargs):
            captured.update(kwargs)
            return {"ok": True, "mode": kwargs["mode"]}

    monkeypatch.setattr(pcpublish, 'Remote', FakeRemote)
    result = Blog(pc=True, token="tok").publish(doc(), mode="editor")
    assert result["ok"] is True and result["id"] == "pcblog"
    assert captured["id"] == "pcblog"


# ---------------------------------------------------------------------------
# post — fill + publish
# ---------------------------------------------------------------------------


def testnext(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    captured: dict = {}

    def launcher(document, id, plan, **kwargs):
        captured.update({"document": document, "id": id, "plan": plan, **kwargs})
        return Result(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/77")

    monkeypatch.setattr(unit, 'run', launcher)
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "hashtags": ["태그"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    result = Blog(path, id="myblog").post("simple", content, mode="draft", category="여행", tags="가,나")
    assert result["ok"] is True and result["complete"] is True
    assert result["unfilled"] == [] and result["notes"] == []
    assert result["components"] >= 3
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    assert result["url"] == "https://blog.naver.com/myblog/77"
    assert captured["id"] == "myblog" and captured["plan"].category == "여행"
    assert captured["plan"].tags == ["가", "나"]
    # 테마 기본값(nanumsquare)이 발행 폰트로 이어지고 문서에도 입혀진다
    assert captured["font"] == "nanumsquare"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumsquare"


def testpublishing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    called: list[int] = []
    monkeypatch.setattr(unit, 'run', lambda *a, **k: called.append(1))
    result = Blog(path, id="myblog").post(
        "simple",
        {
            "title": "제목",
            "texts": ["하나", "둘"],
            "hashtags": ["태그"],
            "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
        },
        mode="draft",
        dry=True,
    )
    assert result["ok"] is True and result["dry"] is True
    assert result["complete"] is True and result["document"]["components"]
    assert result["id"] == "myblog" and result["mode"] == "draft"
    assert called == []


def testcontent(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", id="myblog")
    with pytest.raises(unit.Fault) as error:
        blog.post("simple", ["not", "a", "mapping"], dry=True)
    assert error.value.code == "content"
