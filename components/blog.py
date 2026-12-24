"""High-level client — one :class:`Blog` object bound to a Naver blog session.

    from components import Blog

    blog = Blog()                                  # default session path, blogid auto-detected
    blog.me()                                      # {"loggedin": True, "blogid": "...", ...}
    blog.categories()                              # [{"no": "27", "name": "...", "path": "..."}, ...]

    result = blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")
    result = blog.publish(document, mode="publish", category="여행", tags=["여행준비"])

``blogid`` priority: explicit ``Blog(id=...)`` > cached blogid tied to the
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

from . import categories as cats
from . import config
from .content.fill import fill as fill
from .content import publishform
from .content.registry import Registry
from .content.theme import Theme
from .content.templates import Template
from .errors import (
    NIL,
    CONTENT,
    BAD,
    EXPIRED,
    MISSING,
    Fault,
    bad,
)
from .publish import Plan, Result, dialog, run
from .render import preview as preview
from .session import Error, Store, verify, both
from .session import meta as meta

COOKIES = ("NID_AUT", "NID_SES")


def given(doc: Any) -> dict[str, Any]:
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
        raise bad(CONTENT, "문서는 사전(또는 fill() 결과)이어야 합니다")
    inner = doc.get("document")
    if isinstance(inner, Mapping) and "components" in inner:
        doc = inner
    elif "components" not in doc:
        raise bad(CONTENT, "문서에 components 가 없습니다 — fill() 결과나 문서 JSON 을 주세요")
    return {**dict(doc), "components": list(doc.get("components") or [])}


def split(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [tag.strip() for tag in value.split(",") if tag.strip()]
    return [str(tag).strip() for tag in value if str(tag).strip()]


def summary(plan: Plan) -> dict[str, Any]:
    return {
        "mode": plan.mode,
        "category": plan.category,
        "categoryNo": plan.number,
        "parent": plan.parent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "at": str(plan.at) if plan.at else None,
        "wait": plan.dwell,
        "partial": plan.partial,
    }


def mapping(plan: Plan) -> dict[str, Any]:
    """Plan → the plain mapping the PC runner job JSON expects."""
    return {
        "category": plan.category,
        "number": plan.number,
        "parent": plan.parent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "at": str(plan.at) if plan.at else None,
        "partial": plan.partial,
    }


def cookies(store: Store, state: Mapping[str, Any]) -> list[dict[str, Any]]:
    cookies = store.usable(state)
    if both(cookies):
        return cookies
    names = {str(cookie.get("name")) for cookie in state.get("cookies") or [] if isinstance(cookie, Mapping)}
    if set(COOKIES) <= names:
        raise Error(
            "로그인 쿠키가 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=EXPIRED,
        )
    raise Error(
        "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인해 주세요",
        code=MISSING,
    )


def local(result: Result, id: str) -> dict[str, Any]:
    payload: dict[str, Any] = result.dump()
    payload["via"] = "local"
    payload["id"] = id
    return payload


def pc(outcome: Mapping[str, Any], id: str) -> dict[str, Any]:
    payload = dict(outcome)
    payload.setdefault("ok", False)
    payload["via"] = "pc"
    payload["id"] = id
    return payload


class Blog:
    """One Naver blog, bound to one session file (or the PC agent with ``viapc=True``)."""

    def __init__(
        self,
        session: str | Path | None = None,
        id: str | None = None,
        *,
        pc: bool = False,
        url: str | None = None,
        token: str | None = None,
        channel: str = "chrome",
        headless: bool = False,
    ) -> None:
        self.session = str(session) if session else None
        self.given = str(id).strip() if id else None
        self.pc = bool(pc)
        self.url = (url or config.URL).rstrip("/")
        self.token = token
        self.channel = channel or "chrome"
        self.headless = bool(headless)

    # -- session -----------------------------------------------------------
    @property
    def store(self) -> Store:
        return Store(self.session)

    @property
    def path(self) -> Path:
        return self.store.path

    def getpcclient(self):
        from .pc.publish import Remote, connect

        agent = connect(self.token, self.url)
        return Remote(
            agent=agent,
            channel=self.channel,
            headless=self.headless,
            session=self.session or "",
        )

    # -- blog id -----------------------------------------------------------
    @property
    def id(self) -> str:
        """Explicit ``id=`` > cached (session-bound) > live session auto-detect."""
        if self.given:
            return self.given
        if self.pc:
            return self.remote()
        return self.detect()

    def detect(self) -> str:
        store = self.store
        state = store.load()
        if not state:
            raise Error(
                "세션 파일이 없습니다 — session.save(session.fetch(token=토큰)) 로 받아 저장하세요. 토큰은 확장의 6자리 코드를 session.claim(code) 에 넣어 받습니다(README 2장)",
                code=MISSING,
                details={"path": str(store.path)},
            )
        cookies(store, state)
        cached = meta.read(store.path, state.get("cookies"))
        if cached and cached.get("id"):
            return str(cached["id"])
        result = verify(state, path=str(store.path))
        if not result.get("signed"):
            raise Error(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=EXPIRED,
            )
        id = str(result.get("id") or "").strip()
        if not id:
            raise Fault(
                "로그인 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(id=...) 로 직접 주세요",
                code=NIL,
                exitcode=BAD,
            )
        meta.write(store.path, state, id, result.get("nick"))
        return id

    def probe(self) -> dict[str, Any]:
        from .pc.publish import status

        return status(
            self.token,
            url=self.url,
            session=self.session or None,
            channel=self.channel,
            headless=self.headless,
        )

    def remote(self) -> str:
        status = self.probe()
        if not status.get("ok"):
            raise Error(
                status.get("error") or "PC 세션을 읽지 못했습니다",
                code=status.get("code") or MISSING,
            )
        if not status.get("found"):
            raise Error(
                "PC에 세션 파일이 없습니다 — 그 PC 에서 session.save(session.fetch(token=토큰)) 를 실행하세요(README 2장)",
                code=MISSING,
            )
        if not status.get("valid"):
            raise Error(
                "PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                code=EXPIRED,
            )
        checked = status.get("checked") or {}
        if checked.get("signed") is False:
            raise Error(
                checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=EXPIRED,
            )
        if checked.get("signed") is None:
            raise Error(
                checked.get("error") or "PC 세션을 확인하지 못했습니다",
                code=checked.get("code") or MISSING,
            )
        id = str(checked.get("blog") or "").strip()
        if not id:
            raise Fault(
                "PC 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(id=...) 로 직접 주세요",
                code=NIL,
                exitcode=BAD,
            )
        return id

    # -- read --------------------------------------------------------------
    def me(self) -> dict[str, Any]:
        """Confirm the login session → ``{signed, id, nick, status, via}``."""
        if self.pc:
            status = self.probe()
            if not status.get("ok"):
                raise Error(status.get("error") or "PC 세션을 읽지 못했습니다",
                                   code=status.get("code") or MISSING)
            if not status.get("found"):
                raise Error("PC에 세션 파일이 없습니다 — 그 PC 에서 session.save(session.fetch(token=토큰)) 를 실행하세요(README 2장)", code=MISSING)
            if not status.get("valid"):
                raise Error("PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                                   code=EXPIRED)
            checked = status.get("checked") or {}
            if not checked.get("signed"):
                raise Error(
                    checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                    code=checked.get("code") if checked.get("signed") is None and checked.get("code") else EXPIRED,
                )
            return {
                "signed": True,
                "id": checked.get("blog") or self.given,
                "nick": checked.get("nick"),
                "status": 200,
                "via": "pc",
                "session": status.get("session"),
            }
        store = self.store
        state = store.load()
        if not state:
            raise Error(
                "세션 파일이 없습니다 — session.save(session.fetch(token=토큰)) 로 받아 저장하세요. 토큰은 확장의 6자리 코드를 session.claim(code) 에 넣어 받습니다(README 2장)",
                code=MISSING,
                details={"path": str(store.path)},
            )
        cookies(store, state)
        result = verify(state, path=str(store.path))
        if not result.get("signed"):
            raise Error(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=EXPIRED,
            )
        if result.get("id"):
            meta.write(store.path, state, result["id"], result.get("nick"))
        return {
            "signed": True,
            "id": result.get("id") or self.given,
            "nick": result.get("nick"),
            "status": result.get("status", 200),
            "via": "local",
            "session": str(store.path),
        }

    def categories(self) -> list[dict[str, Any]]:
        """Blog categories as a flat list of dicts (no · name · parent · path · postCount)."""
        id = self.id
        state = None
        try:
            state = self.store.load()
        except Error:
            state = None
        data = cats.fetch(id, state=state)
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
        document = given(doc)
        html = preview.page(document, theme=theme, title=title)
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
        hero: str | None = None,
        external: bool = False,
    ) -> dict[str, Any]:
        """Turn a document into the Naver publish-form document (``{"document", "warnings"}``)."""
        document = given(doc)
        map = match(document, uploads)
        return publishform.build(
            document,
            font=font or publishform.FONT,
            align=align or publishform.ALIGN,
            uploads=map or None,
            signs=dict(signs or {}),
            hero=hero if hero is not None else publishform.NIL,
            external=bool(external),
        )

    # -- publish -----------------------------------------------------------
    def publish(
        self,
        doc: Any,
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dry: bool = False,
        *,
        number: str | None = None,
        parent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        theme: Theme | str | Mapping[str, Any] | None = None,
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwell: int = 0,
        partial: bool = False,
    ) -> dict[str, Any]:
        """Publish (or dry-run) one document.

        ``mode``: ``editor`` (fill editor only) · ``draft`` · ``publish`` · ``schedule``.
        ``dryrun=True`` returns the plan, dialog values and block summary without opening a browser.
        """
        document = given(doc)
        palette = Theme.load(theme) if theme is not None else None
        if palette is not None:
            document = palette.apply(document)
        plan = Plan(
            mode=mode,
            category=category or "",
            number=number or "",
            parent=parent or "",
            tags=split(tags),
            visibility=visibility or "",
            at=schedule,
            dwell=dwell,
            partial=bool(partial),
        )
        form = dialog(plan)
        id = self.id
        via = "pc" if self.pc else "local"
        if dry:
            return {
                "ok": True,
                "dry": True,
                "via": via,
                "id": id,
                "mode": mode,
                "plan": summary(plan),
                "dialog": form,
                "images": len(images) if images else 0,
                "blocks": preview.summary(document),
                "theme": palette.name if palette is not None else None,
            }
        font = font or (palette.font if palette is not None else publishform.FONT)
        justify = align or (palette.text if palette is not None else publishform.ALIGN)
        if self.pc:
            client = self.getpcclient()
            client.receiver()
            outcome = client.publish(
                document,
                images,
                id=id,
                title=title or "",
                mode=mode,
                plan=mapping(plan),
                font=font,
                dwell=dwell or 0,
            )
            return pc(outcome, id)
        store = self.store
        state = store.load()
        if not state:
            raise Error(
                "세션 파일이 없습니다 — session.save(session.fetch(token=토큰)) 로 받아 저장하세요. 토큰은 확장의 6자리 코드를 session.claim(code) 에 넣어 받습니다(README 2장)",
                code=MISSING,
                details={"path": str(store.path)},
            )
        cookies(store, state)
        result = run(
            document,
            id,
            plan,
            images=images,
            state=state,
            headless=headless,
            font=font,
            align=justify,
            title=title or "",
            dwell=dwell or 0,
        )
        return local(result, id)

    def post(
        self,
        template: Template | Mapping[str, Any] | str,
        content: Mapping[str, Any],
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dry: bool = False,
        *,
        theme: Theme | str | Mapping[str, Any] | None = None,
        hook: str | None = None,
        cover: int | None = None,
        slots: int = 0,
        strip: bool = False,
        hero: str | None = None,
        styled: bool = True,
        registry: Registry | None = None,
        number: str | None = None,
        parent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwell: int = 0,
        partial: bool = False,
    ) -> dict[str, Any]:
        """Fill a template with content and publish in one call (``fill`` + ``publish``)."""
        if not isinstance(content, Mapping):
            raise bad(CONTENT, "content 는 사전이어야 합니다")
        palette = Theme.load(theme)
        filled = fill(
            template,
            content,
            hook=hook if hook is not None else content.get("hook"),
            cover=cover if cover is not None else int(content.get("cover") or 0),
            theme=palette,
            registry=registry,
            slots=slots,
            strip=strip,
            hero=hero,
            styled=styled,
        )
        published = self.publish(
            filled.document,
            mode=mode,
            images=images,
            category=category,
            schedule=schedule,
            dry=dry,
            number=number,
            parent=parent,
            tags=tags,
            visibility=visibility,
            title=title,
            theme=palette if styled else None,
            font=font,
            align=align,
            headless=headless,
            dwell=dwell,
            partial=partial,
        )
        published.update(
            {
                "document": filled.document,
                "complete": filled.complete,
                "unfilled": filled.unfilled,
                "notes": filled.warnings,
                "components": len(filled.document.get("components") or []),
            }
        )
        return published


def match(document: Mapping[str, Any], uploads: Any) -> dict[str, Any]:
    """Normalize upload records: mapping by src, or a list in document image order."""
    if uploads is None:
        return {}
    if isinstance(uploads, (str, bytes)):
        raise bad(CONTENT, "uploads 는 사전이거나 목록이어야 합니다")
    if isinstance(uploads, Mapping):
        if "uploads" in uploads and isinstance(uploads["uploads"], (list, Mapping)):
            return match(document, uploads["uploads"])
        return {str(key): value for key, value in uploads.items()}
    if isinstance(uploads, Iterable):
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image" and not component.get("hiddenImage")
        ]
        items = [item for item in uploads if isinstance(item, Mapping)]
        lookup = {str(item.get("src") or ""): item for item in items if item.get("src")}
        out: dict[str, Any] = {}
        for src in sources:
            if src in lookup:
                out[src] = lookup[src]
        remaining = [item for item in items if not item.get("src")]
        for src in sources:
            if src not in out and remaining:
                out[src] = remaining.pop(0)
        if remaining:
            raise bad(CONTENT, f"업로드 기록이 사진보다 많습니다 ({len(remaining)}개 남음)")
        return out
    raise bad(CONTENT, "uploads 는 사전이거나 목록이어야 합니다")
