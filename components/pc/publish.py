"""PC 로 발행하기 — 코드는 여기서, 브라우저·IP는 집 PC에서.

:mod:`components.pc.rpc` 로 집 PC 에이전트에 붙고, :mod:`components.pc.runner` 를 그 PC 의
파이썬(playwright 가 깔린 venv)으로 돌린다. 세션은 PC의 세션 파일(확장 → loopback
수신기가 저장)에서 읽어 크롬에 심는다 — 쿠키 값은 이 프로세스로 넘어오지 않는다.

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
from ..errors import BLOGIDMISSING, PCJOBFAILED, ComponentError, EXITUSAGE
from .rpc import PcAgent, PcAgentError
from .runner import asdocument as documentof

PACKAGEDIR = "pkg"
JOBSDIR = "jobs"
DEFAULTPROFILE = "profile"
KEEPJOBS = 20
RECEIVERURL = "http://127.0.0.1:8766"


def packpackage(root: str | Path | None = None) -> bytes:
    """``components`` 패키지를 tar.gz 로 — PC 에 올릴 실행 코드."""
    packageroot = Path(root) if root else Path(__file__).resolve().parent.parent
    base = packageroot.parent
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path in sorted(packageroot.rglob("*")):
            if path.is_dir():
                continue
            relative = path.relative_to(base)
            if "__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo"):
                continue
            archive.add(path, arcname=str(relative))
    return buffer.getvalue()


def packagedigest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class PcPublish:
    """PC 발행 한 번 — 무엇을 어디로 보냈는지 남긴다."""

    agent: PcAgent
    remoteroot: str = ""
    python: str = ""
    profiledir: str = DEFAULTPROFILE
    home: str = ""
    channel: str = ""
    headless: bool = False
    viewport: tuple[int, int] = (1272, 860)
    timeout: float = 600
    notes: list[str] = field(default_factory=list)
    sessionfile: str = ""

    def __post_init__(self) -> None:
        self.remoteroot = (self.remoteroot or config.DEFAULTREMOTEROOT).replace("/", "\\").strip("\\")
        self.python = self.python or f"{self.remoteroot}\\.venv\\Scripts\\python.exe"
        self.channel = self.channel or "chrome"
        self.headless = bool(self.headless)
        self.home = str(self.home or "").strip()
        self.sessionfile = str(self.sessionfile or "").strip()

    # -- 경로 --------------------------------------------------------------
    @property
    def packagepath(self) -> str:
        return f"{self.remoteroot}/{PACKAGEDIR}"

    def remote(self, *parts: str) -> str:
        return "/".join([self.remoteroot.replace("\\", "/"), *parts])

    def ensurehome(self) -> str:
        if not self.home:
            health = self.agent.health()
            self.home = str(health.get("root") or "").rstrip("\\")
        return self.home

    def win(self, *parts: str) -> str:
        """PC 절대 경로(백슬래시) — /exec·Playwright 인자는 이 꼴이어야 한다."""
        home = self.ensurehome()
        return "\\".join([home, *[part.replace("/", "\\").strip("\\") for part in parts]])

    @property
    def pythonabs(self) -> str:
        if len(self.python) > 2 and self.python[1] == ":":
            return self.python
        return self.win(self.python)

    def sessionfilewin(self) -> str | None:
        if not self.sessionfile:
            return None
        if len(self.sessionfile) > 2 and self.sessionfile[1] == ":":
            return self.sessionfile
        return self.win(self.sessionfile)

    # -- 코드 올리기 --------------------------------------------------------
    def syncpackage(self, force: bool = False) -> dict[str, Any]:
        """패키지를 PC 에 올리고 푼다(내용이 같으면 건너뛴다)."""
        data = packpackage()
        digest = packagedigest(data)
        marker = self.remote(PACKAGEDIR, ".sha256")
        if not force:
            try:
                current = self.agent.readtext(marker, limit=5).strip()
            except PcAgentError:
                current = ""
            if current == digest:
                return {"uploaded": False, "sha256": digest}
        archivepath = f"{self.packagepath}/components.tar.gz"
        self.agent.uploadbytes(data, archivepath)
        script = (
            "import tarfile, pathlib\n"
            f"target = pathlib.Path(r'{self.win(self.remoteroot, PACKAGEDIR)}')\n"
            "with tarfile.open(target / 'components.tar.gz') as archive:\n"
            "    archive.extractall(target)\n"
            f"(target / '.sha256').write_text('{digest}', encoding='utf-8')\n"
            "print('ok', len(list(target.rglob('*.py'))))\n"
        )
        result = self.agent.runpython(script, timeout=120)
        if result.get("exitcode") not in (0, None):
            raise PcAgentError(f"패키지 풀기 실패: {result.get('tail') or result.get('stderr')}")
        return {"uploaded": True, "sha256": digest, "files": len(list(Path(__file__).resolve().parent.parent.rglob("*.py")))}

    # -- 사진 올리기 --------------------------------------------------------
    def uploadimages(self, images: Mapping[str, str | Path], jobid: str) -> dict[str, str]:
        remotemap: dict[str, str] = {}
        for index, (key, local) in enumerate(images.items()):
            source = Path(local)
            target = self.remote(JOBSDIR, jobid, "img", f"img{index}{source.name}")
            self.agent.upload(source, target)
            # 에이전트에는 상대 경로로 올리지만, PC 안에서 읽는 쪽(Playwright)에는
            # 절대 경로가 와야 한다 — 아니면 패키지 폴더 기준으로 찾다가 실패한다.
            remotemap[key] = self.win(target)
        return remotemap

    # -- 실행 --------------------------------------------------------------
    def runjob(self, job: Mapping[str, Any], jobid: str) -> dict[str, Any]:
        jobpath = self.remote(JOBSDIR, jobid, "job.json")
        resultpath = self.remote(JOBSDIR, jobid, "result.json")
        payload = dict(job)
        payload["result"] = self.win(self.remoteroot, JOBSDIR, jobid, "result.json")
        self.agent.writetext(jobpath, json.dumps(payload, ensure_ascii=False))
        python = self.pythonabs
        command = f'"{python}" -m components.pc.runner --job "{self.win(jobpath)}"'
        env = {"PYTHONPATH": self.win(self.remoteroot, PACKAGEDIR), "PYTHONIOENCODING": "utf-8"}
        executed = self.agent.exec(command=command, cwd=self.win(self.remoteroot, PACKAGEDIR),
                                   timeout=self.timeout, env=env)
        result: dict[str, Any] = {}
        try:
            text = self.agent.readtext(resultpath, limit=4000)
            result = json.loads(text)
        except Exception as error:  # noqa: BLE001 — 결과 파일이 없으면 실행 출력으로 판단
            tail = executed.get("stdout") or executed.get("stderr") or executed.get("tail") or ""
            raise PcAgentError(
                f"PC 실행 결과를 읽지 못했습니다 (exit={executed.get('exitcode')}, {error}): {str(tail)[-800:]}",
                code=PCJOBFAILED,
            ) from error
        result["exitCode"] = executed.get("exitcode")
        return result

    def basejob(self, blogid: str, mode: str) -> dict[str, Any]:
        job: dict[str, Any] = {
            "blogid": blogid,
            "mode": mode,
            "profiledir": self.win(self.remoteroot, self.profiledir),
            "channel": self.channel,
            "headless": self.headless,
            "viewport": list(self.viewport),
        }
        sessionfile = self.sessionfilewin()
        if sessionfile:
            job["sessionfile"] = sessionfile
        return job

    # -- 확인 --------------------------------------------------------------
    def check(self, blogid: str) -> dict[str, Any]:
        """PC 크롬으로 편집기를 열어 로그인·브라우저 상태를 본다(글은 쓰지 않는다)."""
        blogid = requireblogid(blogid)
        self.syncpackage()
        job = self.basejob(blogid, "check")
        job["screenshot"] = self.win(self.remoteroot, JOBSDIR, "check", "editor.png")
        result = self.runjob(job, "check")
        result["outbound"] = self.agent.outboundip()
        self.cleanupjobs()
        return result

    def login(self, blogid: str, *, waitseconds: int = 240,
              qr: bool = True, localshot: str | Path | None = None) -> dict[str, Any]:
        """PC 크롬에 네이버 로그인 한 번을 받아 둔다(사람이 창에서 로그인/QR 승인)."""
        blogid = requireblogid(blogid)
        self.syncpackage()
        job = self.basejob(blogid, "login")
        job.update({
            "qr": bool(qr),
            "waitseconds": int(waitseconds),
            "loginshot": self.win(self.remoteroot, JOBSDIR, "login", "login.png"),
        })
        self.timeout = max(self.timeout, min(590, waitseconds + 120))
        result = self.runjob(job, "login")
        shot = result.get("loginShot")
        if shot and localshot:
            try:
                self.agent.download(shot, localshot)
                result["localShot"] = str(localshot)
            except PcAgentError as error:
                result["downloadError"] = str(error)
        return result

    def sessionstatus(self) -> dict[str, Any]:
        """PC 세션 파일의 메타만 — ``{found, hasLogin, expiresAt, names, checked}``."""
        self.syncpackage()
        job = {"mode": "session"}
        sessionfile = self.sessionfilewin()
        if sessionfile:
            job["sessionfile"] = sessionfile
        result = self.runjob(job, "session")
        result["bridgeVersion"] = jsbridge.VERSION
        return result

    def publish(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, str | Path] | Sequence[Any] | None = None,
        *,
        blogid: str,
        title: str = "",
        mode: str = "editor",
        plan: Mapping[str, Any] | None = None,
        stageoptions: Mapping[str, Any] | None = None,
        font: str = "nanumgothic",
        dwellseconds: int = 0,
        jobid: str = "publish",
    ) -> dict[str, Any]:
        """PC 크롬으로 편집기에 문서를 얹는다(기본) 또는 발행한다."""
        blogid = requireblogid(blogid)
        self.syncpackage()
        document = documentof(document)
        if images is None:
            given: Mapping[str, str | Path] = {}
        elif isinstance(images, Mapping):
            given = images
        else:  # 문서의 사진 자리 순서대로 받은 경로 목록
            sources = [str(component.get("src") or "")
                       for component in document.get("components") or []
                       if component.get("@ctype") == "image"]
            given = dict(zip(sources, list(images)))
        remoteimages = self.uploadimages(given, jobid) if given else {}
        job = self.basejob(blogid, mode)
        job.update({
            "title": title,
            "document": dict(document),
            "images": remoteimages,
            "plan": dict(plan or {}),
            "stageoptions": dict(stageoptions or {}),
            "font": font,
            "dwellseconds": dwellseconds,
            "screenshot": self.win(self.remoteroot, JOBSDIR, jobid, "editor.png"),
        })
        result = self.runjob(job, jobid)
        result["bridgeVersion"] = jsbridge.VERSION
        self.cleanupjobs()
        return result

    # -- PC 정리 ------------------------------------------------------------
    def cleanupjobs(self, keep: int = KEEPJOBS) -> dict[str, Any]:
        """jobs/ 폴더는 최근 ``keep`` 개만 남긴다(check·login·session 은 건드리지 않는다)."""
        script = (
            "import os, shutil, json\n"
            f"root = r'{self.win(self.remoteroot, JOBSDIR)}'\n"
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
            result = self.agent.runpython(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001 — 정리는 덤이다
            self.notes.append(f"jobs 정리 실패: {error}")
            return {"deleted": [], "error": str(error)}

    def ensurereceiver(self) -> dict[str, Any]:
        """PC의 loopback 수신기가 안 떠 있으면 ``pythonw -m components.session.receiver`` 로 띄운다."""
        packagedir = self.win(self.remoteroot, PACKAGEDIR)
        pythonabs = self.pythonabs
        pythonw = str(Path(pythonabs).with_name("pythonw.exe")) if pythonabs.lower().endswith("python.exe") else pythonabs
        env = {"PYTHONPATH": packagedir, "PYTHONIOENCODING": "utf-8"}
        sessionfile = self.sessionfilewin()
        if sessionfile:
            env["NB_SESSION_FILE"] = sessionfile
        script = (
            "import json, os, subprocess, urllib.request\n"
            f"url = '{RECEIVERURL}/v1/health'\n"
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
            f"    exe = r'{pythonw}'\n"
            "    if not os.path.exists(exe): exe = r'" + pythonabs + "'\n"
            "    subprocess.Popen([exe, '-m', 'components.session.receiver'],\n"
            f"        cwd=r'{packagedir}', env={{**os.environ, **{env!r}}},\n"
            "        creationflags=flags, close_fds=True)\n"
            "    print(json.dumps({'started': True, 'running': alive()}))\n"
        )
        try:
            result = self.agent.runpython(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001
            self.notes.append(f"수신기 자동 기동 실패: {error}")
            return {"started": False, "running": False, "error": str(error)}


def requireblogid(blogid: str | None) -> str:
    picked = str(blogid or "").strip()
    if not picked:
        raise ComponentError(
            "블로그 아이디가 필요합니다 — blogid= 를 주거나 세션에서 자동으로 읽히게 해 주세요",
            code=BLOGIDMISSING,
            exitcode=EXITUSAGE,
        )
    return picked


def makeagent(token: str | None = None, baseurl: str | None = None, **kwargs: Any) -> PcAgent:
    """PC 에이전트 하나 — token 인자 > ``PC_AGENT_TOKEN`` 환경변수."""
    return PcAgent(baseurl=baseurl or config.DEFAULTPCURL, token=config.pctoken(token) or None, **kwargs)


def pcclient(token: str | None, *, baseurl: str | None = None, remoteroot: str | None = None,
        **kwargs: Any) -> PcPublish:
    agent = makeagent(token, baseurl)
    return PcPublish(agent=agent, remoteroot=remoteroot or config.DEFAULTREMOTEROOT, **kwargs)


def checkpc(token: str | None = None, *, blogid: str = "", remoteroot: str | None = None,
             baseurl: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """한 줄 확인 — PC 크롬이 살아 있고 네이버에 로그인돼 있는지."""
    pc = pcclient(token, baseurl=baseurl, remoteroot=remoteroot, **kwargs)
    pc.ensurereceiver()
    return pc.check(blogid)


def loginpc(token: str | None = None, *, blogid: str = "", waitseconds: int = 240,
             qr: bool = True, localshot: str | Path | None = None,
             remoteroot: str | None = None, baseurl: str | None = None,
             **kwargs: Any) -> dict[str, Any]:
    """PC 크롬 로그인 창을 열어 두고 기다린다 — 사람이 로그인하거나 QR 을 승인한다."""
    pc = pcclient(token, baseurl=baseurl, remoteroot=remoteroot, **kwargs)
    return pc.login(blogid, waitseconds=waitseconds, qr=qr, localshot=localshot)


def sessionstatusonpc(token: str | None = None, *, remoteroot: str | None = None,
                         baseurl: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """PC 세션 파일의 메타만 — 값은 싣지 않는다."""
    pc = pcclient(token, baseurl=baseurl, remoteroot=remoteroot, **kwargs)
    return pc.sessionstatus()


def publishonpc(document: Mapping[str, Any], images: Mapping[str, str | Path] | None = None,
                  *, token: str | None = None, blogid: str = "", title: str = "",
                  mode: str = "editor", plan: Mapping[str, Any] | None = None,
                  font: str = "nanumgothic", dwellseconds: int = 0,
                  remoteroot: str | None = None, baseurl: str | None = None,
                  **kwargs: Any) -> dict[str, Any]:
    """PC 크롬으로 발행(기본은 편집기까지만)."""
    pc = pcclient(token, baseurl=baseurl, remoteroot=remoteroot, **kwargs)
    pc.ensurereceiver()
    return pc.publish(document, images, blogid=blogid, title=title, mode=mode, plan=plan,
                      font=font, dwellseconds=dwellseconds)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit("components.pc — from components.pc import publishonpc, checkpc")
