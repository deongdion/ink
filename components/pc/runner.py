"""집 PC에서 도는 발행 실행기 — **진짜 크롬 + 한국 집 IP**.

발행 코드는 에이전트(해외 데이터센터)에서 돌지만, 네이버가 보는 접속 IP와 브라우저는
지원 님 집 PC의 것이어야 한다. 이 실행기는 그 PC 안에서 돌며
:class:`components.publish.NaverBlogPublisher` 에 **이미 열린 크롬 페이지**를 넘겨
편집기 조립·발행을 맡는다.

세션은 PC의 세션 파일(그 PC 에서 ``session.save(session.fetch(token=...))`` 로 만든 ``state.json``)에서
읽어 크롬 컨텍스트에 ``add_cookies`` 로 심는다. 세션이 없거나 만료됐으면 편집기를
열기 전에 ``MISSING``/``EXPIRED`` 로 멈춘다(자동 로그인 시도 없음).

    # PC 안에서 (에이전트가 /exec 로 부른다)
    python -m components.pc.runner --job job.json

``job.json``::

    {
      "blogid": "myblog",
      "mode": "check" | "session" | "login" | "editor" | "draft" | "publish" | "schedule",
      "profiledir": "C:\\\\Users\\\\user\\\\blogauto\\\\profile",
      "channel": "chrome",
      "headless": false,
      "title": "글 제목",
      "document": {"components": [...]},
      "images": {"a.jpg": "C:\\\\Users\\\\user\\\\blogauto\\\\jobs\\\\img\\\\a.jpg"},
      "plan": {"categoryno": "37", "category": "여행지 소개 > 대양주",
               "tags": ["..."], "visibility": "public"},
      "stageoptions": {"chunks": 5, "dwellMs": 5200},
      "dwellseconds": 30,
      "result": "C:\\\\Users\\\\user\\\\blogauto\\\\jobs\\\\result.json",
      "screenshot": "C:\\\\Users\\\\user\\\\blogauto\\\\shots\\\\shot.png"
    }

결과(JSON)는 ``--result`` 경로와 표준출력에 함께 적는다. 발행 모드에서 대화상자가
끝까지 가지 않으면 :class:`components.publish.PublishBlocked` 가 나고, 그때는
**발행 단추를 누르지 않은 상태**다.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping

from ..editor import jsbridge
from ..errors import NIL, Fault, EXPIRED, MISSING
from ..publish import (
    URL,
    Publisher,
    Blocked,
    Error as Broken,
    Plan,
)
from ..session import Error, Store, verify, summary, filter, both, wrap
from ..session import meta as meta

FLAGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-features=Translate,OptimizationHints",
]


def unwrap(raw: Any) -> dict[str, Any]:
    """``{"version", "theme", "document": {...}}`` 껍데기와 알맹이를 모두 받는다."""
    document = dict(raw or {"components": []})
    inner = document.get("document")
    if isinstance(inner, Mapping) and "components" in inner:
        document = dict(inner)
    document.setdefault("components", [])
    return document


def plan(job: Mapping[str, Any]) -> Plan:
    raw = dict(job.get("plan") or {})
    return Plan(
        mode=str(job.get("mode") or "editor"),
        category=str(raw.get("category") or ""),
        number=str(raw.get("number") or raw.get("categoryNo") or ""),
        parent=str(raw.get("parent") or ""),
        tags=[str(tag) for tag in raw.get("tags") or []],
        visibility=str(raw.get("visibility") or ""),
        at=raw.get("at"),
        dwell=job.get("dwell"),
        partial=bool(raw.get("partial")),
    )


def vault(job: Mapping[str, Any]) -> Store:
    return Store(job.get("session") or None)


def load(job: Mapping[str, Any]) -> dict[str, Any] | None:
    """job.cookies 가 있으면 그것, 없으면 PC 세션 파일."""
    cookies = job.get("cookies")
    if cookies:
        return wrap([dict(item) for item in cookies if isinstance(item, Mapping)])
    return vault(job).load()


def jar(job: Mapping[str, Any], state: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not state:
        return []
    return filter(state.get("cookies") or [], drop=True)


def launch(job: Mapping[str, Any], cookies: list[dict[str, Any]] | None = None):
    """진짜 크롬(``channel="chrome"``)을 사용자 프로필 디렉터리로 띄운다."""
    from playwright.sync_api import sync_playwright

    profile = str(job.get("profile") or "")
    channel = job.get("channel") or "chrome"
    headless = bool(job.get("headless"))
    viewport = job.get("viewport")
    play = sync_playwright().start()
    kwargs: dict[str, Any] = {
        "headless": headless,
        "args": list(FLAGS),
        "locale": "ko-KR",
        "timezone_id": "Asia/Seoul",
        "ignore_default_args": ["--enable-automation"],
    }
    if viewport:
        kwargs["viewport"] = {"width": int(viewport[0]), "height": int(viewport[1])}
    if profile:
        kwargs["user_data_dir"] = profile
        try:
            context = play.chromium.launch_persistent_context(channel=channel, **kwargs)
        except Exception:  # noqa: BLE001 — 크롬이 없으면 번들 크로미움
            context = play.chromium.launch_persistent_context(**kwargs)
    else:
        browser = play.chromium.launch(channel=channel, headless=headless,
                                       args=list(FLAGS),
                                       ignore_default_args=["--enable-automation"])
        context = browser.new_context(locale="ko-KR", timezone_id="Asia/Seoul")
    context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    if cookies:
        context.add_cookies([dict(item) for item in cookies])
    page = context.pages[0] if context.pages else context.new_page()
    return play, context, page


def login(job: Mapping[str, Any], page: Any, result: dict[str, Any]) -> dict[str, Any]:
    """PC 크롬에 네이버 로그인을 한 번 받아 둔다 — 사람이 직접 로그인한다."""
    import time

    target = "https://nid.naver.com/nidlogin.login?mode=form&url=" + \
        "https%3A%2F%2Fblog.naver.com%2F"
    page.goto(target, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    if job.get("qr", True):
        for label in ("QR 코드 로그인", "QR코드 로그인"):
            try:
                page.get_by_text(label, exact=False).first.click(timeout=3000)
                break
            except Exception:  # noqa: BLE001 — 탭이 없으면 그냥 폼 로그인으로 남는다
                continue
        page.wait_for_timeout(2500)
    shot = job.get("shot")
    if shot:
        try:
            page.screenshot(path=str(shot))
            result["shot"] = str(shot)
        except Exception:  # noqa: BLE001
            pass
    deadline = time.time() + float(job.get("wait") or 240)
    signed = False
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if "blog.naver.com" in page.url and "nidlogin" not in page.url:
            signed = True
            break
        try:
            cookies = page.context.cookies("https://www.naver.com")
        except Exception:  # noqa: BLE001
            cookies = []
        if any(cookie.get("name") == "NID_AUT" and cookie.get("value") for cookie in cookies):
            signed = True
            break
    result.update({"ok": signed, "stage": "login", "signed": signed, "url": page.url})
    if not signed:
        result["code"] = EXPIRED
        result["error"] = "제한 시간 안에 로그인이 끝나지 않았습니다 — PC 앞에서 다시 시도하거나 그 PC 에서 session.save(session.fetch(token=토큰)) 를 실행하세요(README 2장)"
    return result


def session(job: Mapping[str, Any]) -> dict[str, Any]:
    """세션 파일 요약(+ 가능하면 HTTP 로그인 확인) — 값은 싣지 않는다."""
    store = vault(job)
    try:
        state = store.load()
    except Error as error:
        return {"ok": False, "mode": "session", "code": error.code, "error": str(error)}
    brief = summary(state)
    result: dict[str, Any] = {
        "ok": True,
        "mode": "session",
        "found": bool(state),
        "valid": brief["valid"],
        "names": brief["names"],
        "cookies": brief["cookies"],
        "expires": brief["expires"],
        "session": str(store.path),
    }
    if brief["valid"]:
        cached = meta.read(store.path, (state or {}).get("cookies"))
        if cached:
            result["checked"] = {
                "signed": True,
                "blog": cached["id"],
                "nick": cached["nick"],
                "cached": True,
            }
        else:
            try:
                checked = verify(state, path=str(store.path), timeout=10.0)
                result["checked"] = {
                    "signed": checked["signed"],
                    "blog": checked["id"],
                    "nick": checked["nick"],
                }
                if checked["signed"] and checked["id"]:
                    meta.write(store.path, state, checked["id"], checked.get("nick"))
            except Fault as error:
                result["checked"] = {"signed": None, "error": str(error), "code": error.code}
    return result


def run(job: Mapping[str, Any]) -> dict[str, Any]:
    mode = str(job.get("mode") or "editor")
    id = str(job.get("id") or "").strip()
    result: dict[str, Any] = {"ok": False, "mode": mode, "blog": id or None}
    if mode == "session":
        return session(job)
    if not id:
        return {
            "ok": False,
            "mode": mode,
            "code": NIL,
            "stage": "input",
            "error": "블로그 아이디가 필요합니다 — job.blogid 를 주세요",
        }

    cookies: list[dict[str, Any]] = []
    if mode != "login":
        try:
            state = load(job)
        except Error as error:
            result.update({"stage": "session", "code": error.code, "error": str(error)})
            return result
        if not state:
            result.update(
                {
                    "stage": "session",
                    "code": MISSING,
                    "error": "세션 파일이 없습니다 — 그 PC 에서 session.save(session.fetch(token=토큰)) 를 실행하세요(README 2장)",
                }
            )
            return result
        cookies = jar(job, state)
        if not both(cookies):
            result.update(
                {
                    "stage": "session",
                    "code": EXPIRED,
                    "error": "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                }
            )
            return result

    play = context = None
    page = None
    try:
        play, context, page = launch(job, cookies)
        page.goto(URL.format(id=id), wait_until="domcontentloaded",
                  timeout=int(job.get("timeoutms") or 60000))
        page.wait_for_timeout(int(job.get("settle") or 2500))
        result["url"] = page.url
        result["title"] = page.title()
        if "nid.naver.com" in page.url or "nidlogin" in page.url:
            result["stage"] = "login"
            result["code"] = EXPIRED
            result["error"] = (
                "PC 크롬에 네이버 로그인이 없습니다 — PC 크롬에서 로그인하거나 그 PC 에서 session.save(session.fetch(token=토큰)) 를 실행하세요(README 2장)"
            )
            return result
        if mode == "check":
            result.update({
                "ok": True, "stage": "editor",
                "webdriver": page.evaluate("navigator.webdriver"),
                "agent": page.evaluate("navigator.userAgent"),
                "frames": [frame.url for frame in page.frames][:3],
            })
            return result
        if mode == "login":
            return login(job, page, result)

        publisher = Publisher(
            id,
            page=page,
            font=str(job.get("font") or "nanumgothic"),
            options=job.get("options") or {},
            dwell=int(job.get("dwell") or 0),
        )
        publisher.open()
        document = unwrap(job.get("document"))
        images = dict(job.get("images") or {})
        published = publisher.run(
            document,
            plan(job),
            images=images or None,
            title=str(job.get("title") or ""),
            prepare=bool(job.get("prepare", True)),
        )
        result.update(published.dump())
        result["stage"] = "done"
        result["extra"] = publisher.last
        result["profile"] = str(job.get("profile") or "")
        return result
    except Blocked as error:
        result.update({"ok": False, "stage": "blocked", "code": error.code, "error": str(error)})
        return result
    except Broken as error:
        result.update({"ok": False, "stage": "publish", "code": error.code, "error": str(error)})
        return result
    except Fault as error:
        result.update({"ok": False, "stage": "error", "code": error.code, "error": str(error)})
        return result
    except Exception as error:  # noqa: BLE001
        result.update({"ok": False, "stage": "crash", "code": "ERROR", "error": f"{type(error).__name__}: {error}",
                       "traceback": traceback.format_exc()[-2000:]})
        return result
    finally:
        shot = job.get("screenshot")
        try:
            if shot and play is not None and page is not None:
                page.screenshot(path=str(shot))
                result["screenshot"] = str(shot)
        except Exception:  # noqa: BLE001
            pass
        try:
            if context is not None:
                context.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if play is not None:
                play.stop()
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="components.pc.runner", description="집 PC에서 편집기 조립·발행")
    parser.add_argument("--job", default=None, help="작업 JSON 경로")
    parser.add_argument("--result", default=None, help="결과 JSON 경로(작업 JSON 의 result 보다 우선)")
    parser.add_argument("--version", action="store_true", help="브릿지 버전만 출력")
    args = parser.parse_args(argv)
    if args.version:
        print(jsbridge.VERSION)
        return 0
    if not args.job:
        parser.error("--job 이 필요합니다")
    job = json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
    result = run(job)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    target = args.result or job.get("result")
    if target:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_text(text, encoding="utf-8")
    print(text)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
