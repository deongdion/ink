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


def make_agent(monkeypatch: pytest.MonkeyPatch, payload: dict | bytes, recorded: list) -> pcrpc.PcAgent:
    def fake_urlopen(request, timeout=None):
        recorded.append(request)
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return FakeResponse(body)

    monkeypatch.setattr(pcrpc.urllib.request, "urlopen", fake_urlopen)
    return pcrpc.PcAgent(token="test-token", timeout=5)


def test_token_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(pcrpc.TOKEN_ENV, raising=False)
    with pytest.raises(pcrpc.PcAgentError):
        pcrpc.PcAgent()


def test_token_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pcrpc.TOKEN_ENV, "env-token")
    agent = pcrpc.PcAgent()
    assert agent.token == "env-token"
    assert "env-token" not in repr(agent)


def test_post_sends_auth_header_and_json(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = make_agent(monkeypatch, {"ok": True, "entries": [1]}, recorded)
    result = agent.list_dir("blogauto", depth=2)
    assert result == [1]
    request = recorded[0]
    assert request.full_url.startswith("https://pc.rockp.in/fs/list")
    assert request.get_header("Authorization") == "Bearer test-token"
    assert json.loads(request.data.decode())["depth"] == 2
    assert "Chrome" in request.get_header("User-agent")


def test_read_text_uses_download_not_numbered_read(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = make_agent(monkeypatch, "\ufeff{\"ok\": true}".encode("utf-8"), recorded)
    assert agent.read_text("blogauto/x.json") == '{"ok": true}'
    assert "/fs/download" in recorded[0].full_url


def test_exec_payload_carries_script_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list = []
    agent = make_agent(monkeypatch, {"exit_code": 0, "stdout": "hi"}, recorded)
    agent.run_python("print('hi')", cwd="C:\\x", env={"A": "1"})
    payload = json.loads(recorded[0].data.decode())
    assert "print('hi')" in payload["script"]
    assert payload["language"] == "python"
    assert payload["env"] == {"A": "1"}


def test_http_error_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error

    def boom(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"error code: 1010"))

    monkeypatch.setattr(pcrpc.urllib.request, "urlopen", boom)
    agent = pcrpc.PcAgent(token="t")
    with pytest.raises(pcrpc.PcAgentError) as error:
        agent.health()
    assert "403" in str(error.value)
