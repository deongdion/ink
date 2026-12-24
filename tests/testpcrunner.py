"""PC 실행기 — 작업 JSON 해석·세션 주입(네트워크·브라우저 없이)."""

from __future__ import annotations

import json
import time

from components.pc import runner as pcrunner
from components.session import store as storemod


def testmoduleimports() -> None:
    # 2026-12-10: docstring 과 import 가 한 줄로 붙어 SyntaxError 였던 자리 — 다시 깨지지 않게
    assert callable(pcrunner.runjob)
    assert callable(pcrunner.opencontext)


def testwrapperdocumentisunwrapped() -> None:
    inner = {"components": [{"@ctype": "text"}]}
    document = pcrunner.asdocument({"version": "2.0.0", "theme": "default", "document": inner})
    assert document["components"] == inner["components"]


def testplaindocumentkeptasis() -> None:
    document = pcrunner.asdocument({"components": [{"@ctype": "oglink", "layout": "largeimage"}]})
    assert document["components"][0]["layout"] == "largeimage"


def testemptydocumentgetscomponents() -> None:
    assert pcrunner.asdocument(None) == {"components": []}
    assert pcrunner.asdocument({}) == {"components": []}


def writesession(path) -> None:
    store = storemod.SessionStore(path)
    store.save(
        storemod.storagestatefromcookies(
            [storemod.makecookie("NID_AUT", "secretaut"), storemod.makecookie("NID_SES", "secretses")]
        )
    )


def testsessionjobreportsmetawithoutvalues(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    writesession(path)
    monkeypatch.setattr(
        pcrunner,
        "checksession",
        lambda state, **kw: {"loggedin": True, "blogid": "myblog", "nickname": "나", "httpstatus": 200},
    )
    result = pcrunner.runjob({"mode": "session", "sessionfile": str(path)})
    assert result["ok"] is True
    assert result["found"] is True and result["hasLogin"] is True
    assert result["names"] == ["NID_AUT", "NID_SES"]
    assert result["expiresAt"] is None
    assert result["checked"]["loggedIn"] is True
    assert "secretaut" not in json.dumps(result) and "secretses" not in json.dumps(result)


def testsessionjobcachesblogidandskipssecondhttpcheck(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    writesession(path)
    calls: list[int] = []

    def fakecheck(state, **kw):
        calls.append(1)
        return {"loggedin": True, "blogid": "myblog", "nickname": "나", "httpstatus": 200}

    monkeypatch.setattr(pcrunner, "checksession", fakecheck)
    first = pcrunner.runjob({"mode": "session", "sessionfile": str(path)})
    assert first["checked"]["blogId"] == "myblog"
    assert len(calls) == 1
    second = pcrunner.runjob({"mode": "session", "sessionfile": str(path)})
    assert second["checked"]["blogId"] == "myblog"
    assert second["checked"].get("cached") is True
    assert len(calls) == 1
    metatext = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secretaut" not in metatext and "secretses" not in metatext


def testsessionjobcacheinvalidatedwhencookieschange(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    writesession(path)
    calls: list[int] = []

    def fakecheck(state, **kw):
        calls.append(1)
        return {"loggedin": True, "blogid": "myblog", "nickname": "나", "httpstatus": 200}

    monkeypatch.setattr(pcrunner, "checksession", fakecheck)
    pcrunner.runjob({"mode": "session", "sessionfile": str(path)})
    assert len(calls) == 1
    # 새 쿠키로 다시 저장 → 캐시는 무효라 다시 확인한다
    store = storemod.SessionStore(path)
    store.save(
        storemod.storagestatefromcookies(
            [storemod.makecookie("NID_AUT", "newaut"), storemod.makecookie("NID_SES", "newses")]
        )
    )
    assert not (tmp_path / "state.meta.json").exists()
    pcrunner.runjob({"mode": "session", "sessionfile": str(path)})
    assert len(calls) == 2


def testsessionjobmissingfileisnotfound(tmp_path) -> None:
    result = pcrunner.runjob({"mode": "session", "sessionfile": str(tmp_path / "none.json")})
    assert result["ok"] is True and result["found"] is False and result["hasLogin"] is False


def testeditorwithoutsessionfailsbeforebrowser(tmp_path, monkeypatch) -> None:
    def boom(*args, **kwargs):  # pragma: no cover - 불리면 안 된다
        raise AssertionError("opencontext 가 불리면 안 됩니다")

    monkeypatch.setattr(pcrunner, "opencontext", boom)
    result = pcrunner.runjob({"mode": "editor", "blogid": "myblog", "sessionfile": str(tmp_path / "none.json")})
    assert result["ok"] is False
    assert result["code"] == "SESSIONMISSING"
    assert result["stage"] == "session"


def testeditorwithexpiredsessionfailsfast(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    state = storemod.storagestatefromcookies(
        [
            storemod.makecookie("NID_AUT", "a"),
            storemod.makecookie("NID_SES", "b", expires=time.time() - 60),
        ]
    )
    # save 는 만료를 거절하므로 파일을 직접 써서 만료 상태를 만든다
    path.write_text(json.dumps(state), encoding="utf-8")

    def boom(*args, **kwargs):  # pragma: no cover
        raise AssertionError("opencontext 가 불리면 안 됩니다")

    monkeypatch.setattr(pcrunner, "opencontext", boom)
    result = pcrunner.runjob({"mode": "editor", "blogid": "myblog", "sessionfile": str(path)})
    assert result["ok"] is False and result["code"] == "SESSIONEXPIRED"


def testjobcookiesareacceptedandfiltered() -> None:
    job = {"cookies": [storemod.makecookie("NID_AUT", "a"), storemod.makecookie("NID_SES", "b")]}
    state = pcrunner.sessionstate(job)
    assert state is not None
    cookies = pcrunner.sessioncookies(job, state)
    assert [c["name"] for c in cookies] == ["NID_AUT", "NID_SES"]


def testmissingblogidiscoded(tmp_path) -> None:
    result = pcrunner.runjob({"mode": "editor", "sessionfile": str(tmp_path / "x.json")})
    assert result["ok"] is False and result["code"] == "BLOGIDMISSING"
