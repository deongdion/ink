"""발행 명령 — payload · publish · post(생성+발행 한 번에)."""

from __future__ import annotations

import argparse
from typing import Any, Mapping

from ... import config
from ...content import publishform
from ...content.fill import fill as fill_document
from ...content.theme import Theme
from ...errors import (
    CONTENT_INVALID,
    PUBLISH_BLOCKED,
    ComponentError,
    bad_request,
)
from ...publish import PublishPlan, dialog_plan, publish_document
from ...render import preview
from ...session import parse_cookie_header
from ..common import (
    add_registry_args,
    add_theme_args,
    emit,
    load_document,
    normalize_images,
    normalize_uploads,
    read_data,
    registry_from_args,
    theme_from_args,
    write_json,
)

BLOCK_EXIT_CODES = ("PUBLISH_BLOCKED", "IMAGE_MISSING", "IMAGE_UPLOAD_FAILED", "VISIBILITY_NOT_FOUND", "CATEGORY_NOT_FOUND")


def _plan_from_args(args: argparse.Namespace, *, mode: str | None = None) -> PublishPlan:
    return PublishPlan(
        mode=mode or args.mode,
        category=args.category or "",
        category_no=args.category_no or "",
        category_parent=args.category_parent or "",
        tags=[tag.strip() for tag in (args.tags or "").split(",") if tag.strip()],
        visibility=args.visibility or "",
        schedule_at=args.at,
        dwell_seconds=getattr(args, "dwell", None),
        allow_missing_images=bool(getattr(args, "allow_missing_images", False)),
    )


def _plan_mapping(plan: PublishPlan) -> dict[str, Any]:
    return {
        "category": plan.category,
        "category_no": plan.category_no,
        "category_parent": plan.category_parent,
        "tags": list(plan.tags),
        "visibility": plan.visibility,
        "schedule_at": str(plan.schedule_at) if plan.schedule_at else None,
        "allow_missing_images": plan.allow_missing_images,
    }


def cmd_payload(args: argparse.Namespace) -> int:
    document = load_document(args.document)
    uploads = normalize_uploads(document, read_data(args.uploads)) if args.uploads else {}
    signs = read_data(args.signs) or {}
    if not isinstance(signs, Mapping):
        raise bad_request(CONTENT_INVALID, "signs 는 사전이어야 합니다")
    result = publishform.to_publish_document(
        document,
        font=args.font,
        align=args.align,
        uploads=uploads,
        signs=signs,
        represent_id=args.represent if args.represent else publishform.UNSET,
    )
    written = write_json(result, args.out) if args.out else None
    return emit({"ok": True, "out": written, "components": len(result["document"]["components"]), "payload": result if not args.out else None})


def cmd_publish(args: argparse.Namespace) -> int:
    settings = config.settings()
    blog_id = settings.require_blog_id(args.blog_id)
    document = load_document(args.document)
    theme = theme_from_args(args)
    document = theme.apply(document)
    plan = _plan_from_args(args)
    dialog = dialog_plan(plan)
    images = normalize_images(document, read_data(args.images)) if args.images else None
    if args.dry_run:
        return emit(
            {
                "ok": True,
                "dryRun": True,
                "blogId": blog_id,
                "plan": {**plan.__dict__, "schedule_at": str(plan.schedule_at) if plan.schedule_at else None},
                "dialog": dialog,
                "images": len(images) if images else 0,
                "blocks": preview.summary(document),
                "theme": theme.name,
            }
        )
    result = publish_document(
        document,
        blog_id,
        plan,
        images=images,
        storage_state=args.storage_state,
        cookies=parse_cookie_header(args.cookie) if args.cookie else None,
        headless=not args.headed,
        font=theme.font_family,
        align=theme.body_align,
        title=args.title or "",
        dwell_seconds=args.dwell or 0,
    )
    payload = {"ok": result.ok, **result.to_dict()}
    if args.out:
        write_json(payload, args.out)
    return emit(payload, 0 if result.ok else 1)


