"""집 PC에서 도는 발행 실행기 — **진짜 크롬 + 한국 집 IP**.

발행 코드는 피클(해외 데이터센터)에서 돌지만, 네이버가 보는 접속 IP와 브라우저는
지원 님 집 PC의 것이어야 한다. 이 실행기는 그 PC 안에서 돌며
:class:`components.publish.NaverBlogPublisher` 에 **이미 열린 크롬 페이지**를 넘겨
편집기 조립·발행을 맡는다.

세션은 PC의 세션 파일(확장 → loopback 수신기가 저장한 ``state.json``)에서
읽어 크롬 컨텍스트에 ``add_cookies`` 로 심는다. 세션이 없거나 만료됐으면 편집기를
열기 전에 ``SESSIONMISSING``/``SESSIONEXPIRED`` 로 멈춘다(자동 로그인 시도 없음).

    # PC 안에서 (피클이 /exec 로 부른다)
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
from ..errors import BLOGIDMISSING, ComponentError, SESSIONEXPIRED, SESSIONMISSING
from ..publish import (
    EDITORURL,
    NaverBlogPublisher,
    PublishBlocked,
    PublishError,
    PublishPlan,
)
from ..session import SessionError, SessionStore, checksession, cookiesummary, filterallowed, hasalllogin, storagestatefromcookies
from ..session import meta as sessionmeta

STEALTHARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-features=Translate,OptimizationHints",
]


def asdocument(raw: Any) -> dict[str, Any]:
    """``{"version", "theme", "document": {...}}`` 껍데기와 알맹이를 모두 받는다."""
    document = dict(raw or {"components": []})
    inner = document.get("document")
    if isinstance(inner, Mapping) and "components" in inner:
        document = dict(inner)
    document.setdefault("components", [])
    return document


def plan(job: Mapping[str, Any]) -> PublishPlan:
    raw = dict(job.get("plan") or {})
    return PublishPlan(
        mode=str(job.get("mode") or "editor"),
        category=str(raw.get("category") or ""),
        categoryno=str(raw.get("categoryno") or raw.get("categoryNo") or ""),
        categoryparent=str(raw.get("categoryparent") or ""),
        tags=[str(tag) for tag in raw.get("tags") or []],
        visibility=str(raw.get("visibility") or ""),
        scheduleat=raw.get("scheduleat"),
        dwellseconds=job.get("dwellseconds"),
        allowmissingimages=bool(raw.get("allowmissingimages")),
    )


def jobstore(job: Mapping[str, Any]) -> SessionStore:
    return SessionStore(job.get("sessionfile") or None)


def sessionstate(job: Mapping[str, Any]) -> dict[str, Any] | None:
    """job.cookies 가 있으면 그것, 없으면 PC 세션 파일."""
    cookies = job.get("cookies")
    if cookies:
        return storagestatefromcookies([dict(item) for item in cookies if isinstance(item, Mapping)])
    return jobstore(job).load()


def sessioncookies(job: Mapping[str, Any], state: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not state:
        return []
    return filterallowed(state.get("cookies") or [], dropexpired=True)


def opencontext(job: Mapping[str, Any], cookies: list[dict[str, Any]] | None = None):
    """진짜 크롬(``channel="chrome"``)을 사용자 프로필 디렉터리로 띄운다."""
    from playwright.sync_api import sync_playwright

    profiledir = str(job.get("profiledir") or "")
    channel = job.get("channel") or "chrome"
    headless = bool(job.get("headless"))
    viewport = job.get("viewport")
    play = sync_playwright().start()
    kwargs: dict[str, Any] = {
        "headless": headless,
        "args": list(STEALTHARGS),
        "locale": "ko-KR",
        "timezone_id": "Asia/Seoul",
        "ignore_default_args": ["--enable-automation"],
    }
    if viewport:
        kwargs["viewport"] = {"width": int(viewport[0]), "height": int(viewport[1])}
    if profiledir:
        kwargs["user_data_dir"] = profiledir
        try:
            context = play.chromium.launch_persistent_context(channel=channel, **kwargs)
        except Exception:  # noqa: BLE001 — 크롬이 없으면 번들 크로미움
            context = play.chromium.launch_persistent_context(**kwargs)
    else:
        browser = play.chromium.launch(channel=channel, headless=headless,
                                       args=list(STEALTHARGS),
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
    shot = job.get("loginshot")
    if shot:
        try:
            page.screenshot(path=str(shot))
            result["loginShot"] = str(shot)
        except Exception:  # noqa: BLE001
            pass
    deadline = time.time() + float(job.get("waitseconds") or 240)
    loggedin = False
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if "blog.naver.com" in page.url and "nidlogin" not in page.url:
            loggedin = True
            break
        try:
            cookies = page.context.cookies("https://www.naver.com")
        except Exception:  # noqa: BLE001
            cookies = []
        if any(cookie.get("name") == "NID_AUT" and cookie.get("value") for cookie in cookies):
            loggedin = True
            break
    result.update({"ok": loggedin, "stage": "login", "loggedIn": loggedin, "url": page.url})
    if not loggedin:
        result["code"] = SESSIONEXPIRED
        result["error"] = "제한 시간 안에 로그인이 끝나지 않았습니다 — PC 앞에서 다시 시도하거나 확장으로 세션을 전달해 주세요"
    return result


def sessionjob(job: Mapping[str, Any]) -> dict[str, Any]:
    """세션 파일 요약(+ 가능하면 HTTP 로그인 확인) — 값은 싣지 않는다."""
    store = jobstore(job)
    try:
        state = store.load()
    except SessionError as error:
        return {"ok": False, "mode": "session", "code": error.code, "error": str(error)}
    summary = cookiesummary(state)
    result: dict[str, Any] = {
        "ok": True,
        "mode": "session",
        "found": bool(state),
        "hasLogin": summary["haslogin"],
        "names": summary["names"],
        "cookies": summary["cookies"],
        "expiresAt": summary["expiresat"],
        "sessionFile": str(store.path),
    }
    if summary["haslogin"]:
        cached = sessionmeta.readmeta(store.path, (state or {}).get("cookies"))
        if cached:
            result["checked"] = {
                "loggedIn": True,
                "blogId": cached["blogid"],
                "nickName": cached["nickname"],
                "cached": True,
            }
        else:
            try:
                checked = checksession(state, path=str(store.path), timeout=10.0)
                result["checked"] = {
                    "loggedIn": checked["loggedin"],
                    "blogId": checked["blogid"],
                    "nickName": checked["nickname"],
                }
                if checked["loggedin"] and checked["blogid"]:
                    sessionmeta.writemeta(store.path, state, checked["blogid"], checked.get("nickname"))
            except ComponentError as error:
                result["checked"] = {"loggedIn": None, "error": str(error), "code": error.code}
    return result


def runjob(job: Mapping[str, Any]) -> dict[str, Any]:
    mode = str(job.get("mode") or "editor")
    blogid = str(job.get("blogid") or "").strip()
    result: dict[str, Any] = {"ok": False, "mode": mode, "blogId": blogid or None}
    if mode == "session":
        return sessionjob(job)
    if not blogid:
        return {
            "ok": False,
            "mode": mode,
            "code": BLOGIDMISSING,
            "stage": "input",
            "error": "블로그 아이디가 필요합니다 — job.blogid 를 주세요",
        }

    cookies: list[dict[str, Any]] = []
    if mode != "login":
        try:
            state = sessionstate(job)
        except SessionError as error:
            result.update({"stage": "session", "code": error.code, "error": str(error)})
            return result
        if not state:
            result.update(
                {
                    "stage": "session",
                    "code": SESSIONMISSING,
                    "error": "세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달해 주세요",
                }
            )
            return result
        cookies = sessioncookies(job, state)
        if not hasalllogin(cookies):
            result.update(
                {
                    "stage": "session",
                    "code": SESSIONEXPIRED,
                    "error": "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                }
            )
            return result

    play = context = None
    page = None
    try:
        play, context, page = opencontext(job, cookies)
        page.goto(EDITORURL.format(blogid=blogid), wait_until="domcontentloaded",
                  timeout=int(job.get("timeoutms") or 60000))
        page.wait_for_timeout(int(job.get("settlems") or 2500))
        result["url"] = page.url
        result["title"] = page.title()
        if "nid.naver.com" in page.url or "nidlogin" in page.url:
            result["stage"] = "login"
            result["code"] = SESSIONEXPIRED
            result["error"] = (
                "PC 크롬에 네이버 로그인이 없습니다 — 브라우저 확장으로 세션을 전달하거나 PC 크롬에서 로그인해 주세요"
            )
            return result
        if mode == "check":
            result.update({
                "ok": True, "stage": "editor",
                "webdriver": page.evaluate("navigator.webdriver"),
                "userAgent": page.evaluate("navigator.userAgent"),
                "frames": [frame.url for frame in page.frames][:3],
            })
            return result
        if mode == "login":
            return login(job, page, result)

        publisher = NaverBlogPublisher(
            blogid,
            page=page,
            font=str(job.get("font") or "nanumgothic"),
            stageoptions=job.get("stageoptions") or {},
            dwellseconds=int(job.get("dwellseconds") or 0),
        )
        publisher.openeditor()
        document = asdocument(job.get("document"))
        images = dict(job.get("images") or {})
        published = publisher.run(
            document,
            plan(job),
            images=images or None,
            title=str(job.get("title") or ""),
            prepare=bool(job.get("prepare", True)),
        )
        result.update(published.todict())
        result["stage"] = "done"
        result["stageDetail"] = publisher.laststage
        result["profile"] = str(job.get("profiledir") or "")
        return result
    except PublishBlocked as error:
        result.update({"ok": False, "stage": "blocked", "code": error.code, "error": str(error)})
        return result
    except PublishError as error:
        result.update({"ok": False, "stage": "publish", "code": error.code, "error": str(error)})
        return result
    except ComponentError as error:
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
    result = runjob(job)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    target = args.result or job.get("result")
    if target:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_text(text, encoding="utf-8")
    print(text)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
