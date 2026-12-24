"""Blog 공개 API — blog_id 자동 감지·캐시, me/categories, preview/payload, publish/post."""

from __future__ import annotations

import json
import time

import pytest

from components import Blog, fill, session
from components import blog as blog_module
from components.content.publishform import DEFAULT_FONT
from components.publish import PublishResult
from components.session import meta as meta_mod
from components.session import store as store_mod


def _save_session(path, aut: str = "secret-aut", ses: str = "secret-ses") -> None:
    session.save(f"NID_AUT={aut}; NID_SES={ses}", path)


def _doc(text: str = "본문") -> dict:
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

    def __init__(self, *, logged_in: bool = True, blog_id: str | None = "myblog", nick_name: str | None = "나"):
        self.calls = 0
        self.logged_in = logged_in
        self.blog_id = blog_id
        self.nick_name = nick_name

    def __call__(self, state=None, **kwargs):
        self.calls += 1
        return {
            "logged_in": self.logged_in,
            "blog_id": self.blog_id if self.logged_in else None,
            "nick_name": self.nick_name if self.logged_in else None,
            "http_status": 200,
            **({} if self.logged_in else {"reason": "로그인이 만료됐습니다"}),
        }


# ---------------------------------------------------------------------------
# blog_id — 우선순위 · 자동 감지 · 캐시
# ---------------------------------------------------------------------------


def test_explicit_blog_id_wins_and_does_not_touch_session(tmp_path, monkeypatch) -> None:
    checker = Checker()
    monkeypatch.setattr(blog_module, "check_session", checker)
    blog = Blog(session_file=tmp_path / "missing.json", blog_id="explicit")
    assert blog.blog_id == "explicit"
    assert checker.calls == 0
    assert not (tmp_path / "missing.meta.json").exists()