def cmd_post(args: argparse.Namespace) -> int:
    """템플릿+콘텐츠로 문서를 만들고 한 번에 발행(기본은 편집기까지만)."""
    settings = config.settings()
    registry = registry_from_args(args)
    theme = theme_from_args(args)
    content = read_data(args.content)
    if not isinstance(content, Mapping):
        raise bad_request(CONTENT_INVALID, "콘텐츠 파일이 사전이 아닙니다")
    result = fill_document(
        args.template,
        content,
        hook=args.hook or content.get("hook"),
        cover=args.cover if args.cover is not None else int(content.get("cover") or 0),
        theme=theme,
        registry=registry,
        image_slots=args.image_slots,
        drop_links=args.drop_links,
        apply_theme=not args.no_theme,
    )
    document = result.document
    written = None
    if args.out:
        written = write_json(
            {
                "document": document,
                "slotById": result.slot_by_id,
                "samples": result.samples_by_id,
                "unfilled": result.unfilled,
                "warnings": result.warnings,
            },
            args.out,
        )
    if args.preview:
        preview.write_preview(document, args.preview, theme=theme)
    base: dict[str, Any] = {
        "complete": result.complete,
        "unfilled": result.unfilled,
        "warnings": result.warnings,
        "components": len(document.get("components") or []),
        "out": written,
        "preview": str(args.preview) if args.preview else None,
    }
    if args.strict and not result.complete:
        return emit(
            {
                "ok": False,
                "code": CONTENT_INVALID,
                "error": "빈 자리가 있어 strict 로 멈췄습니다",
                "details": {"unfilled": result.unfilled},
                **base,
            },
            2,
        )
    plan = _plan_from_args(args)
    dialog = dialog_plan(plan)
    images = read_data(args.images) if args.images else None
    if args.dry_run:
        return emit(
            {
                "ok": True,
                "dryRun": True,
                "mode": plan.mode,
                "via": "pc" if args.via_pc else "local",
                "blogId": args.blog_id or settings.blog_id or None,
                "dialog": dialog,
                "blocks": preview.summary(document),
                "theme": theme.name,
                "document": document if not args.out else None,
                **base,
            }
        )
    blog_id = settings.require_blog_id(args.blog_id)
    if args.via_pc:
        from ...pc.publish import publish_on_pc

        result_pc = publish_on_pc(
            document,
            images,
            token=args.token,
            blog_id=blog_id,
            title=args.title or "",
            mode=plan.mode,
            plan=_plan_mapping(plan),
            font=theme.font_family,
            dwell_seconds=args.dwell or 0,
            remote_root=args.remote_root,
        )
        ok = bool(result_pc.get("ok"))
        payload: dict[str, Any] = {
            "ok": ok,
            "mode": plan.mode,
            "via": "pc",
            "blogId": blog_id,
            "result": result_pc,
            **base,
        }
        if not ok:
            payload["code"] = result_pc.get("code") or "PC_JOB_FAILED"
            payload["error"] = result_pc.get("error") or "PC 발행이 실패했습니다"
            code = 3 if payload["code"] in BLOCK_EXIT_CODES else 1
            return emit(payload, code)
        return emit(payload)

    published = publish_document(
        document,
        blog_id,
        plan,
        images=images,
        headless=not args.headed,
        font=theme.font_family,
        align=theme.body_align,
        title=args.title or "",
        dwell_seconds=args.dwell or 0,
    )
    payload = {"ok": published.ok, "via": "local", "blogId": blog_id, **published.to_dict(), **base}
    return emit(payload, 0 if published.ok else 1)


