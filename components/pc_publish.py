"""PC 로 발행하기 — 코드는 여기서, 브라우저·IP는 집 PC에서.

:mod:`components.pcrpc` 로 집 PC 에이전트에 붙고, :mod:`components.pc_runner` 를 그 PC 의
파이썬(playwright 가 깔린 venv)으로 돌린다.

    from components.pc_publish import publish_on_pc, check_pc

    check_pc()                       # PC 크롬이 네이버에 로그인돼 있는지
    publish_on_pc(document, images, title="...", mode="editor")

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

from . import jsbridge
from .pcrpc import DEFAULT_BASE, TOKEN_ENV, PcAgent, PcAgentError
from .pc_runner import _document as document_of

#: PC 안에서 쓸 기본 자리(에이전트 root = C:\\Users\\user 기준)
REMOTE_ROOT = "blogauto"
REMOTE_HOME = r"C:\Users\user"
PACKAGE_DIR = "pkg"
JOBS_DIR = "jobs"
DEFAULT_PROFILE = "profile"
DEFAULT_PYTHON = r"blogauto\.venv\Scripts\python.exe"


def pack_package(root: str | Path | None = None) -> bytes:
    """``components`` 패키지를 tar.gz 로 — PC 에 올릴 실행 코드."""
    package_root = Path(root) if root else Path(__file__).resolve().parent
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
    remote_root: str = REMOTE_ROOT
    python: str = DEFAULT_PYTHON
    profile_dir: str = DEFAULT_PROFILE
    home: str = REMOTE_HOME
    channel: str = "chrome"
    headless: bool = False
    viewport: tuple[int, int] = (1272, 860)
    timeout: float = 600
    cookies: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    # -- 경로 --------------------------------------------------------------
    @property
    def package_path(self) -> str:
        return f"{self.remote_root}/{PACKAGE_DIR}"

    def _remote(self, *parts: str) -> str:
        return "/".join([self.remote_root, *parts])

    def _win(self, *parts: str) -> str:
        """PC 절대 경로(백슬래시) — /exec·Playwright 인자는 이 꼴이어야 한다."""
        return "\\".join([self.home.rstrip("\\"), *[part.strip("/\\") for part in parts]])

    @property
    def python_abs(self) -> str:
        return self.python if (len(self.python) > 2 and self.python[1] == ":") else self._win(self.python)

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
            f"target = pathlib.Path(r'{self.package_path}')\n"
            "with tarfile.open(target / 'components.tar.gz') as archive:\n"
            "    archive.extractall(target)\n"
            f"(target / '.sha256').write_text('{digest}', encoding='utf-8')\n"
            "print('ok', len(list(target.rglob('*.py'))))\n"
        )
        result = self.agent.run_python(script, timeout=120)
        if result.get("exit_code") not in (0, None):
            raise PcAgentError(f"패키지 풀기 실패: {result.get('tail') or result.get('stderr')}")
        return {"uploaded": True, "sha256": digest, "files": len(list(Path(__file__).resolve().parent.rglob("*.py")))}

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
        command = f'"{python}" -m components.pc_runner --job "{self._win(job_path)}"'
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
                f"PC 실행 결과를 읽지 못했습니다 (exit={executed.get('exit_code')}, {error}): {str(tail)[-800:]}"
            )
        result["exitCode"] = executed.get("exit_code")
        return result

    def base_job(self, blog_id: str, mode: str) -> dict[str, Any]:
        job = {
            "blog_id": blog_id,
            "mode": mode,
            "profile_dir": self._win(self.remote_root, self.profile_dir),
            "channel": self.channel,
            "headless": self.headless,
            "viewport": list(self.viewport),
        }
        if self.cookies:
            job["cookies"] = list(self.cookies)
        return job

    # -- 확인 --------------------------------------------------------------
    def check(self, blog_id: str = "deongdion") -> dict[str, Any]:
        """PC 크롬으로 편집기를 열어 로그인·브라우저 상태를 본다(글은 쓰지 않는다)."""
        self.sync_package()
        job = self.base_job(blog_id, "check")
        job["screenshot"] = self._win(self.remote_root, JOBS_DIR, "check", "editor.png")
        result = self.run_job(job, "check")
        result["outbound"] = self.agent.outbound_ip()
        return result

    def login(self, blog_id: str = "deongdion", *, wait_seconds: int = 240,
              qr: bool = True, local_shot: str | Path | None = None) -> dict[str, Any]:
        """PC 크롬에 네이버 로그인 한 번을 받아 둔다(사람이 창에서 로그인/QR 승인).

        돌아오는 값의 ``loginShot`` 은 PC 에 생긴 그 창의 그림이다(QR 이면 이것을 폰으로
        찍어 승인하면 된다). ``local_shot`` 을 주면 작업 공간으로 내려받는다.
        """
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

    def publish(
        self,
        document: Mapping[str, Any],
        images: Mapping[str, str | Path] | Sequence[Any] | None = None,
        *,
        blog_id: str = "deongdion",
        title: str = "",
        mode: str = "editor",
        plan: Mapping[str, Any] | None = None,
        stage_options: Mapping[str, Any] | None = None,
        font: str = "nanumgothic",
        dwell_seconds: int = 0,
        job_id: str = "publish",
    ) -> dict[str, Any]:
        """PC 크롬으로 편집기에 문서를 얹는다(기본) 또는 발행한다."""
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
        return result


def agent_from_env(token: str | None = None, base_url: str = DEFAULT_BASE, **kwargs: Any) -> PcAgent:
    return PcAgent(base_url=base_url, token=token or os.environ.get(TOKEN_ENV), **kwargs)


NAVER_COOKIE_ENVS = ("NAVER_NID_AUT", "NAVER_NID_SES")


def cookies_from_env() -> list[dict[str, Any]]:
    """환경변수 → Playwright 쿠키. 둘 다 있을 때만 만든다(로그인 한 번을 건너뛰는 길).

    ``NAVER_NID_AUT``·``NAVER_NID_SES`` 는 저장소에 적지 않는다 — 실행할 때만 넘긴다.
    """
    values = {name: (os.environ.get(name) or "").strip() for name in NAVER_COOKIE_ENVS}
    if not all(values.values()):
        return []
    return [
        {"name": name, "value": value, "domain": ".naver.com", "path": "/",
         "secure": True, "httpOnly": True, "sameSite": "None"}
        for name, value in values.items()
    ]


def check_pc(token: str | None = None, *, blog_id: str = "deongdion",
             remote_root: str = REMOTE_ROOT, **kwargs: Any) -> dict[str, Any]:
    """한 줄 확인 — PC 크롬이 살아 있고 네이버에 로그인돼 있는지."""
    agent = agent_from_env(token)
    pc = PcPublish(agent=agent, remote_root=remote_root, **kwargs)
    return pc.check(blog_id)


def login_pc(token: str | None = None, *, blog_id: str = "deongdion", wait_seconds: int = 240,
             qr: bool = True, local_shot: str | Path | None = None,
             remote_root: str = REMOTE_ROOT, **kwargs: Any) -> dict[str, Any]:
    """PC 크롬 로그인 창을 열어 두고 기다린다 — 사람이 로그인하거나 QR 을 승인한다."""
    agent = agent_from_env(token)
    pc = PcPublish(agent=agent, remote_root=remote_root, **kwargs)
    return pc.login(blog_id, wait_seconds=wait_seconds, qr=qr, local_shot=local_shot)


def publish_on_pc(document: Mapping[str, Any], images: Mapping[str, str | Path] | None = None,
                  *, token: str | None = None, blog_id: str = "deongdion", title: str = "",
                  mode: str = "editor", plan: Mapping[str, Any] | None = None,
                  remote_root: str = REMOTE_ROOT, **kwargs: Any) -> dict[str, Any]:
    """PC 크롬으로 발행(기본은 편집기까지만)."""
    agent = agent_from_env(token)
    pc = PcPublish(agent=agent, remote_root=remote_root, **kwargs)
    return pc.publish(document, images, blog_id=blog_id, title=title, mode=mode, plan=plan)


def main(argv: Iterable[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="pc_publish", description="집 PC 크롬으로 편집기 확인·발행")
    parser.add_argument("--check", action="store_true", help="PC 로그인·브라우저 상태만 확인")
    parser.add_argument("--document", help="doc.json 경로")
    parser.add_argument("--title", default="")
    parser.add_argument("--mode", default="editor", choices=("editor", "draft", "publish", "schedule"))
    parser.add_argument("--blog-id", default="deongdion")
    parser.add_argument("--token", default=None, help=f"PC 토큰(없으면 {TOKEN_ENV})")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.check:
        print(json.dumps(check_pc(args.token, blog_id=args.blog_id), ensure_ascii=False, indent=1))
        return 0
    if not args.document:
        parser.error("--document 또는 --check 가 필요합니다")
    document = json.loads(Path(args.document).read_text(encoding="utf-8"))
    print(json.dumps(publish_on_pc(document, token=args.token, blog_id=args.blog_id,
                                   title=args.title, mode=args.mode),
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
