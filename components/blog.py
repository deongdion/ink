"""High-level client — one :class:`Blog` object bound to a Naver blog session.

    from components import Blog

    blog = Blog()                                  # default session path, blog_id auto-detected
    blog.me()                                      # {"logged_in": True, "blog_id": "...", ...}
    blog.categories()                              # [{"no": "27", "name": "...", "path": "..."}, ...]

    result = blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")
    result = blog.publish(document, mode="publish", category="여행", tags=["여행준비"])

``blog_id`` priority: explicit ``Blog(blog_id=...)`` > cached blog_id tied to the
current session (sibling ``*.meta.json``) > live ``BlogUserInfo.naver`` check.
A small cached metadata file keeps ``blog_id``/``nick_name`` (never cookie values).

Pass ``via_pc=True`` to run the browser part on the user's PC through the PC agent
(``pc_url=`` default ``https://pc.rockp.in``, ``pc_token=`` or ``PC_AGENT_TOKEN``).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import categories as categories_mod
from . import config
from .content.fill import fill as fill_document
from .content import publishform
from .content.registry import BlockRegistry
from .content.theme import Theme
from .content.templates import Template
from .errors import (
    BLOG_ID_MISSING,
    CONTENT_INVALID,
    EXIT_USAGE,
    SESSION_EXPIRED,
    SESSION_MISSING,
    ComponentError,
    bad_request,
)
from .publish import PublishPlan, PublishResult, dialog_plan, publish_document
from .render import preview as preview_module
from .session import SessionError, SessionStore, check_session, has_all_login
from .session import meta as session_meta

LOGIN_COOKIES = ("NID_AUT", "NID_SES")


def _document_of(doc: Any) -> dict[str, Any]:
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
        raise bad_request(CONTENT_INVALID, "문서는 사전(또는 fill() 결과)이어야 합니다")
    inner = doc.get("document")
    if isinstance(inner, Mapping) and "components" in inner:
        doc = inner
    elif "components" not in doc:
        raise bad_request(CONTENT_INVALID, "문서에 components 가 없습니다 — fill() 결과나 문서 JSON 을 주세요")
    return {**dict(doc), "components": list(doc.get("components") or [])}


def _tags(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [tag.strip() for tag in value.split(",") if tag.strip()]
    return [str(tag).strip() for tag in value if str(tag).strip()]


def _plan_summary(plan: PublishPlan) -> dict[str, Any]:
    return {
        "mode": plan.mode,
        "category": plan.category,
        "categoryNo": plan.category_no,
        "categoryParent": plan.category_parent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "scheduleAt": str(plan.schedule_at) if plan.schedule_at else None,
        "dwellSeconds": plan.dwell_seconds,
        "allowMissingImages": plan.allow_missing_images,
    }


def _plan_mapping(plan: PublishPlan) -> dict[str, Any]:
    """Plan → the plain mapping the PC runner job JSON expects."""
    return {
        "category": plan.category,
        "category_no": plan.category_no,
        "category_parent": plan.category_parent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "schedule_at": str(plan.schedule_at) if plan.schedule_at else None,
        "allow_missing_images": plan.allow_missing_images,
    }


def _live_cookies(store: SessionStore, state: Mapping[str, Any]) -> list[dict[str, Any]]:
    cookies = store.cookies_for_playwright(state)
    if has_all_login(cookies):
        return cookies
    raw_names = {str(cookie.get("name")) for cookie in state.get("cookies") or [] if isinstance(cookie, Mapping)}
    if set(LOGIN_COOKIES) <= raw_names:
        raise SessionError(
            "로그인 쿠키가 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
            code=SESSION_EXPIRED,
        )
    raise SessionError(
        "살아 있는 로그인 쿠키(NID_AUT·NID_SES)가 없습니다 — 브라우저에서 다시 로그인해 주세요",
        code=SESSION_MISSING,
    )


def _local_result(result: PublishResult, blog_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = result.to_dict()
    payload["via"] = "local"
    payload["blog_id"] = blog_id
    return payload


def _pc_result(outcome: Mapping[str, Any], blog_id: str) -> dict[str, Any]:
    payload = dict(outcome)
    payload.setdefault("ok", False)
    payload["via"] = "pc"
    payload["blog_id"] = blog_id
    return payload


class Blog:
    """One Naver blog, bound to one session file (or the PC agent with ``via_pc=True``)."""

    def __init__(
        self,
        session_file: str | Path | None = None,
        blog_id: str | None = None,
        *,
        via_pc: bool = False,
        pc_url: str | None = None,
        pc_token: str | None = None,
        pc_channel: str = "chrome",
        pc_headless: bool = False,
    ) -> None:
        self.session_file = str(session_file) if session_file else None
        self.explicit_blog_id = str(blog_id).strip() if blog_id else None
        self.via_pc = bool(via_pc)
        self.pc_url = (pc_url or config.DEFAULT_PC_URL).rstrip("/")
        self.pc_token = pc_token
        self.pc_channel = pc_channel or "chrome"
        self.pc_headless = bool(pc_headless)

    # -- session -----------------------------------------------------------
    @property
    def store(self) -> SessionStore:
        return SessionStore(self.session_file)

    @property
    def session_path(self) -> Path:
        return self.store.path

    def _pc_client(self):
        from .pc.publish import PcPublish, make_agent

        agent = make_agent(self.pc_token, self.pc_url)
        return PcPublish(
            agent=agent,
            channel=self.pc_channel,
            headless=self.pc_headless,
            session_file=self.session_file or "",
        )

    # -- blog id -----------------------------------------------------------
    @property
    def blog_id(self) -> str:
        """Explicit ``blog_id=`` > cached (session-bound) > live session auto-detect."""
        if self.explicit_blog_id:
            return self.explicit_blog_id
        if self.via_pc:
            return self._detect_blog_id_pc()
        return self._detect_blog_id_local()

    def _detect_blog_id_local(self) -> str:
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — Blog(blog_id=...) 로 주거나 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSION_MISSING,
                details={"path": str(store.path)},
            )
        _live_cookies(store, state)
        cached = session_meta.read_meta(store.path, state.get("cookies"))
        if cached and cached.get("blog_id"):
            return str(cached["blog_id"])
        result = check_session(state, path=str(store.path))
        if not result.get("logged_in"):
            raise SessionError(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSION_EXPIRED,
            )
        blog_id = str(result.get("blog_id") or "").strip()
        if not blog_id:
            raise ComponentError(
                "로그인 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(blog_id=...) 로 직접 주세요",
                code=BLOG_ID_MISSING,
                exit_code=EXIT_USAGE,
            )
        session_meta.write_meta(store.path, state, blog_id, result.get("nick_name"))
        return blog_id

    def _pc_session_status(self) -> dict[str, Any]:
        from .pc.publish import session_status_on_pc

        return session_status_on_pc(
            self.pc_token,
            base_url=self.pc_url,
            session_file=self.session_file or None,
            channel=self.pc_channel,
            headless=self.pc_headless,
        )

    def _detect_blog_id_pc(self) -> str:
        status = self._pc_session_status()
        if not status.get("ok"):
            raise SessionError(
                status.get("error") or "PC 세션을 읽지 못했습니다",
                code=status.get("code") or SESSION_MISSING,
            )
        if not status.get("found"):
            raise SessionError(
                "PC에 세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달해 주세요",
                code=SESSION_MISSING,
            )
        if not status.get("hasLogin"):
            raise SessionError(
                "PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSION_EXPIRED,
            )
        checked = status.get("checked") or {}
        if checked.get("loggedIn") is False:
            raise SessionError(
                checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSION_EXPIRED,
            )
        if checked.get("loggedIn") is None:
            raise SessionError(
                checked.get("error") or "PC 세션을 확인하지 못했습니다",
                code=checked.get("code") or SESSION_MISSING,
            )
        blog_id = str(checked.get("blogId") or "").strip()
        if not blog_id:
            raise ComponentError(
                "PC 세션에서 블로그 아이디를 읽지 못했습니다 — Blog(blog_id=...) 로 직접 주세요",
                code=BLOG_ID_MISSING,
                exit_code=EXIT_USAGE,
            )
        return blog_id

    # -- read --------------------------------------------------------------
    def me(self) -> dict[str, Any]:
        """Confirm the login session → ``{logged_in, blog_id, nick_name, http_status, via}``."""
        if self.via_pc:
            status = self._pc_session_status()
            if not status.get("ok"):
                raise SessionError(status.get("error") or "PC 세션을 읽지 못했습니다",
                                   code=status.get("code") or SESSION_MISSING)
            if not status.get("found"):
                raise SessionError("PC에 세션 파일이 없습니다 — 브라우저 확장으로 세션을 전달해 주세요", code=SESSION_MISSING)
            if not status.get("hasLogin"):
                raise SessionError("PC 세션에 살아 있는 로그인 쿠키가 없습니다 — 브라우저에서 다시 로그인해 주세요",
                                   code=SESSION_EXPIRED)
            checked = status.get("checked") or {}
            if not checked.get("loggedIn"):
                raise SessionError(
                    checked.get("error") or "PC 세션 로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                    code=checked.get("code") if checked.get("loggedIn") is None and checked.get("code") else SESSION_EXPIRED,
                )
            return {
                "logged_in": True,
                "blog_id": checked.get("blogId") or self.explicit_blog_id,
                "nick_name": checked.get("nickName"),
                "http_status": 200,
                "via": "pc",
                "session_file": status.get("sessionFile"),
            }
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSION_MISSING,
                details={"path": str(store.path)},
            )
        _live_cookies(store, state)
        result = check_session(state, path=str(store.path))
        if not result.get("logged_in"):
            raise SessionError(
                result.get("reason") or "로그인이 만료됐습니다 — 브라우저에서 다시 로그인해 주세요",
                code=SESSION_EXPIRED,
            )
        if result.get("blog_id"):
            session_meta.write_meta(store.path, state, result["blog_id"], result.get("nick_name"))
        return {
            "logged_in": True,
            "blog_id": result.get("blog_id") or self.explicit_blog_id,
            "nick_name": result.get("nick_name"),
            "http_status": result.get("http_status", 200),
            "via": "local",
            "session_file": str(store.path),
        }

    def categories(self) -> list[dict[str, Any]]:
        """Blog categories as a flat list of dicts (no · name · parent · path · postCount)."""
        blog_id = self.blog_id
        storage_state = None
        try:
            storage_state = self.store.load()
        except SessionError:
            storage_state = None
        data = categories_mod.fetch_categories(blog_id, storage_state=storage_state)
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
        document = _document_of(doc)
        html = preview_module.preview_html(document, theme=theme, title=title)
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
        represent_id: str | None = None,
        allow_url_images: bool = False,
    ) -> dict[str, Any]:
        """Turn a document into the Naver publish-form document (``{"document", "warnings"}``)."""
        document = _document_of(doc)
        upload_map = _uploads_for(document, uploads)
        return publishform.to_publish_document(
            document,
            font=font or publishform.DEFAULT_FONT,
            align=align or publishform.DEFAULT_ALIGN,
            uploads=upload_map or None,
            signs=dict(signs or {}),
            represent_id=represent_id if represent_id is not None else publishform.UNSET,
            allow_url_images=bool(allow_url_images),
        )

    # -- publish -----------------------------------------------------------
    def publish(
        self,
        doc: Any,
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dry_run: bool = False,
        *,
        category_no: str | None = None,
        category_parent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        theme: Theme | str | Mapping[str, Any] | None = None,
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwell_seconds: int = 0,
        allow_missing_images: bool = False,
    ) -> dict[str, Any]:
        """Publish (or dry-run) one document.

        ``mode``: ``editor`` (fill editor only) · ``draft`` · ``publish`` · ``schedule``.
        ``dry_run=True`` returns the plan, dialog values and block summary without opening a browser.
        """
        document = _document_of(doc)
        theme_obj = Theme.load(theme) if theme is not None else None
        if theme_obj is not None:
            document = theme_obj.apply(document)
        plan = PublishPlan(
            mode=mode,
            category=category or "",
            category_no=category_no or "",
            category_parent=category_parent or "",
            tags=_tags(tags),
            visibility=visibility or "",
            schedule_at=schedule,
            dwell_seconds=dwell_seconds,
            allow_missing_images=bool(allow_missing_images),
        )
        dialog = dialog_plan(plan)
        blog_id = self.blog_id
        via = "pc" if self.via_pc else "local"
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "via": via,
                "blog_id": blog_id,
                "mode": mode,
                "plan": _plan_summary(plan),
                "dialog": dialog,
                "images": len(images) if images else 0,
                "blocks": preview_module.summary(document),
                "theme": theme_obj.name if theme_obj is not None else None,
            }
        font_value = font or (theme_obj.font_family if theme_obj is not None else publishform.DEFAULT_FONT)
        align_value = align or (theme_obj.body_align if theme_obj is not None else publishform.DEFAULT_ALIGN)
        if self.via_pc:
            client = self._pc_client()
            client.ensure_receiver()
            outcome = client.publish(
                document,
                images,
                blog_id=blog_id,
                title=title or "",
                mode=mode,
                plan=_plan_mapping(plan),
                font=font_value,
                dwell_seconds=dwell_seconds or 0,
            )
            return _pc_result(outcome, blog_id)
        store = self.store
        state = store.load()
        if not state:
            raise SessionError(
                "세션 파일이 없습니다 — 브라우저 확장·components.session.save() 로 세션을 저장해 주세요",
                code=SESSION_MISSING,
                details={"path": str(store.path)},
            )
        _live_cookies(store, state)
        result = publish_document(
            document,
            blog_id,
            plan,
            images=images,
            storage_state=state,
            headless=headless,
            font=font_value,
            align=align_value,
            title=title or "",
            dwell_seconds=dwell_seconds or 0,
        )
        return _local_result(result, blog_id)

    def post(
        self,
        template: Template | Mapping[str, Any] | str,
        content: Mapping[str, Any],
        mode: str = "draft",
        images: Mapping[str, Any] | Iterable[Any] | None = None,
        category: str | None = None,
        schedule: str | datetime | None = None,
        dry_run: bool = False,
        *,
        theme: Theme | str | Mapping[str, Any] | None = None,
        hook: str | None = None,
        cover: int | None = None,
        image_slots: int = 0,
        drop_links: bool = False,
        represent_id: str | None = None,
        apply_theme: bool = True,
        registry: BlockRegistry | None = None,
        category_no: str | None = None,
        category_parent: str | None = None,
        tags: str | Iterable[str] | None = None,
        visibility: str | None = None,
        title: str = "",
        font: str | None = None,
        align: str | None = None,
        headless: bool = True,
        dwell_seconds: int = 0,
        allow_missing_images: bool = False,
    ) -> dict[str, Any]:
        """Fill a template with content and publish in one call (``fill`` + ``publish``)."""
        if not isinstance(content, Mapping):
            raise bad_request(CONTENT_INVALID, "content 는 사전이어야 합니다")
        theme_obj = Theme.load(theme)
        filled = fill_document(
            template,
            content,
            hook=hook if hook is not None else content.get("hook"),
            cover=cover if cover is not None else int(content.get("cover") or 0),
            theme=theme_obj,
            registry=registry,
            image_slots=image_slots,
            drop_links=drop_links,
            represent_id=represent_id,
            apply_theme=apply_theme,
        )
        published = self.publish(
            filled.document,
            mode=mode,
            images=images,
            category=category,
            schedule=schedule,
            dry_run=dry_run,
            category_no=category_no,
            category_parent=category_parent,
            tags=tags,
            visibility=visibility,
            title=title,
            theme=theme_obj if apply_theme else None,
            font=font,
            align=align,
            headless=headless,
            dwell_seconds=dwell_seconds,
            allow_missing_images=allow_missing_images,
        )
        published.update(
            {
                "document": filled.document,
                "complete": filled.complete,
                "unfilled": filled.unfilled,
                "fill_warnings": filled.warnings,
                "components": len(filled.document.get("components") or []),
            }
        )
        return published


def _uploads_for(document: Mapping[str, Any], uploads: Any) -> dict[str, Any]:
    """Normalize upload records: mapping by src, or a list in document image order."""
    if uploads is None:
        return {}
    if isinstance(uploads, (str, bytes)):
        raise bad_request(CONTENT_INVALID, "uploads 는 사전이거나 목록이어야 합니다")
    if isinstance(uploads, Mapping):
        if "uploads" in uploads and isinstance(uploads["uploads"], (list, Mapping)):
            return _uploads_for(document, uploads["uploads"])
        return {str(key): value for key, value in uploads.items()}
    if isinstance(uploads, Iterable):
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image" and not component.get("hiddenImage")
        ]
        items = [item for item in uploads if isinstance(item, Mapping)]
        by_src = {str(item.get("src") or ""): item for item in items if item.get("src")}
        out: dict[str, Any] = {}
        for src in sources:
            if src in by_src:
                out[src] = by_src[src]
        remaining = [item for item in items if not item.get("src")]
        for src in sources:
            if src not in out and remaining:
                out[src] = remaining.pop(0)
        if remaining:
            raise bad_request(CONTENT_INVALID, f"업로드 기록이 사진보다 많습니다 ({len(remaining)}개 남음)")
        return out
    raise bad_request(CONTENT_INVALID, "uploads 는 사전이거나 목록이어야 합니다")
