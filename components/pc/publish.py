"""PC 로 발행하기 — 코드는 여기서, 브라우저·IP는 집 PC에서.

:mod:`components.pc.rpc` 로 집 PC 에이전트에 붙고, :mod:`components.pc.runner` 를 그 PC 의
파이썬(playwright 가 깔린 venv)으로 돌린다. 세션은 PC의 세션 파일(확장 → loopback
수신기가 저장)에서 읽어 크롬에 심는다 — 쿠키 값은 이 프로세스로 넘어오지 않는다.

    from components.pc.publish import publish_on_pc, check_pc, session_status_on_pc

    check_pc(blog_id="myblog")           # PC 크롬으로 편집기 확인
    publish_on_pc(document, images, blog_id="myblog", mode="editor")

토큰은 ``PC_AGENT_TOKEN`` 환경변수(또는 ``token`` 인자)로만 받는다.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .. import config
from ..editor import jsbridge
from ..errors import PC_JOB_FAILED, ComponentError
from .rpc import TOKEN_ENV, PcAgent, PcAgentError
from .runner import _document as document_of

PACKAGE_DIR = "pkg"
JOBS_DIR = "jobs"
DEFAULT_PROFILE = "profile"
KEEP_JOBS = 20
RECEIVER_URL = "http://127.0.0.1:8766"


def pack_package(root: str | Path | None = None) -> bytes:
    """``components`` 패키지를 tar.gz 로 — PC 에 올릴 실행 코드."""
    package_root = Path(root) if root else Path(__file__).resolve().parent.parent
    base = package_root.parent
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path in sorted(package_root.rglob("*")):
            if path.is_dir():
                continue
            relative = path.relative_to(base)
            if "__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo"):
                continue
            archive.add(path, arcname=str(relative))
    return buffer.getvalue()


def package_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class PcPublish:
    """PC 발행 한 번 — 무엇을 어디로 보냈는지 남긴다."""

    agent: PcAgent
    remote_root: str = ""
    python: str = ""
    profile_dir: str = DEFAULT_PROFILE
    home: str = ""
    channel: str = ""
    headless: bool = False
    viewport: tuple[int, int] = (1272, 860)
    timeout: float = 600
    notes: list[str] = field(default_factory=list)
    session_file: str = ""

    def __post_init__(self) -> None:
        settings = config.settings()
        self.remote_root = (self.remote_root or settings.remote_root).replace("/", "\\").strip("\\")
        self.python = self.python or settings.pc_python
        self.channel = self.channel or settings.pc_channel
        self.headless = self.headless or settings.pc_headless
        self.home = self.home or settings.pc_home
        self.session_file = self.session_file or settings.session_file

    # -- 경로 --------------------------------------------------------------
    @property
    def package_path(self) -> str:
        return f"{self.remote_root}/{PACKAGE_DIR}"

    def _remote(self, *parts: str) -> str:
        return "/".join([self.remote_root.replace("\\", "/"), *parts])

    def _ensure_home(self) -> str:
        if not self.home:
            health = self.agent.health()
            self.home = str(health.get("root") or "").rstrip("\\")
        return self.home

    def _win(self, *parts: str) -> str:
        """PC 절대 경로(백슬래시) — /exec·Playwright 인자는 이 꼴이어야 한다."""
        home = self._ensure_home()
        return "\\".join([home, *[part.replace("/", "\\").strip("\\") for part in parts]])

    @property
    def python_abs(self) -> str:
        if len(self.python) > 2 and self.python[1] == ":":
            return self.python
        return self._win(self.python)

    def _session_file_win(self) -> str | None:
        if not self.session_file:
            return None
        if len(self.session_file) > 2 and self.session_file[1] == ":":
            return self.session_file
        return self._win(self.session_file)

    # -- 코드 올리기 --------------------------------------------------------
    def sync_package(self, force: bool = False) -> dict[str, Any]:
        """패키지를 PC 에 올리고 푼다(내용이 같으면 건너뛴다)."""
        data = pack_package()
        digest = package_digest(data)
        marker = self._remote(PACKAGE_DIR, ".sha256")
        if not force:
            try:
                current = self.agent.read_text(marker, limit=5).strip()
            except PcAgentError:
                current = ""
            if current == digest:
                return {"uploaded": False, "sha256": digest}
        archive_path = f"{self.package_path}/components.tar.gz"
        self.agent.upload_bytes(data, archive_path)
        script = (
            "import tarfile, pathlib\n"
            f"target = pathlib.Path(r'{self._win(self.remote_root, PACKAGE_DIR)}')\n"
            "with tarfile.open(target / 'components.tar.gz') as archive:\n"
            "    archive.extractall(target)\n"
            f"(target / '.sha256').write_text('{digest}', encoding='utf-8')\n"
            "print('ok', len(list(target.rglob('*.py'))))\n"
        )
        result = self.agent.run_python(script, timeout=120)
        if result.get("exit_code") not in (0, None):
            raise PcAgentError(f"패키지 풀기 실패: {result.get('tail') or result.get('stderr')}")
        return {"uploaded": True, "sha256": digest, "files": len(list(Path(__file__).resolve().parent.parent.rglob("*.py")))}

    # -- 사진 올리기 --------------------------------------------------------
    def upload_images(self, images: Mapping[str, str | Path], job_id: str) -> dict[str, str]:
        remote_map: dict[str, str] = {}
        for index, (key, local) in enumerate(images.items()):
            source = Path(local)
            target = self._remote(JOBS_DIR, job_id, "img", f"{index}_{source.name}")
            self.agent.upload(source, target)
            # 에이전트에는 상대 경로로 올리지만, PC 안에서 읽는 쪽(Playwright)에는
            # 절대 경로가 와야 한다 — 아니면 패키지 폴더 기준으로 찾다가 실패한다.
            remote_map[key] = self._win(target)
        return remote_map

    # -- 실행 --------------------------------------------------------------
    def run_job(self, job: Mapping[str, Any], job_id: str) -> dict[str, Any]:
        job_path = self._remote(JOBS_DIR, job_id, "job.json")
        result_path = self._remote(JOBS_DIR, job_id, "result.json")
        payload = dict(job)
        payload["result"] = self._win(self.remote_root, JOBS_DIR, job_id, "result.json")
        self.agent.write_text(job_path, json.dumps(payload, ensure_ascii=False))
        python = self.python_abs
        command = f'"{python}" -m components.pc.runner --job "{self._win(job_path)}"'
        env = {"PYTHONPATH": self._win(self.remote_root, PACKAGE_DIR), "PYTHONIOENCODING": "utf-8"}
        executed = self.agent.exec(command=command, cwd=self._win(self.remote_root, PACKAGE_DIR),
                                   timeout=self.timeout, env=env)
        result: dict[str, Any] = {}
        try:
            text = self.agent.read_text(result_path, limit=4000)
            result = json.loads(text)
        except Exception as error:  # noqa: BLE001 — 결과 파일이 없으면 실행 출력으로 판단
            tail = executed.get("stdout") or executed.get("stderr") or executed.get("tail") or ""
            raise PcAgentError(
                f"PC 실행 결과를 읽지 못했습니다 (exit={executed.get('exit_code')}, {error}): {str(tail)[-800:]}",
                code=PC_JOB_FAILED,
            ) from error
        result["exitCode"] = executed.get("exit_code")
        return result

    def base_job(self, blog_id: str, mode: str) -> dict[str, Any]:
        job: dict[str, Any] = {
            "blog_id": blog_id,
            "mode": mode,
            "profile_dir": self._win(self.remote_root, self.profile_dir),
            "channel": self.channel,
            "headless": self.headless,
            "viewport": list(self.viewport),
        }
        session_file = self._session_file_win()
        if session_file:
            job["session_file"] = session_file
        return job

    # -- 확인 --------------------------------------------------------------
    def check(self, blog_id: str) -> dict[str, Any]:
        """PC 크롬으로 편집기를 열어 로그인·브라우저 상태를 본다(글은 쓰지 않는다)."""
        blog_id = config.settings(blog_id=blog_id).require_blog_id()
        self.sync_package()
        job = self.base_job(blog_id, "check")
        job["screenshot"] = self._win(self.remote_root, JOBS_DIR, "check", "editor.png")
        result = self.run_job(job, "check")
        result["outbound"] = self.agent.outbound_ip()
        self.cleanup_jobs()
        return result

    def login(self, blog_id: str, *, wait_seconds: int = 240,
              qr: bool = True, local_shot: str | Path | None = None) -> dict[str, Any]:
        """PC 크롬에 네이버 로그인 한 번을 받아 둔다(사람이 창에서 로그인/QR 승인)."""
        blog_id = config.settings(blog_id=blog_id).require_blog_id()
        self.sync_package()
        job = self.base_job(blog_id, "login")
        job.update({
            "qr": bool(qr),
            "wait_seconds": int(wait_seconds),
            "login_shot": self._win(self.remote_root, JOBS_DIR, "login", "login.png"),
        })
        self.timeout = max(self.timeout, min(590, wait_seconds + 120))
        result = self.run_job(job, "login")
        shot = result.get("loginShot")
        if shot and local_shot:
            try:
                self.agent.download(shot, local_shot)
                result["localShot"] = str(local_shot)
            except PcAgentError as error:
                result["downloadError"] = str(error)
        return result

    def session_status(self) -> dict[str, Any]:
        """PC 세션 파일의 메타만 — ``{found, hasLogin, expiresAt, names, checked}``."""
        self.sync_package()
        job = {"mode": "session"}
        session_file = self._session_file_win()
        if session_file:
            job["session_file"] = session_file
        result = self.run_job(job, "session")
        result["bridgeVersion"] = jsbridge.VERSION
        return result

    def publish(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, str | Path] | Sequence[Any] | None = None,
        *,
        blog_id: str,
        title: str = "",
        mode: str = "editor",
        plan: Mapping[str, Any] | None = None,
        stage_options: Mapping[str, Any] | None = None,
        font: str = "nanumgothic",
        dwell_seconds: int = 0,
        job_id: str = "publish",
    ) -> dict[str, Any]:
        """PC 크롬으로 편집기에 문서를 얹는다(기본) 또는 발행한다."""
        blog_id = config.settings(blog_id=blog_id).require_blog_id()
        self.sync_package()
        document = document_of(document)
        if images is None:
            given: Mapping[str, str | Path] = {}
        elif isinstance(images, Mapping):
            given = images
        else:  # 문서의 사진 자리 순서대로 받은 경로 목록
            sources = [str(component.get("src") or "")
                       for component in document.get("components") or []
                       if component.get("@ctype") == "image"]
            given = dict(zip(sources, list(images)))
        remote_images = self.upload_images(given, job_id) if given else {}
        job = self.base_job(blog_id, mode)
        job.update({
            "title": title,
            "document": dict(document),
            "images": remote_images,
            "plan": dict(plan or {}),
            "stage_options": dict(stage_options or {}),
            "font": font,
            "dwell_seconds": dwell_seconds,
            "screenshot": self._win(self.remote_root, JOBS_DIR, job_id, "editor.png"),
        })
        result = self.run_job(job, job_id)
        result["bridgeVersion"] = jsbridge.VERSION
        self.cleanup_jobs()
        return result

    # -- PC 정리 ------------------------------------------------------------
    def cleanup_jobs(self, keep: int = KEEP_JOBS) -> dict[str, Any]:
        """jobs/ 폴더는 최근 ``keep`` 개만 남긴다(check·login·session 은 건드리지 않는다)."""
        script = (
            "import os, shutil, json\n"
            f"root = r'{self._win(self.remote_root, JOBS_DIR)}'\n"
            "keep_names = {'check', 'login', 'session'}\n"
            "deleted = []\n"
            "if os.path.isdir(root):\n"
            "    items = []\n"
            "    for name in os.listdir(root):\n"
            "        p = os.path.join(root, name)\n"
            "        if os.path.isdir(p) and name not in keep_names:\n"
            "            items.append((os.path.getmtime(p), name, p))\n"
            "    items.sort(reverse=True)\n"
            f"    for _, name, p in items[{int(keep)}:]:\n"
            "        shutil.rmtree(p, ignore_errors=True)\n"
            "        deleted.append(name)\n"
            "print(json.dumps({'deleted': deleted}))\n"
        )
        try:
            result = self.agent.run_python(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001 — 정리는 덤이다
            self.notes.append(f"jobs 정리 실패: {error}")
            return {"deleted": [], "error": str(error)}

    def ensure_receiver(self) -> dict[str, Any]:
        """PC의 loopback 수신기가 안 떠 있으면 ``pythonw -m components.session.receiver`` 로 띄운다."""
        package_dir = self._win(self.remote_root, PACKAGE_DIR)
        python_abs = self.python_abs
        pythonw = str(Path(python_abs).with_name("pythonw.exe")) if python_abs.lower().endswith("python.exe") else python_abs
        env = {"PYTHONPATH": package_dir, "PYTHONIOENCODING": "utf-8"}
        session_file = self._session_file_win()
        if session_file:
            env["NB_SESSION_FILE"] = session_file
        script = (
            "import json, os, subprocess, urllib.request\n"
            f"url = '{RECEIVER_URL}/v1/health'\n"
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
            "    if not os.path.exists(exe): exe = r'" + python_abs + "'\n"
            "    subprocess.Popen([exe, '-m', 'components.session.receiver'],\n"
            f"        cwd=r'{package_dir}', env={{**os.environ, **{env!r}}},\n"
            "        creationflags=flags, close_fds=True)\n"
            "    print(json.dumps({'started': True, 'running': alive()}))\n"
        )
        try:
            result = self.agent.run_python(script, timeout=60)
            line = (result.get("stdout") or "").strip().splitlines()[-1] if result.get("stdout") else "{}"
            return json.loads(line)
        except Exception as error:  # noqa: BLE001
            self.notes.append(f"수신기 자동 기동 실패: {error}")
            return {"started": False, "running": False, "error": str(error)}


def agent_from_env(token: str | None = None, base_url: str | None = None, **kwargs: Any) -> PcAgent:
    settings = config.settings(pc_agent_token=token if token is not None else None)
    return PcAgent(base_url=base_url or settings.pc_agent_base, token=settings.pc_agent_token, **kwargs)


def _pc(token: str | None, *, remote_root: str | None = None, **kwargs: Any) -> PcPublish:
    agent = agent_from_env(token)
    return PcPublish(agent=agent, remote_root=remote_root or "", **kwargs)


def check_pc(token: str | None = None, *, blog_id: str = "", remote_root: str | None = None,
             **kwargs: Any) -> dict[str, Any]:
    """한 줄 확인 — PC 크롬이 살아 있고 네이버에 로그인돼 있는지."""
    pc = _pc(token, remote_root=remote_root, **kwargs)
    pc.ensure_receiver()
    return pc.check(blog_id)


def login_pc(token: str | None = None, *, blog_id: str = "", wait_seconds: int = 240,
             qr: bool = True, local_shot: str | Path | None = None,
             remote_root: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """PC 크롬 로그인 창을 열어 두고 기다린다 — 사람이 로그인하거나 QR 을 승인한다."""
    pc = _pc(token, remote_root=remote_root, **kwargs)
    return pc.login(blog_id, wait_seconds=wait_seconds, qr=qr, local_shot=local_shot)


def session_status_on_pc(token: str | None = None, *, remote_root: str | None = None,
                         **kwargs: Any) -> dict[str, Any]:
    """PC 세션 파일의 메타만 — 값은 싣지 않는다."""
    pc = _pc(token, remote_root=remote_root, **kwargs)
    return pc.session_status()


def publish_on_pc(document: Mapping[str, Any], images: Mapping[str, str | Path] | None = None,
                  *, token: str | None = None, blog_id: str = "", title: str = "",
                  mode: str = "editor", plan: Mapping[str, Any] | None = None,
                  font: str = "nanumgothic", dwell_seconds: int = 0,
                  remote_root: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """PC 크롬으로 발행(기본은 편집기까지만)."""
    pc = _pc(token, remote_root=remote_root, **kwargs)
    pc.ensure_receiver()
    return pc.publish(document, images, blog_id=blog_id, title=title, mode=mode, plan=plan,
                      font=font, dwell_seconds=dwell_seconds)


def main(argv: Iterable[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="components.pc.publish", description="집 PC 크롬으로 편집기 확인·발행")
    parser.add_argument("--check", action="store_true", help="PC 로그인·브라우저 상태만 확인")
    parser.add_argument("--session-status", action="store_true", help="PC 세션 메타만")
    parser.add_argument("--document", help="doc.json 경로")
    parser.add_argument("--title", default="")
    parser.add_argument("--mode", default="editor", choices=("editor", "draft", "publish", "schedule"))
    parser.add_argument("--blog-id", default=None)
    parser.add_argument("--token", default=None, help=f"PC 토큰(없으면 {TOKEN_ENV})")
    parser.add_argument("--base-url", default=None)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.session_status:
        print(json.dumps(session_status_on_pc(args.token), ensure_ascii=False, indent=1))
        return 0
    if args.check:
        print(json.dumps(check_pc(args.token, blog_id=args.blog_id or ""), ensure_ascii=False, indent=1))
        return 0
    if not args.document:
        parser.error("--document 또는 --check 가 필요합니다")
    document = json.loads(Path(args.document).read_text(encoding="utf-8"))
    print(json.dumps(publish_on_pc(document, token=args.token, blog_id=args.blog_id or "",
                                   title=args.title, mode=args.mode),
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
