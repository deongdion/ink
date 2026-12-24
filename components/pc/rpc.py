"""집 PC 원격 에이전트 클라이언트 — 일을 한국 집 IP로 넘긴다.

발행하는 쪽(피클·서버)은 해외 데이터센터 IP를 쓴다. 네이버는 그 대역에서 하루 열 편씩
올라오는 것을 계정 단위로 걸러 왔다. 그래서 **글이 만들어지는 곳은 그대로 두고, 편집기와
발행만 지원 님 집 PC의 진짜 크롬**에서 하게 한다 — 접속 IP가 KT/SKT/LG 가정집 대역이 된다.

이 모듈은 PC 에이전트(``/health``·``/fs/*``·``/exec``·``/http``)를
부르는 얇은 클라이언트다. 토큰은 **인자나 환경변수**(``PC_AGENT_TOKEN``)로만 받는다 —
저장소에 적지 않는다.

    from components.pc.rpc import PcAgent

    pc = PcAgent(token=os.environ["PC_AGENT_TOKEN"])
    pc.health()["platform"]
    pc.run_python("print('hello')")
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .. import config
from ..errors import PC_AGENT_UNREACHABLE, ComponentError

DEFAULT_BASE = config.DEFAULT_PC_AGENT_BASE
TOKEN_ENV = config.ENV_PC_AGENT_TOKEN
#: Cloudflare 가 파이썬 기본 UA 를 막는다(1010) — 브라우저 UA 를 붙인다.
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")


class PcAgentError(ComponentError):
    """PC 에이전트가 답하지 않거나 일을 거부했을 때."""

    code = PC_AGENT_UNREACHABLE
    exit_code = 1


@dataclass
class PcAgent:
    """PC 에이전트 하나 — 토큰은 환경변수에서도 읽는다."""

    base_url: str | None = None
    token: str | None = field(default=None, repr=False)
    timeout: float = 120.0
    user_agent: str = USER_AGENT

    def __post_init__(self) -> None:
        settings = config.settings()
        self.token = (self.token or settings.pc_agent_token or "").strip() or None
        if not self.token:
            raise PcAgentError(f"PC 에이전트 토큰이 없습니다 — 인자나 환경변수 {TOKEN_ENV} 로 넘겨 주세요")
        self.base_url = (self.base_url or settings.pc_agent_base or DEFAULT_BASE).rstrip("/")

    # -- 공통 --------------------------------------------------------------
    def _headers(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": self.user_agent}
        if extra:
            headers.update(extra)
        return headers

    def _call(self, path: str, payload: Any = None, *, query: Mapping[str, str] | None = None,
              method: str = "POST", raw: bytes | None = None,
              content_type: str = "application/json", timeout: float | None = None) -> dict[str, Any]:
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = self._headers({"Content-Type": content_type} if (payload is not None or raw is not None) else None)
        data: bytes | None = None
        if raw is not None:
            data = raw
        elif payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read()[:500].decode("utf-8", "replace")
            raise PcAgentError(f"{path} → HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise PcAgentError(f"{path} 에 닿지 못했습니다: {error.reason}") from error
        if not body:
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"raw": body[:2000].decode("utf-8", "replace")}

    # -- 읽기 --------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        return self._call("/health", method="GET")

    def list_dir(self, path: str = ".", depth: int = 1, limit: int = 500) -> list[dict[str, Any]]:
        return list(self._call("/fs/list", {"path": path, "depth": depth, "limit": limit}).get("entries") or [])

    def read_bytes(self, path: str) -> bytes:
        """파일 원본 바이트 — ``/fs/download`` 로 받는다(줄번호 없는 그대로)."""
        url = self.base_url + "/fs/download?" + urllib.parse.urlencode({"path": path})
        request = urllib.request.Request(url, headers=self._headers(), method="GET")
        try:
            with urllib.request.urlopen(request, timeout=max(self.timeout, 120)) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            detail = error.read()[:300].decode("utf-8", "replace")
            raise PcAgentError(f"{path} 내려받기 실패: HTTP {error.code} {detail}") from error
        except urllib.error.URLError as error:
            raise PcAgentError(f"{path} 내려받기 실패: {error.reason}") from error

    def read_text(self, path: str, offset: int = 1, limit: int = 2000) -> str:
        """텍스트 파일 그대로 — ``/fs/read`` 는 줄번호를 붙여 주므로 download 를 쓴다."""
        data = self.read_bytes(path)
        return data.decode("utf-8-sig", "replace")

    def download(self, remote: str, local: str | Path) -> Path:
        data = self.read_bytes(remote)
        target = Path(local)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    # -- 쓰기 --------------------------------------------------------------
    def write_text(self, path: str, content: str) -> dict[str, Any]:
        return self._call("/fs/write", {"path": path, "content": content, "create_dirs": True})

    def upload(self, local: str | Path, remote: str) -> dict[str, Any]:
        data = Path(local).read_bytes()
        return self._call("/fs/upload", raw=data, query={"path": remote},
                          content_type="application/octet-stream", timeout=max(self.timeout, 180))

    def upload_bytes(self, data: bytes, remote: str) -> dict[str, Any]:
        return self._call("/fs/upload", raw=data, query={"path": remote},
                          content_type="application/octet-stream", timeout=max(self.timeout, 180))

    # -- 실행 --------------------------------------------------------------
    def exec(self, *, command: str | None = None, script: str | None = None,
             language: str = "auto", cwd: str | None = None, timeout: float = 300,
             env: Mapping[str, str] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"timeout": float(timeout)}
        if command is not None:
            payload["command"] = command
        if script is not None:
            payload["script"] = script
            payload["language"] = language
        if cwd:
            payload["cwd"] = cwd
        if env:
            payload["env"] = dict(env)
        result = self._call("/exec", payload, timeout=max(self.timeout, timeout + 30))
        return result

    def run_python(self, script: str, *, cwd: str | None = None, timeout: float = 300,
                   env: Mapping[str, str] | None = None) -> dict[str, Any]:
        return self.exec(script=script, language="python", cwd=cwd, timeout=timeout, env=env)

    def run_file(self, python: str, script_path: str, *, args: str = "", cwd: str | None = None,
                 timeout: float = 300, env: Mapping[str, str] | None = None) -> dict[str, Any]:
        """특정 인터프리터(PC 의 venv)로 스크립트 파일을 돌린다."""
        command = f'"{python}" "{script_path}"'
        if args:
            command += " " + args
        return self.exec(command=command, cwd=cwd, timeout=timeout, env=env)

    # -- HTTP 대행(한국 IP) -------------------------------------------------
    def http_get(self, url: str, *, timeout: float = 30) -> dict[str, Any]:
        return self._call("/http", {"method": "GET", "url": url, "timeout": timeout},
                          timeout=max(self.timeout, timeout + 15))

    def outbound_ip(self) -> dict[str, Any]:
        """PC 가 나가는 공인 IP — 한국 통신사 대역인지 확인용."""
        data = self.http_get("https://ipinfo.io/json")
        text = data.get("text") or ""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text[:400]}
