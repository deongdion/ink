"""PC 로 발행하기 — 코드는 여기서, 브라우저·IP는 집 PC에서.

:mod:`components.pc.rpc` 로 집 PC 에이전트에 붙고, :mod:`components.pc.runner` 를 그 PC 의
파이썬(playwright 가 깔린 venv)으로 돌린다. 세션은 PC의 세션 파일(그 PC 에서
``session.save(session.fetch(token=...))`` 로 저장)에서 읽어 크롬에 심는다 — 쿠키 값은 이 프로세스로 넘어오지 않는다.

    from components.pc import publishonpc, checkpc, sessionstatusonpc

    checkpc(blogid="myblog")           # PC 크롬으로 편집기 확인
    publishonpc(document, images, blogid="myblog", mode="editor")

토큰은 ``token=`` 인자(없으면 ``PC_AGENT_TOKEN`` 환경변수)로만 받는다.
에이전트 주소는 ``baseurl=`` 인자(기본 ``https://pc.rockp.in``).
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from .. import config
from ..editor import jsbridge
from ..errors import NIL, CRASHED, Fault, BAD
from .rpc import Agent, Error
from .runner import unwrap as unwrap

PKG = "pkg"
JOBS = "jobs"
PROFILE = "profile"
KEEP = 20
RECEIVER = "http://127.0.0.1:8766"


def pack(root: str | Path | None = None) -> bytes:
    """``components`` 패키지를 tar.gz 로 — PC 에 올릴 실행 코드."""
    here = Path(root) if root else Path(__file__).resolve().parent.parent
    base = here.parent
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path in sorted(here.rglob("*")):
            if path.is_dir():
                continue
            relative = path.relative_to(base)
            if "__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo"):
                continue
            archive.add(path, arcname=str(relative))
    return buffer.getvalue()


def hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Remote:
    """PC 발행 한 번 — 무엇을 어디로 보냈는지 남긴다."""

    agent: Agent
    root: str = ""
    python: str = ""
    profile: str = PROFILE
    home: str = ""
    channel: str = ""
    headless: bool = False
    viewport: tuple[int, int] = (1272, 860)
    timeout: float = 600
    notes: list[str] = field(default_factory=list)
    session: str = ""

    def __post_init__(self) -> None:
        self.root = (self.root or config.ROOT).replace("/", "\\").strip("\\")
        self.python = self.python or f"{self.root}\\.venv\\Scripts\\python.exe"
        self.channel = self.channel or "chrome"
        self.headless = bool(self.headless)
        self.home = str(self.home or "").strip()
        self.session = str(self.session or "").strip()

    # -- 경로 --------------------------------------------------------------
    @property
    def package(self) -> str:
        return f"{self.root}/{PKG}"

    def remote(self, *parts: str) -> str:
        return "/".join([self.root.replace("\\", "/"), *parts])

    def locate(self) -> str:
        if not self.home:
            health = self.agent.health()
            self.home = str(health.get("root") or "").rstrip("\\")
        return self.home

    def win(self, *parts: str) -> str:
        """PC 절대 경로(백슬래시) — /exec·Playwright 인자는 이 꼴이어야 한다."""
        home = self.locate()
        return "\\".join([home, *[part.replace("/", "\\").strip("\\") for part in parts]])

    @property
    def exe(self) -> str:
        if len(self.python) > 2 and self.python[1] == ":":
            return self.python
        return self.win(self.python)

    def local(self) -> str | None:
        if not self.session:
            return None
        if len(self.session) > 2 and self.session[1] == ":":
            return self.session
        return self.win(self.session)

    # -- 코드 올리기 --------------------------------------------------------
    def sync(self, force: bool = False) -> dict[str, Any]:
        """패키지를 PC 에 올리고 푼다(내용이 같으면 건너뛴다)."""
        data = pack()
        digest = hash(data)
        marker = self.remote(PKG, ".sha256")
        if not force:
            try:
                current = self.agent.text(marker, limit=5).strip()
            except Error:
                current = ""
            if current == digest:
                return {"uploaded": False, "sha256": digest}
        archive = f"{self.package}/components.tar.gz"
        self.agent.send(data, archive)
        script = (
            "import tarfile, pathlib\n"
            f"target = pathlib.Path(r'{self.win(self.root, PKG)}')\n"
            "with tarfile.open(target / 'components.tar.gz') as archive:\n"
            "    archive.extractall(target)\n"
            f"(target / '.sha256').write_text('{digest}', encoding='utf-8')\n"
            "print('ok', len(list(target.rglob('*.py'))))\n"
        )
        result = self.agent.python(script, timeout=120)
        if result.get("exitcode") not in (0, None):
            raise Error(f"패키지 풀기 실패: {result.get('tail') or result.get('stderr')}")
        return {"uploaded": True, "sha256": digest, "files": len(list(Path(__file__).resolve().parent.parent.rglob("*.py")))}

    # -- 사진 올리기 --------------------------------------------------------
    def upload(self, images: Mapping[str, str | Path], name: str) -> dict[str, str]:
        map: dict[str, str] = {}
        for index, (key, local) in enumerate(images.items()):
            source = Path(local)
            target = self.remote(JOBS, name, "img", f"img{index}{source.name}")
            self.agent.upload(source, target)
            # 에이전트에는 상대 경로로 올리지만, PC 안에서 읽는 쪽(Playwright)에는
            # 절대 경로가 와야 한다 — 아니면 패키지 폴더 기준으로 찾다가 실패한다.
            map[key] = self.win(target)
        return map

    # -- 실행 --------------------------------------------------------------
    def run(self, job: Mapping[str, Any], name: str) -> dict[str, Any]:
        spec = self.remote(JOBS, name, "job.json")
        out = self.remote(JOBS, name, "result.json")
        payload = dict(job)
        payload["result"] = self.win(self.root, JOBS, name, "result.json")
        self.agent.write(spec, json.dumps(payload, ensure_ascii=False))
        python = self.exe
        command = f'"{python}" -m components.pc.runner --job "{self.win(spec)}"'
        env = {"PYTHONPATH": self.win(self.root, PKG), "PYTHONIOENCODING": "utf-8"}
        executed = self.agent.exec(command=command, cwd=self.win(self.root, PKG),
                                   timeout=self.timeout, env=env)
        result: dict[str, Any] = {}
        try:
            text = self.agent.text(out, limit=4000)
            result = json.loads(text)
        except Exception as error:  # noqa: BLE001 — 결과 파일이 없으면 실행 출력으로 판단
            tail = executed.get("stdout") or executed.get("stderr") or executed.get("tail") or ""
            raise Error(
                f"PC 실행 결과를 읽지 못했습니다 (exit={executed.get('exitcode')}, {error}): {str(tail)[-800:]}",
                code=CRASHED,
            ) from error
        result["exit"] = executed.get("exitcode")
        return result

    def base(self, id: str, mode: str) -> dict[str, Any]:
        job: dict[str, Any] = {
            "id": id,
            "mode": mode,
            "profile": self.win(self.root, self.profile),
            "channel": self.channel,
            "headless": self.headless,
            "viewport": list(self.viewport),
        }
        session = self.local()
        if session:
            job["session"] = session
        return job

    # -- 확인 --------------------------------------------------------------
    def check(self, id: str) -> dict[str, Any]:
        """PC 크롬으로 편집기를 열어 로그인·브라우저 상태를 본다(글은 쓰지 않는다)."""
        id = require(id)
        self.sync()
        job = self.base(id, "check")
        job["screenshot"] = self.win(self.root, JOBS, "check", "editor.png")
        result = self.run(job, "check")
        result["outbound"] = self.agent.ip()
        self.cleanup()
        return result

    def login(self, id: str, *, wait: int = 240,
              qr: bool = True, target: str | Path | None = None) -> dict[str, Any]:
        """PC 크롬에 네이버 로그인 한 번을 받아 둔다(사람이 창에서 로그인/QR 승인)."""
        id = require(id)
        self.sync()
        job = self.base(id, "login")
        job.update({
            "qr": bool(qr),
            "wait": int(wait),
            "shot": self.win(self.root, JOBS, "login", "login.png"),
        })
        self.timeout = max(self.timeout, min(590, wait + 120))
        result = self.run(job, "login")
        shot = result.get("shot")
        if shot and target:
            try:
                self.agent.download(shot, target)
                result["local"] = str(target)
            except Error as error:
                result["download"] = str(error)
        return result

    def status(self) -> dict[str, Any]:
        """PC 세션 파일의 메타만 — ``{found, hasLogin, expiresAt, names, checked}``."""
        self.sync()
        job = {"mode": "session"}
        session = self.local()
        if session:
            job["session"] = session
        result = self.run(job, "session")
        result["bridge"] = jsbridge.VERSION
        return result

    def publish(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, str | Path] | Sequence[Any] | None = None,
        *,
        id: str,
        title: str = "",
        mode: str = "editor",
        plan: Mapping[str, Any] | None = None,
        options: Mapping[str, Any] | None = None,
        font: str = "nanumgothic",
        dwell: int = 0,
        name: str = "publish",
    ) -> dict[str, Any]:
        """PC 크롬으로 편집기에 문서를 얹는다(기본) 또는 발행한다."""
        id = require(id)
        self.sync()
        document = unwrap(document)
        if images is None:
            given: Mapping[str, str | Path] = {}
        elif isinstance(images, Mapping):
            given = images
        else:  # 문서의 사진 자리 순서대로 받은 경로 목록
            sources = [str(component.get("src") or "")
                       for component in document.get("components") or []
                       if component.get("@ctype") == "image"]
            given = dict(zip(sources, list(images)))
        uploads = self.upload(given, name) if given else {}
        job = self.base(id, mode)
        job.update({
            "title": title,
            "document": dict(document),
            "images": uploads,
            "plan": dict(plan or {}),
            "options": dict(options or {}),
            "font": font,
            "dwell": dwell,
            "screenshot": self.win(self.root, JOBS, name, "editor.png"),
        })
        result = self.run(job, name)
        result["bridge"] = jsbridge.VERSION
        self.cleanup()
        return result

    # -- PC 정리 ------------------------------------------------------------
    def cleanup(self, keep: int = KEEP) -> dict[str, Any]:
        """jobs/ 폴더는 최근 ``keep`` 개만 남긴다(check·login·session 은 건드리지 않는다)."""
        script = (
            "import os, shutil, json\n"
            f"root = r'{self.win(self.root, JOBS)}'\n"
            "keepnames = {'check', 'login', 'session'}\n"
            "deleted = []\n"
            "if os.path.isdir(root):\n"
            "    items = []\n"
            "    for name in os.listdir(root):\n"
            "        p = os.path.join(root, name)\n"
            "        if os.path.isdir(p) and name not in keepnames:\n"
            "            items.append((os.path.getmtime(p), name, p))\n"
            "    items.sort(reverse=True)\n"
            f"    for unused, name, p in items[{int(keep)}:]:\n"
            "        shutil.rmtree(p, ignore_errors=True)\n"
            "        deleted.append(name)\n"
            "print(json.dumps({'deleted': deleted}))\n"
        )
        try:
            result = self.agent.python(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001 — 정리는 덤이다
            self.notes.append(f"jobs 정리 실패: {error}")
            return {"deleted": [], "error": str(error)}

    def receiver(self) -> dict[str, Any]:
        """PC의 loopback 수신기가 안 떠 있으면 ``pythonw -m components.session.receiver`` 로 띄운다."""
        folder = self.win(self.root, PKG)
        exe = self.exe
        runner = str(Path(exe).with_name("pythonw.exe")) if exe.lower().endswith("python.exe") else exe
        env = {"PYTHONPATH": folder, "PYTHONIOENCODING": "utf-8"}
        session = self.local()
        if session:
            env["NB_SESSION_FILE"] = session
        script = (
            "import json, os, subprocess, urllib.request\n"
            f"url = '{RECEIVER}/v1/health'\n"
            "def alive():\n"
            "    try:\n"
            "        with urllib.request.urlopen(url, timeout=1.5) as r:\n"
            "            return r.status == 200\n"
            "    except Exception:\n"
            "        return False\n"
            "if alive():\n"
            "    print(json.dumps({'started': False, 'running': True}))\n"
            "else:\n"
            "    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)\n"
            f"    exe = r'{runner}'\n"
            "    if not os.path.exists(exe): exe = r'" + exe + "'\n"
            "    subprocess.Popen([exe, '-m', 'components.session.receiver'],\n"
            f"        cwd=r'{folder}', env={{**os.environ, **{env!r}}},\n"
            "        creationflags=flags, close_fds=True)\n"
            "    print(json.dumps({'started': True, 'running': alive()}))\n"
        )
        try:
            result = self.agent.python(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001
            self.notes.append(f"수신기 자동 기동 실패: {error}")
            return {"started": False, "running": False, "error": str(error)}


def require(id: str | None) -> str:
    picked = str(id or "").strip()
    if not picked:
        raise Fault(
            "블로그 아이디가 필요합니다 — blogid= 를 주거나 세션에서 자동으로 읽히게 해 주세요",
            code=NIL,
            exitcode=BAD,
        )
    return picked


def connect(token: str | None = None, url: str | None = None, **kwargs: Any) -> Agent:
    """PC 에이전트 하나 — token 인자 > ``PC_AGENT_TOKEN`` 환경변수."""
    return Agent(url=url or config.URL, token=config.token(token) or None, **kwargs)


def client(token: str | None, *, url: str | None = None, root: str | None = None,
        **kwargs: Any) -> Remote:
    agent = connect(token, url)
    return Remote(agent=agent, root=root or config.ROOT, **kwargs)


def check(token: str | None = None, *, id: str = "", root: str | None = None,
             url: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """한 줄 확인 — PC 크롬이 살아 있고 네이버에 로그인돼 있는지."""
    pc = client(token, url=url, root=root, **kwargs)
    pc.receiver()
    return pc.check(id)


def login(token: str | None = None, *, id: str = "", wait: int = 240,
             qr: bool = True, target: str | Path | None = None,
             root: str | None = None, url: str | None = None,
             **kwargs: Any) -> dict[str, Any]:
    """PC 크롬 로그인 창을 열어 두고 기다린다 — 사람이 로그인하거나 QR 을 승인한다."""
    pc = client(token, url=url, root=root, **kwargs)
    return pc.login(id, wait=wait, qr=qr, target=target)


def status(token: str | None = None, *, root: str | None = None,
                         url: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """PC 세션 파일의 메타만 — 값은 싣지 않는다."""
    pc = client(token, url=url, root=root, **kwargs)
    return pc.status()


def send(document: Mapping[str, Any], images: Mapping[str, str | Path] | None = None,
                  *, token: str | None = None, id: str = "", title: str = "",
                  mode: str = "editor", plan: Mapping[str, Any] | None = None,
                  font: str = "nanumgothic", dwell: int = 0,
                  root: str | None = None, url: str | None = None,
                  **kwargs: Any) -> dict[str, Any]:
    """PC 크롬으로 발행(기본은 편집기까지만)."""
    pc = client(token, url=url, root=root, **kwargs)
    pc.receiver()
    return pc.publish(document, images, id=id, title=title, mode=mode, plan=plan,
                      font=font, dwell=dwell)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit("components.pc — from components.pc import send, check")
