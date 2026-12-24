"""PC 에이전트 클라이언트 — 토큰·경로·응답 처리(네트워크 없이)."""

from __future__ import annotations

import io
import json

import pytest

from components.pc import rpc as pcrpc


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def connect(monkeypatch: pytest.MonkeyPatch, payload: dict | bytes, recorded: list) -> pcrpc.Agent:
    def opener(request, timeout=None):
        recorded.append(request)
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return FakeResponse(body)

    monkeypatch.setattr(pcrpc.urllib.request, "urlopen", opener)
    return pcrpc.Agent(token="testtoken", timeout=5)


def testrequired(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(pcrpc.ENV, raising=False)
    with pytest.raises(pcrpc.Error):
        pcrpc.Agent()


def testinformation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pcrpc.ENV, "envtoken")
    agent = pcrpc.Agent()
    assert agent.token == "envtoken"
    assert "envtoken" not in repr(agent)


def testjson(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = connect(monkeypatch, {"ok": True, "entries": [1]}, recorded)
    result = agent.files("blogauto", depth=2)
    assert result == [1]
    request = recorded[0]
    assert request.full_url.startswith("https://pc.rockp.in/fs/list")
    assert request.get_header("Authorization") == "Bearer testtoken"
    assert json.loads(request.data.decode())["depth"] == 2
    assert "Chrome" in request.get_header("User-agent")


def testcontact(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = connect(monkeypatch, "\ufeff{\"ok\": true}".encode("utf-8"), recorded)
    assert agent.text("blogauto/x.json") == '{"ok": true}'
    assert "/fs/download" in recorded[0].full_url


def testbusiness(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = connect(monkeypatch, {"exitcode": 0, "stdout": "hi"}, recorded)
    agent.python("print('hi')", cwd="C:\\x", env={"A": "1"})
    payload = json.loads(recorded[0].data.decode())
    assert "print('hi')" in payload["script"]
    assert payload["language"] == "python"
    assert payload["env"] == {"A": "1"}


def testraise(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error

    def boom(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"error code: 1010"))

    monkeypatch.setattr(pcrpc.urllib.request, "urlopen", boom)
    agent = pcrpc.Agent(token="t")
    with pytest.raises(pcrpc.Error) as error:
        agent.health()
    assert "403" in str(error.value)
