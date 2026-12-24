"""PC 실행기 — 작업 JSON 해석·세션 주입(네트워크·브라우저 없이)."""

from __future__ import annotations

import json
import time

from components.pc import runner as pcrunner
from components.session import store as store


def testimport() -> None:
    # 2026-12-10: docstring 과 import 가 한 줄로 붙어 SyntaxError 였던 자리 — 다시 깨지지 않게
    assert callable(pcrunner.run)
    assert callable(pcrunner.launch)


def testinformation() -> None:
    inner = {"components": [{"@ctype": "text"}]}
    document = pcrunner.unwrap({"version": "2.0.0", "theme": "default", "document": inner})
    assert document["components"] == inner["components"]


def testcontact() -> None:
    document = pcrunner.unwrap({"components": [{"@ctype": 'oglink', "layout": "largeimage"}]})
    assert document["components"][0]["layout"] == "largeimage"


def testcomponent() -> None:
    assert pcrunner.unwrap(None) == {"components": []}
    assert pcrunner.unwrap({}) == {"components": []}


def seed(path) -> None:
    vault = store.Store(path)
    vault.save(
        store.wrap(
            [store.cookie("NID_AUT", "secretaut"), store.cookie("NID_SES", "secretses")]
        )
    )


def testvalue(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    monkeypatch.setattr(
        pcrunner,
        'verify',
        lambda state, **kw: {"signed": True, "id": "myblog", "nick": "나", "status": 200},
    )
    result = pcrunner.run({"mode": "session", "session": str(path)})
    assert result["ok"] is True
    assert result["found"] is True and result["valid"] is True
    assert result["names"] == ["NID_AUT", "NID_SES"]
    assert result["expires"] is None
    assert result["checked"]["signed"] is True
    assert "secretaut" not in json.dumps(result) and "secretses" not in json.dumps(result)


def testcheck(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    calls: list[int] = []

    def checker(state, **kw):
        calls.append(1)
        return {"signed": True, "id": "myblog", "nick": "나", "status": 200}

    monkeypatch.setattr(pcrunner, 'verify', checker)
    first = pcrunner.run({"mode": "session", "session": str(path)})
    assert first["checked"]["blog"] == "myblog"
    assert len(calls) == 1
    second = pcrunner.run({"mode": "session", "session": str(path)})
    assert second["checked"]["blog"] == "myblog"
    assert second["checked"].get("cached") is True
    assert len(calls) == 1
    text = (tmp_path / "state.meta.json").read_text(encoding="utf-8")
    assert "secretaut" not in text and "secretses" not in text


def testbusiness(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    seed(path)
    calls: list[int] = []

    def checker(state, **kw):
        calls.append(1)
        return {"signed": True, "id": "myblog", "nick": "나", "status": 200}

    monkeypatch.setattr(pcrunner, 'verify', checker)
    pcrunner.run({"mode": "session", "session": str(path)})
    assert len(calls) == 1
    # 새 쿠키로 다시 저장 → 캐시는 무효라 다시 확인한다
    vault = store.Store(path)
    vault.save(
        store.wrap(
            [store.cookie("NID_AUT", "newaut"), store.cookie("NID_SES", "newses")]
        )
    )
    assert not (tmp_path / "state.meta.json").exists()
    pcrunner.run({"mode": "session", "session": str(path)})
    assert len(calls) == 2


def testonline(tmp_path) -> None:
    result = pcrunner.run({"mode": "session", "session": str(tmp_path / "none.json")})
    assert result["ok"] is True and result["found"] is False and result["valid"] is False


def testbrowser(tmp_path, monkeypatch) -> None:
    def boom(*args, **kwargs):  # pragma: no cover - 불리면 안 된다
        raise AssertionError("opencontext 가 불리면 안 됩니다")

    monkeypatch.setattr(pcrunner, 'launch', boom)
    result = pcrunner.run({"mode": "editor", "id": "myblog", "session": str(tmp_path / "none.json")})
    assert result["ok"] is False
    assert result["code"] == "missing"
    assert result["stage"] == "session"


def testfast(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    state = store.wrap(
        [
            store.cookie("NID_AUT", "a"),
            store.cookie("NID_SES", "b", expires=time.time() - 60),
        ]
    )
    # save 는 만료를 거절하므로 파일을 직접 써서 만료 상태를 만든다
    path.write_text(json.dumps(state), encoding="utf-8")

    def boom(*args, **kwargs):  # pragma: no cover
        raise AssertionError("opencontext 가 불리면 안 됩니다")

    monkeypatch.setattr(pcrunner, 'launch', boom)
    result = pcrunner.run({"mode": "editor", "id": "myblog", "session": str(path)})
    assert result["ok"] is False and result["code"] == "expired"


def testservices() -> None:
    job = {"cookies": [store.cookie("NID_AUT", "a"), store.cookie("NID_SES", "b")]}
    state = pcrunner.load(job)
    assert state is not None
    cookies = pcrunner.jar(job, state)
    assert [c["name"] for c in cookies] == ["NID_AUT", "NID_SES"]


def testsome(tmp_path) -> None:
    result = pcrunner.run({"mode": "editor", "session": str(tmp_path / "x.json")})
    assert result["ok"] is False and result["code"] == "unset"
