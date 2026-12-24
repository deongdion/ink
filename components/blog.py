"""High-level client — one :class:`Blog` object bound to a Naver blog session.

    from components import Blog

    blog = Blog()                                  # default session path, blogid auto-detected
    blog.me()                                      # {"loggedin": True, "blogid": "...", ...}
    blog.categories()                              # [{"no": "27", "name": "...", "path": "..."}, ...]

    result = blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")
    result = blog.publish(document, mode="publish", category="여행", tags=["여행준비"])

``blogid`` priority: explicit ``Blog(blogid=...)`` > cached blogid tied to the
current session (sibling ``*.meta.json``) > live ``BlogUserInfo.naver`` check.
A small cached metadata file keeps ``blogid``/``nickname`` (never cookie values).

Pass ``viapc=True`` to run the browser part on the user's PC through the PC agent
(``pcurl=`` default ``https://pc.rockp.in``, ``pctoken=`` or ``PC_AGENT_TOKEN``).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import categories as categoriesmod
from . import config
from .content.fill import fill as filldocument
from .content import publishform
from .content.registry import BlockRegistry
from .content.theme import Theme
from .content.templates import Template
from .errors import (
    BLOGIDMISSING,
    CONTENTINVALID,
    EXITUSAGE,
    SESSIONEXPIRED,
    SESSIONMISSING,
    ComponentError,
    badrequest,
)
from .publish import PublishPlan, PublishResult, dialogplan, publishdocument
from .render import preview as previewmodule
from .session import SessionError, SessionStore, checksession, hasalllogin
from .session import meta as sessionmeta

LOGINCOOKIES = ("NID_AUT", "NID_SES")


def documentof(doc: Any) -> dict[str, Any]:
    """Accept a fill result, a document mapping, a wrapper ``{"document": ...}`` or a path."""
    if hasattr(doc, "document") and isinstance(getattr(doc, "document"), Mapping):
        doc = getattr(doc, "document")
    if isinstance(doc, (str, Path)):
        path = Path(doc).expanduser()
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml

            doc = yaml.safe_load(raw)
        else:
            doc = json.loads(raw)
    if not isinstance(doc, Mapping):
        raise badrequest(CONTENTINVALID, "문서는 사전(또는 fill() 결과)이어야 합니다")
    inner = doc.get("document")
    if isinstance(inner, Mapping) and "components" in inner:
        doc = inner
    elif "components" not in doc:
        raise badrequest(CONTENTINVALID, "문서에 components 가 없습니다 — fill() 결과나 문서 JSON 을 주세요")
    return {**dict(doc), "components": list(doc.get("components") or [])}


def taglist(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [tag.strip() for tag in value.split(",") if tag.strip()]
    return [str(tag).strip() for tag in value if str(tag).strip()]


def plansummary(plan: PublishPlan) -> dict[str, Any]:
    return {
        "mode": plan.mode,
        "category": plan.category,
        "categoryNo": plan.categoryno,
        "categoryParent": plan.categoryparent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "scheduleAt": str(plan.scheduleat) if plan.scheduleat else None,
        "dwellSeconds": plan.dwellseconds,
        "allowMissingImages": plan.allowmissingimages,
    }


def planmapping(plan: PublishPlan) -> dict[str, Any]:
    """Plan → the plain mapping the PC runner job JSON expects."""
    return {
        "category": plan.category,
        "categoryno": plan.categoryno,
        "categoryparent": plan.categoryparent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "scheduleat": str(plan.scheduleat) if plan.scheduleat else None,
        "allowmissingimages": plan.allowmissingimages,
    }


def livecookies(store: SessionStore, state: Mapping[str, Any]) -> list[dict[str, Any]]:
    cookies = store.cookiesforplaywright(state)
    if hasalllogin(cookies):
        return cookies
    rawnames = {str(cookie.get("name")) for cookie in state.get("cookies") or [] if isinstance(cookie, Mapping)}
    if set(LOGINCOOKIES) <= rawnames:
        raise SessionError(
            "로그인 쿠키가 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSIONEXPIRED,
        )
    raise SessionError(
        "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인해 주세요",
        code=SESSIONMISSING,
    )


def localresult(result: PublishResult, blogid: str) -> dict[str, Any]:
    payload: dict[str, Any] = result.todict()
    payload["via"] = "local"
    payload["blogid"] = blogid
    return payload


def pcresult(outcome: Mapping[str, Any], blogid: str) -> dict[str, Any]:
    payload = dict(outcome)
    payload.setdefault("ok", False)
    payload["via"] = "pc"
    payload["blogid"] = blogid
    return payload


class Blog:
    """One Naver blog, bound to one session file (or the PC agent with ``viapc=True``)."""

    def __init__(
        self,
        sessionfile: str | Path | None = None,
        blogid: str | None = None,
        *,
        viapc: bool = False,
        pcurl: str | None = None,
        pctoken: str | None = None,
        pcchannel: str = "chrome",
        pcheadless: bool = False,
    ) -> None:
        self.sessionfile = str(sessionfile) if sessionfile else None
        self.explicitblogid = str(blogid).strip() if blogid else None
        self.viapc = bool(viapc)
        self.pcurl = (pcurl or config.DEFAULTPCURL).rstrip("/")
        self.pctoken = pctoken
        self.pcchannel = pcchannel or "chrome"
        self.pcheadless = bool(pcheadless)

    # -- session -----------------------------------------------------------
    @property
    def store(self) -> SessionStore:
        return SessionStore(self.sessionfile)

    @property
    def sessionpath(self) -> Path:
        return self.store.path

    def getpcclient(self):
        from .pc.publish import PcPublish, makeagent

        agent = makeagent(self.pctoken, self.pcurl)
        return PcPublish(
            agent=agent,
            channel=self.pcchannel,
            headless=self.pcheadless,
            sessionfile=self.sessionfile or "",
        )

    # -- blog id -----------------------------------------------------------
    @property
    def blogid(self) -> str:
        """Explicit ``blogid=`` > cached (session-bound) > live session auto-detect."""
        if self.explicitblogid:
            return self.explicitblogid
        if self.viapc:
            return self.detectblogidpc()
        return self.detectblogidlocal()

    def detectblogidlocal(self) -> str:
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — Blog(blogid=...) 로 주거나 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSIONMISSING,
                details={"path": str(store.path)},
            )
        livecookies(store, state)
        cached = sessionmeta.readmeta(store.path, state.get("cookies"))
        if cached and cached.get("blogid"):
            return str(cached["blogid"])
        result = checksession(state, path=str(store.path))
        if not result.get("loggedin"):
            raise SessionError(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSIONEXPIRED,
            )
        blogid = str(result.get("blogid") or "").strip()
        if not blogid:
            raise ComponentError(
                "로그인 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(blogid=...) 로 직접 주세요",
                code=BLOGIDMISSING,
                exitcode=EXITUSAGE,
            )
        sessionmeta.writemeta(store.path, state, blogid, result.get("nickname"))
        return blogid

    def pcsessionstatus(self) -> dict[str, Any]:
        from .pc.publish import sessionstatusonpc

        return sessionstatusonpc(
            self.pctoken,
            baseurl=self.pcurl,
            sessionfile=self.sessionfile or None,
            channel=self.pcchannel,
            headless=self.pcheadless,
        )

    def detectblogidpc(self) -> str:
        status = self.pcsessionstatus()
        if not status.get("ok"):
            raise SessionError(
                status.get("error") or "PC 세션을 읽지 못했습니다",
                code=status.get("code") or SESSIONMISSING,
            )
        if not status.get("found"):
            raise SessionError(
                "PC에 세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달해 주세요",
                code=SESSIONMISSING,
            )
        if not status.get("hasLogin"):
            raise SessionError(
                "PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSIONEXPIRED,
            )
        checked = status.get("checked") or {}
        if checked.get("loggedIn") is False:
            raise SessionError(
                checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSIONEXPIRED,
            )
        if checked.get("loggedIn") is None:
            raise SessionError(
                checked.get("error") or "PC 세션을 확인하지 못했습니다",
                code=checked.get("code") or SESSIONMISSING,
            )
        blogid = str(checked.get("blogId") or "").strip()
        if not blogid:
            raise ComponentError(
                "PC 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(blogid=...) 로 직접 주세요",
                code=BLOGIDMISSING,
                exitcode=EXITUSAGE,
            )
        return blogid

    # -- read --------------------------------------------------------------
    def me(self) -> dict[str, Any]:
        """Confirm the login session → ``{loggedin, blogid, nickname, httpstatus, via}``."""
        if self.viapc:
            status = self.pcsessionstatus()
            if not status.get("ok"):
                raise SessionError(status.get("error") or "PC 세션을 읽지 못했습니다",
                                   code=status.get("code") or SESSIONMISSING)
            if not status.get("found"):
                raise SessionError("PC에 세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달해 주세요", code=SESSIONMISSING)
            if not status.get("hasLogin"):
                raise SessionError("PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                                   code=SESSIONEXPIRED)
            checked = status.get("checked") or {}
            if not checked.get("loggedIn"):
                raise SessionError(
                    checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                    code=checked.get("code") if checked.get("loggedIn") is None and checked.get("code") else SESSIONEXPIRED,
                )
            return {
                "loggedin": True,
                "blogid": checked.get("blogId") or self.explicitblogid,
                "nickname": checked.get("nickName"),
                "httpstatus": 200,
                "via": "pc",
                "sessionfile": status.get("sessionFile"),
            }
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSIONMISSING,
                details={"path": str(store.path)},
            )
        livecookies(store, state)
        result = checksession(state, path=str(store.path))
        if not result.get("loggedin"):
            raise SessionError(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSIONEXPIRED,
            )
        if result.get("blogid"):
            sessionmeta.writemeta(store.path, state, result["blogid"], result.get("nickname"))
        return {
            "loggedin": True,
            "blogid": result.get("blogid") or self.explicitblogid,
            "nickname": result.get("nickname"),
            "httpstatus": result.get("httpstatus", 200),
            "via": "local",
            "sessionfile": str(store.path),
        }

    def categories(self) -> list[dict[str, Any]]:
        """Blog categories as a flat list of dicts (no · name · parent · path · postCount)."""
        blogid = self.blogid
        storagestate = None
        try:
            storagestate = self.store.load()
        except SessionError:
            storagestate = None
        data = categoriesmod.fetchcategories(blogid, storagestate=storagestate)
        return list(data.get("flat") or [])

    # -- local document helpers -------------------------------------------
    def preview(
        self,
        doc: Any,
        out: str | Path | None = None,
        *,
        theme: Theme | str | Mapping[str, Any] | None = None,
        title: str | None = None,
    ) -> str:
        """Render preview HTML (and write it to ``out`` when given). Returns the HTML string."""
        document = documentof(doc)
        html = previewmodule.previewhtml(document, theme=theme, title=title)
        if out:
            target = Path(out).expanduser()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(html, encoding="utf-8")
        return html

    def payload(
        self,
        doc: Any,
        uploads: Mapping[str, Any] | Iterable[Any] | None = None,
        *,
        signs: Mapping[str, Mapping[str, Any]] | None = None,
        font: str | None = None,
        align: str | None = None,
        representid: str | None = None,
        allowurlimages: bool = False,
    ) -> dict[str, Any]:
        """Turn a document into the Naver publish-form document (``{"document", "warnings"}``)."""
        document = documentof(doc)
        uploadmap = uploadsfor(document, uploads)
        return publishform.topublishdocument(
            document,
            font=font or publishform.DEFAULTFONT,
            align=align or publishform.DEFAULTALIGN,
            uploads=uploadmap or None,
            signs=dict(signs or {}),
            representid=representid if representid is not None else publishform.UNSET,
            allowurlimages=bool(allowurlimages),
        )

    # -- publish -----------------------------------------------------------
    def publish(
        self,
        doc: Any,
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dryrun: bool = False,
        *,
        categoryno: str | None = None,
        categoryparent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        theme: Theme | str | Mapping[str, Any] | None = None,
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwellseconds: int = 0,
        allowmissingimages: bool = False,
    ) -> dict[str, Any]:
        """Publish (or dry-run) one document.

        ``mode``: ``editor`` (fill editor only) · ``draft`` · ``publish`` · ``schedule``.
        ``dryrun=True`` returns the plan, dialog values and block summary without opening a browser.
        """
        document = documentof(doc)
        themeobj = Theme.load(theme) if theme is not None else None
        if themeobj is not None:
            document = themeobj.apply(document)
        plan = PublishPlan(
            mode=mode,
            category=category or "",
            categoryno=categoryno or "",
            categoryparent=categoryparent or "",
            tags=taglist(tags),
            visibility=visibility or "",
            scheduleat=schedule,
            dwellseconds=dwellseconds,
            allowmissingimages=bool(allowmissingimages),
        )
        dialog = dialogplan(plan)
        blogid = self.blogid
        via = "pc" if self.viapc else "local"
        if dryrun:
            return {
                "ok": True,
                "dryrun": True,
                "via": via,
                "blogid": blogid,
                "mode": mode,
                "plan": plansummary(plan),
                "dialog": dialog,
                "images": len(images) if images else 0,
                "blocks": previewmodule.summary(document),
                "theme": themeobj.name if themeobj is not None else None,
            }
        fontvalue = font or (themeobj.fontfamily if themeobj is not None else publishform.DEFAULTFONT)
        alignvalue = align or (themeobj.bodyalign if themeobj is not None else publishform.DEFAULTALIGN)
        if self.viapc:
            client = self.getpcclient()
            client.ensurereceiver()
            outcome = client.publish(
                document,
                images,
                blogid=blogid,
                title=title or "",
                mode=mode,
                plan=planmapping(plan),
                font=fontvalue,
                dwellseconds=dwellseconds or 0,
            )
            return pcresult(outcome, blogid)
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSIONMISSING,
                details={"path": str(store.path)},
            )
        livecookies(store, state)
        result = publishdocument(
            document,
            blogid,
            plan,
            images=images,
            storagestate=state,
            headless=headless,
            font=fontvalue,
            align=alignvalue,
            title=title or "",
            dwellseconds=dwellseconds or 0,
        )
        return localresult(result, blogid)

    def post(
        self,
        template: Template | Mapping[str, Any] | str,
        content: Mapping[str, Any],
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dryrun: bool = False,
        *,
        theme: Theme | str | Mapping[str, Any] | None = None,
        hook: str | None = None,
        cover: int | None = None,
        imageslots: int = 0,
        droplinks: bool = False,
        representid: str | None = None,
        applytheme: bool = True,
        registry: BlockRegistry | None = None,
        categoryno: str | None = None,
        categoryparent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwellseconds: int = 0,
        allowmissingimages: bool = False,
    ) -> dict[str, Any]:
        """Fill a template with content and publish in one call (``fill`` + ``publish``)."""
        if not isinstance(content, Mapping):
            raise badrequest(CONTENTINVALID, "content 는 사전이어야 합니다")
        themeobj = Theme.load(theme)
        filled = filldocument(
            template,
            content,
            hook=hook if hook is not None else content.get("hook"),
            cover=cover if cover is not None else int(content.get("cover") or 0),
            theme=themeobj,
            registry=registry,
            imageslots=imageslots,
            droplinks=droplinks,
            representid=representid,
            applytheme=applytheme,
        )
        published = self.publish(
            filled.document,
            mode=mode,
            images=images,
            category=category,
            schedule=schedule,
            dryrun=dryrun,
            categoryno=categoryno,
            categoryparent=categoryparent,
            tags=tags,
            visibility=visibility,
            title=title,
            theme=themeobj if applytheme else None,
            font=font,
            align=align,
            headless=headless,
            dwellseconds=dwellseconds,
            allowmissingimages=allowmissingimages,
        )
        published.update(
            {
                "document": filled.document,
                "complete": filled.complete,
                "unfilled": filled.unfilled,
                "fillwarnings": filled.warnings,
                "components": len(filled.document.get("components") or []),
            }
        )
        return published


def uploadsfor(document: Mapping[str, Any], uploads: Any) -> dict[str, Any]:
    """Normalize upload records: mapping by src, or a list in document image order."""
    if uploads is None:
        return {}
    if isinstance(uploads, (str, bytes)):
        raise badrequest(CONTENTINVALID, "uploads 는 사전이거나 목록이어야 합니다")
    if isinstance(uploads, Mapping):
        if "uploads" in uploads and isinstance(uploads["uploads"], (list, Mapping)):
            return uploadsfor(document, uploads["uploads"])
        return {str(key): value for key, value in uploads.items()}
    if isinstance(uploads, Iterable):
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image" and not component.get("hiddenImage")
        ]
        items = [item for item in uploads if isinstance(item, Mapping)]
        bysrc = {str(item.get("src") or ""): item for item in items if item.get("src")}
        out: dict[str, Any] = {}
        for src in sources:
            if src in bysrc:
                out[src] = bysrc[src]
        remaining = [item for item in items if not item.get("src")]
        for src in sources:
            if src not in out and remaining:
                out[src] = remaining.pop(0)
        if remaining:
            raise badrequest(CONTENTINVALID, f"업로드 기록이 사진보다 많습니다 ({len(remaining)}개 남음)")
        return out
    raise badrequest(CONTENTINVALID, "uploads 는 사전이거나 목록이어야 합니다")