def add_parsers(sub: Any) -> None:
    payload_parser = sub.add_parser("payload", help="발행 폼 문서 만들기")
    payload_parser.add_argument("--document", required=True)
    payload_parser.add_argument("--uploads", help="업로드 기록 JSON (사전 또는 사진 순서 목록)")
    payload_parser.add_argument("--signs", help="oglink 응답 JSON")
    payload_parser.add_argument("--font", default="nanumgothic")
    payload_parser.add_argument("--align", default="left")
    payload_parser.add_argument("--represent", help="대표 이미지 블럭 id")
    payload_parser.add_argument("--out")
    payload_parser.set_defaults(func=cmd_payload)

    publish_parser = sub.add_parser("publish", help="Playwright 로 발행 (로컬)")
    publish_parser.add_argument("--document", required=True)
    publish_parser.add_argument("--blog-id", default=None, help="내 블로그 아이디 (없으면 NB_BLOG_ID 환경변수)")
    publish_parser.add_argument("--mode", choices=("editor", "draft", "publish", "schedule"), default="draft")
    publish_parser.add_argument("--category")
    publish_parser.add_argument("--category-no")
    publish_parser.add_argument("--category-parent")
    publish_parser.add_argument("--tags", help="쉼표로 구분")
    publish_parser.add_argument("--visibility", help="public|neighbor|mutual|private")
    publish_parser.add_argument("--at", help="예약 시각 'YYYY-MM-DD HH:MM'")
    publish_parser.add_argument("--images", help="{문서 src: 경로/URL} 또는 사진 순서 목록")
    publish_parser.add_argument("--storage-state", help="storage_state.json")
    publish_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=... (수동 fallback)")
    publish_parser.add_argument("--title")
    publish_parser.add_argument("--headless", dest="headed", action="store_false")
    publish_parser.add_argument("--headed", dest="headed", action="store_true")
    publish_parser.set_defaults(headed=False)
    publish_parser.add_argument("--dwell", type=int, default=0, help="발행 전 머무는 초")
    publish_parser.add_argument("--allow-missing-images", action="store_true")
    publish_parser.add_argument("--dry-run", action="store_true", help="브라우저를 열지 않고 계획만 확인")
    publish_parser.add_argument("--out")
    add_theme_args(publish_parser)
    publish_parser.set_defaults(func=cmd_publish)

    post_parser = sub.add_parser("post", help="템플릿+콘텐츠로 문서를 만들어 한 번에 발행(기본 편집기까지)")
    post_parser.add_argument("--template", required=True)
    post_parser.add_argument("--content", required=True, help="콘텐츠 YAML/JSON 또는 -")
    post_parser.add_argument("--images", help="발행할 사진 {문서 src: 경로} 또는 사진 순서 목록 JSON/YAML")
    post_parser.add_argument("--out", help="만든 doc.json 저장 경로")
    post_parser.add_argument("--preview", metavar="HTML", help="미리보기 HTML 도 함께 쓰기")
    post_parser.add_argument("--hook")
    post_parser.add_argument("--cover", type=int, default=None)
    post_parser.add_argument("--image-slots", type=int, default=0)
    post_parser.add_argument("--drop-links", action="store_true")
    post_parser.add_argument("--no-theme", action="store_true", help="테마 색·정렬을 입히지 않는다")
    post_parser.add_argument("--strict", action="store_true")
    post_parser.add_argument("--mode", choices=("editor", "draft", "publish", "schedule"), default="editor")
    post_parser.add_argument("--via-pc", dest="via_pc", action="store_true", help="집 PC 크롬으로 발행")
    post_parser.add_argument("--blog-id", default=None)
    post_parser.add_argument("--title", default="")
    post_parser.add_argument("--category")
    post_parser.add_argument("--category-no")
    post_parser.add_argument("--category-parent")
    post_parser.add_argument("--tags")
    post_parser.add_argument("--visibility")
    post_parser.add_argument("--at")
    post_parser.add_argument("--dwell", type=int, default=0)
    post_parser.add_argument("--allow-missing-images", action="store_true")
    post_parser.add_argument("--headless", dest="headed", action="store_false")
    post_parser.add_argument("--headed", dest="headed", action="store_true")
    post_parser.set_defaults(headed=False)
    post_parser.add_argument("--dry-run", action="store_true")
    post_parser.add_argument("--token", default=None, help="PC 토큰(--via-pc)")
    post_parser.add_argument("--remote-root", default=None, help="PC 작업 폴더(--via-pc)")
    add_theme_args(post_parser)
    add_registry_args(post_parser)
    post_parser.set_defaults(func=cmd_post)