def test_blog_id_auto_detects_from_session_and_caches(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    checker = Checker()
    monkeypatch.setattr(blog_module, "check_session", checker)

    blog = Blog(path)
    assert blog.blog_id == "myblog"
    assert checker.calls == 1
    meta_file = tmp_path / "state.meta.json"
    assert meta_file.exists()
    text = meta_file.read_text(encoding="utf-8")
    assert "secret-aut" not in text and "secret-ses" not in text
    assert json.loads(text)["blog_id"] == "myblog"
    assert json.loads(text)["nick_name"] == "나"

    # 캐시 적중 — 두 번째 인스턴스는 HTTP 확인 없이 같은 아이디
    again = Blog(path)
    assert again.blog_id == "myblog"
    assert checker.calls == 1


def test_blog_id_cache_invalidated_by_session_save_and_clear(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    checker = Checker()
    monkeypatch.setattr(blog_module, "check_session", checker)
    blog = Blog(path)
    assert blog.blog_id == "myblog"
    assert checker.calls == 1

    # 세션 재저장 → 캐시 삭제 → 다음 조회는 다시 확인
    session.save("NID_AUT=new-a; NID_SES=new-b", path)
    assert not (tmp_path / "state.meta.json").exists()
    checker.blog_id = "otherblog"
    assert Blog(path).blog_id == "otherblog"
    assert checker.calls == 2

    # 세션 삭제 → 캐시도 사라지고 SESSION_MISSING
    session.clear(path)
    assert not (tmp_path / "state.meta.json").exists()
    with pytest.raises(session.SessionError) as error:
        Blog(path).blog_id
    assert error.value.code == "SESSION_MISSING"


def test_blog_id_cache_tied_to_cookies_even_without_explicit_clear(tmp_path) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    state = session.SessionStore(path).load()
    meta_mod.write_meta(path, state["cookies"], "myblog")
    # 쿠키가 바뀐 세션이면(외부에서 파일 교체) 지문이 달라 캐시를 버린다
    other = store_mod.storage_state_from_cookies(
        [store_mod._cookie("NID_AUT", "x"), store_mod._cookie("NID_SES", "y")]
    )
    path.write_text(json.dumps(other), encoding="utf-8")
    assert meta_mod.read_meta(path, other["cookies"]) is None


def test_blog_id_missing_without_session_or_explicit(tmp_path) -> None:
    blog = Blog(tmp_path / "missing.json")
    with pytest.raises(session.SessionError) as error:
        blog.blog_id
    assert error.value.code == "SESSION_MISSING"
    with pytest.raises(session.SessionError) as error:
        blog.categories()
    assert error.value.code == "SESSION_MISSING"


def test_blog_id_expired_cookies_raise_session_expired(tmp_path) -> None:
    path = tmp_path / "state.json"
    state = store_mod.storage_state_from_cookies(
        [store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b", expires=time.time() - 60)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.SessionError) as error:
        Blog(path).blog_id
    assert error.value.code == "SESSION_EXPIRED"


def test_blog_id_logged_out_raises_session_expired(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    monkeypatch.setattr(blog_module, "check_session", Checker(logged_in=False))
    with pytest.raises(session.SessionError) as error:
        Blog(path).blog_id
    assert error.value.code == "SESSION_EXPIRED"


def test_blog_id_logged_in_without_blog_id_is_blog_id_missing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    monkeypatch.setattr(blog_module, "check_session", Checker(blog_id=None))
    with pytest.raises(blog_module.ComponentError) as error:
        Blog(path).blog_id
    assert error.value.code == "BLOG_ID_MISSING"


def test_blog_uses_nb_session_file_env(tmp_path, monkeypatch) -> None:
    path = tmp_path / "env-state.json"
    monkeypatch.setenv("NB_SESSION_FILE", str(path))
    assert Blog().session_path == path
    assert Blog(tmp_path / "explicit.json").session_path == tmp_path / "explicit.json"


# ---------------------------------------------------------------------------
# me · categories
# ---------------------------------------------------------------------------


def test_me_local(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    checker = Checker()
    monkeypatch.setattr(blog_module, "check_session", checker)
    me = Blog(path).me()
    assert me["logged_in"] is True and me["blog_id"] == "myblog" and me["nick_name"] == "나"
    assert me["via"] == "local" and me["http_status"] == 200
    assert "secret-aut" not in json.dumps(me)
    assert meta_mod.read_meta(path)["blog_id"] == "myblog"


def test_me_local_errors(tmp_path, monkeypatch) -> None:
    with pytest.raises(session.SessionError) as missing:
        Blog(tmp_path / "none.json").me()
    assert missing.value.code == "SESSION_MISSING"

    path = tmp_path / "state.json"
    _save_session(path)
    monkeypatch.setattr(blog_module, "check_session", Checker(logged_in=False))
    with pytest.raises(session.SessionError) as expired:
        Blog(path).me()
    assert expired.value.code == "SESSION_EXPIRED"


def test_me_via_pc(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_status(token=None, **kwargs):
        calls.append({"token": token, **kwargs})
        return {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "sessionFile": "C:\\blogauto\\storage_state.json",
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        }

    from components.pc import publish as pc_publish

    monkeypatch.setattr(pc_publish, "session_status_on_pc", fake_status)
    blog = Blog(via_pc=True, pc_url="https://pc.example/", pc_token="tok")
    me = blog.me()
    assert me["logged_in"] is True and me["blog_id"] == "pcblog" and me["nick_name"] == "피시"
    assert me["via"] == "pc"
    assert calls[0]["token"] == "tok" and calls[0]["base_url"] == "https://pc.example"

    monkeypatch.setattr(pc_publish, "session_status_on_pc", lambda *a, **k: {"ok": True, "found": False})
    with pytest.raises(session.SessionError) as missing:
        Blog(via_pc=True).me()
    assert missing.value.code == "SESSION_MISSING"

    monkeypatch.setattr(
        pc_publish,
        "session_status_on_pc",
        lambda *a, **k: {"ok": True, "found": True, "hasLogin": True, "checked": {"loggedIn": False}},
    )
    with pytest.raises(session.SessionError) as expired:
        Blog(via_pc=True).me()
    assert expired.value.code == "SESSION_EXPIRED"


def test_blog_id_via_pc_auto_detect(monkeypatch) -> None:
    from components.pc import publish as pc_publish

    monkeypatch.setattr(
        pc_publish,
        "session_status_on_pc",
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        },
    )
    assert Blog(via_pc=True, pc_token="t").blog_id == "pcblog"

    monkeypatch.setattr(
        pc_publish,
        "session_status_on_pc",
        lambda *a, **k: {"ok": True, "found": True, "hasLogin": True, "checked": {"loggedIn": True, "blogId": None}},
    )
    with pytest.raises(blog_module.ComponentError) as error:
        Blog(via_pc=True, pc_token="t").blog_id
    assert error.value.code == "BLOG_ID_MISSING"


def test_categories(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    monkeypatch.setattr(blog_module, "check_session", Checker())
    captured: dict = {}

    def fake_fetch(blog_id, **kwargs):
        captured["blog_id"] = blog_id
        captured["kwargs"] = kwargs
        return {
            "blogId": blog_id,
            "count": 2,
            "flat": [
                {"no": "1", "name": "여행 준비", "depth": 0, "path": "여행 준비"},
                {"no": "24", "name": "출국 준비", "depth": 1, "path": "여행 준비 > 출국 준비"},
            ],
            "tree": [],
        }

    monkeypatch.setattr(blog_module.categories_mod, "fetch_categories", fake_fetch)
    categories = Blog(path).categories()
    assert [item["name"] for item in categories] == ["여행 준비", "출국 준비"]
    assert captured["blog_id"] == "myblog"
    assert captured["kwargs"]["storage_state"]["cookies"]

    # 명시 blog_id + 세션 없음 → 공개 조회(세션 없이)
    monkeypatch.setattr(blog_module.categories_mod, "fetch_categories",
                        lambda blog_id, **kw: (captured.update(public=kw), {"flat": [{"name": blog_id}]})[1])
    assert Blog(tmp_path / "none.json", blog_id="pub").categories() == [{"name": "pub"}]
    assert captured["public"]["storage_state"] is None


# ---------------------------------------------------------------------------
# preview · payload
# ---------------------------------------------------------------------------


def test_preview_returns_html_and_writes_file(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blog_id="myblog")
    document = fill("simple", {"title": "테스트 글", "texts": ["첫째 칸", "둘째 칸"]}).document
    html = blog.preview(document)
    assert html.startswith("<!doctype html>") and "테스트 글" in html and "첫째 칸" in html
    out = tmp_path / "preview.html"
    html2 = blog.preview({"document": document}, out)
    assert out.exists() and out.read_text(encoding="utf-8") == html2
    # 문서가 아니면 CONTENT_INVALID
    with pytest.raises(blog_module.ComponentError) as error:
        blog.preview({"nope": 1})
    assert error.value.code == "CONTENT_INVALID"


def test_payload_converts_document(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blog_id="myblog")
    document = _doc()
    result = blog.payload(document)
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    types = [component["@ctype"] for component in result["document"]["components"]]
    assert "documentTitle" in types
    assert "warnings" in result

    document_with_image = {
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
    converted = blog.payload(document_with_image, uploads=[upload], font=DEFAULT_FONT)
    assert any(component["@ctype"] == "image" for component in converted["document"]["components"])
    assert converted["warnings"]["noUpload"] == []


def test_payload_accepts_fill_result_and_upload_mapping() -> None:
    blog = Blog(blog_id="myblog")
    result = fill("simple", {"title": "제목", "texts": ["본문"]})
    payload = blog.payload(result)
    assert payload["document"]["components"][0]["@ctype"] == "documentTitle"
    with pytest.raises(blog_module.ComponentError) as error:
        blog.payload(result, uploads="nope")
    assert error.value.code == "CONTENT_INVALID"


# ---------------------------------------------------------------------------
# publish — dry run · 로컬 · PC
# ---------------------------------------------------------------------------


def test_publish_dry_run_auto_detects_blog_id(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    checker = Checker()
    monkeypatch.setattr(blog_module, "check_session", checker)
    blog = Blog(path)
    result = blog.publish(
        _doc(),
        mode="schedule",
        schedule="2099-01-02 09:07",
        category="여행",
        tags="가,나",
        visibility="public",
        dry_run=True,
    )
    assert result["ok"] is True and result["dry_run"] is True
    assert result["blog_id"] == "myblog" and result["via"] == "local"
    assert result["dialog"]["date"] == "2099. 01. 02"
    assert result["dialog"]["hour"] == "09" and result["dialog"]["minute"] == "00"
    assert result["dialog"]["tags"] == ["가", "나"]
    assert result["plan"]["category"] == "여행" and result["mode"] == "schedule"
    assert result["blocks"] and result["blocks"][0]["type"] == "documentTitle"
    assert result["images"] == 0


def test_publish_dry_run_with_explicit_blog_id_needs_no_session(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blog_id="explicit")
    result = blog.publish(_doc(), mode="editor", dry_run=True)
    assert result["ok"] is True and result["blog_id"] == "explicit"


def test_publish_dry_run_without_any_blog_source_raises_session_missing(tmp_path) -> None:
    with pytest.raises(session.SessionError) as error:
        Blog(tmp_path / "none.json").publish(_doc(), dry_run=True)
    assert error.value.code == "SESSION_MISSING"


def test_publish_validates_plan_errors(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blog_id="myblog")
    with pytest.raises(blog_module.ComponentError) as schedule:
        blog.publish(_doc(), mode="schedule", schedule="2020-01-01 09:00", dry_run=True)
    assert schedule.value.code == "SCHEDULE_INVALID"
    with pytest.raises(blog_module.ComponentError) as visibility:
        blog.publish(_doc(), mode="draft", visibility="everyone", dry_run=True)
    assert visibility.value.code == "VISIBILITY_NOT_FOUND"
    with pytest.raises(ValueError):
        blog.publish(_doc(), mode="now", dry_run=True)


def test_publish_local_calls_publish_document(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    captured: dict = {}

    def fake_publish(document, blog_id, plan, **kwargs):
        captured.update({"document": document, "blog_id": blog_id, "plan": plan, **kwargs})
        return PublishResult(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/123", uploaded=1)

    monkeypatch.setattr(blog_module, "publish_document", fake_publish)
    result = Blog(path, blog_id="myblog").publish(
        _doc(),
        mode="draft",
        category="여행",
        category_no="27",
        tags=["가", "나"],
        title="제목",
        dwell_seconds=5,
    )
    assert result["ok"] is True and result["via"] == "local" and result["blog_id"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/123"
    assert result["failedImages"] == [] and result["uploaded"] == 1
    assert captured["blog_id"] == "myblog"
    assert captured["plan"].mode == "draft" and captured["plan"].category == "여행"
    assert captured["plan"].category_no == "27" and captured["plan"].tags == ["가", "나"]
    assert captured["storage_state"]["cookies"]
    assert captured["title"] == "제목" and captured["dwell_seconds"] == 5
    assert captured["font"] == DEFAULT_FONT and captured["align"] == "left"


def test_publish_local_theme_sets_font_align(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    captured: dict = {}

    def fake_publish(document, blog_id, plan, **kwargs):
        captured.update(kwargs)
        captured["document"] = document
        return PublishResult(ok=True, mode=plan.mode)

    monkeypatch.setattr(blog_module, "publish_document", fake_publish)
    blog = Blog(path, blog_id="myblog")
    blog.publish(_doc(), mode="editor", theme="classic")
    assert captured["font"] == "nanumgothic"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumgothic"


def test_publish_local_session_preflight(tmp_path, monkeypatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(blog_module, "publish_document", lambda *a, **k: called.append(1))

    with pytest.raises(session.SessionError) as missing:
        Blog(tmp_path / "none.json", blog_id="myblog").publish(_doc(), mode="draft")
    assert missing.value.code == "SESSION_MISSING"

    path = tmp_path / "expired.json"
    state = store_mod.storage_state_from_cookies(
        [store_mod._cookie("NID_AUT", "a"), store_mod._cookie("NID_SES", "b", expires=time.time() - 10)]
    )
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(session.SessionError) as expired:
        Blog(path, blog_id="myblog").publish(_doc(), mode="draft")
    assert expired.value.code == "SESSION_EXPIRED"
    assert called == []


def test_publish_via_pc_passes_settings_and_plan(tmp_path, monkeypatch) -> None:
    from components.pc import publish as pc_publish

    captured: dict = {}

    def fake_make_agent(token=None, base_url=None, **kwargs):
        captured["agent"] = {"token": token, "base_url": base_url}
        return {"fake": "agent"}

    class FakePcPublish:
        def __init__(self, agent=None, **kwargs):
            captured["client"] = {"agent": agent, **kwargs}

        def ensure_receiver(self):
            captured["receiver"] = True

        def publish(self, document, images, **kwargs):
            captured["publish"] = {"document": document, "images": images, **kwargs}
            return {"ok": True, "mode": kwargs["mode"], "url": "https://blog.naver.com/myblog/9", "uploaded": 0}

    monkeypatch.setattr(pc_publish, "make_agent", fake_make_agent)
    monkeypatch.setattr(pc_publish, "PcPublish", FakePcPublish)

    blog = Blog(
        tmp_path / "state.json",
        blog_id="myblog",
        via_pc=True,
        pc_url="https://pc.example/",
        pc_token="tok",
        pc_channel="chrome",
        pc_headless=True,
    )
    result = blog.publish(_doc(), mode="draft", category="여행", tags=["가"], dwell_seconds=30)
    assert result["ok"] is True and result["via"] == "pc" and result["blog_id"] == "myblog"
    assert result["url"] == "https://blog.naver.com/myblog/9"
    assert captured["agent"] == {"token": "tok", "base_url": "https://pc.example"}
    assert captured["client"]["channel"] == "chrome" and captured["client"]["headless"] is True
    assert captured["receiver"] is True
    publish_call = captured["publish"]
    assert publish_call["blog_id"] == "myblog" and publish_call["mode"] == "draft"
    assert publish_call["plan"]["category"] == "여행" and publish_call["plan"]["tags"] == ["가"]
    assert publish_call["dwell_seconds"] == 30


def test_publish_via_pc_auto_detects_blog_id(monkeypatch) -> None:
    from components.pc import publish as pc_publish

    captured: dict = {}

    monkeypatch.setattr(
        pc_publish,
        "session_status_on_pc",
        lambda *a, **k: {
            "ok": True,
            "found": True,
            "hasLogin": True,
            "checked": {"loggedIn": True, "blogId": "pcblog", "nickName": "피시"},
        },
    )
    monkeypatch.setattr(pc_publish, "make_agent", lambda *a, **k: object())

    class FakePcPublish:
        def __init__(self, agent=None, **kwargs):
            pass

        def ensure_receiver(self):
            pass

        def publish(self, document, images, **kwargs):
            captured.update(kwargs)
            return {"ok": True, "mode": kwargs["mode"]}

    monkeypatch.setattr(pc_publish, "PcPublish", FakePcPublish)
    result = Blog(via_pc=True, pc_token="tok").publish(_doc(), mode="editor")
    assert result["ok"] is True and result["blog_id"] == "pcblog"
    assert captured["blog_id"] == "pcblog"


# ---------------------------------------------------------------------------
# post — fill + publish
# ---------------------------------------------------------------------------


def test_post_fills_and_publishes(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    captured: dict = {}

    def fake_publish(document, blog_id, plan, **kwargs):
        captured.update({"document": document, "blog_id": blog_id, "plan": plan, **kwargs})
        return PublishResult(ok=True, mode=plan.mode, url="https://blog.naver.com/myblog/77")

    monkeypatch.setattr(blog_module, "publish_document", fake_publish)
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "hashtags": ["태그"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    result = Blog(path, blog_id="myblog").post("simple", content, mode="draft", category="여행", tags="가,나")
    assert result["ok"] is True and result["complete"] is True
    assert result["unfilled"] == [] and result["fill_warnings"] == []
    assert result["components"] >= 3
    assert result["document"]["components"][0]["@ctype"] == "documentTitle"
    assert result["url"] == "https://blog.naver.com/myblog/77"
    assert captured["blog_id"] == "myblog" and captured["plan"].category == "여행"
    assert captured["plan"].tags == ["가", "나"]
    # 테마 기본값(nanumsquare)이 발행 폰트로 이어지고 문서에도 입혀진다
    assert captured["font"] == "nanumsquare"
    assert captured["document"]["components"][1]["value"][0]["nodes"][0]["style"]["fontFamily"] == "nanumsquare"


def test_post_dry_run_returns_document_without_publishing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    _save_session(path)
    called: list[int] = []
    monkeypatch.setattr(blog_module, "publish_document", lambda *a, **k: called.append(1))
    result = Blog(path, blog_id="myblog").post(
        "simple",
        {
            "title": "제목",
            "texts": ["하나", "둘"],
            "hashtags": ["태그"],
            "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
        },
        mode="draft",
        dry_run=True,
    )
    assert result["ok"] is True and result["dry_run"] is True
    assert result["complete"] is True and result["document"]["components"]
    assert result["blog_id"] == "myblog" and result["mode"] == "draft"
    assert called == []


def test_post_rejects_non_mapping_content(tmp_path) -> None:
    blog = Blog(tmp_path / "none.json", blog_id="myblog")
    with pytest.raises(blog_module.ComponentError) as error:
        blog.post("simple", ["not", "a", "mapping"], dry_run=True)
    assert error.value.code == "CONTENT_INVALID"
