"""콘텐츠 명령 — blocks · template · fill · preview · theme · bridge-js · example."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

from ... import __version__
from ...content.fill import document_from_template, fill as fill_document
from ...content.templates import Template, list_templates, templates_dir
from ...content.theme import PRESETS, Theme, load_theme, parse_override
from ...editor import jsbridge
from ...errors import CONTENT_INVALID, ComponentError, bad_request
from ...render import preview
from ..common import (
    add_registry_args,
    add_theme_args,
    emit,
    fail,
    read_data,
    registry_from_args,
    theme_from_args,
    write_json,
)


def cmd_blocks(args: argparse.Namespace) -> int:
    registry = registry_from_args(args)
    if args.show:
        entry = registry.entry(args.show)
        return emit(
            {
                "ok": True,
                "name": entry.name,
                "kind": entry.kind,
                "description": entry.description,
                "aliases": list(entry.aliases),
                "definition": entry.definition if entry.kind == "preset" else None,
            }
        )
    return emit({"ok": True, "blocks": registry.describe(), "templatesDir": str(templates_dir())})


def cmd_template(args: argparse.Namespace) -> int:
    registry = registry_from_args(args)
    action = args.template_action
    if action == "list":
        return emit({"ok": True, "templates": list_templates(), "dir": str(templates_dir())})
    if action == "path":
        return emit({"ok": True, "dir": str(templates_dir())})
    if action == "show":
        template = Template.load(args.name)
        return emit({"ok": True, "template": template.to_mapping(), "slots": template.slots, "problems": template.validate(registry)})
    if action == "validate":
        out = []
        for target in args.names:
            template = Template.load(target)
            out.append({"name": template.name, "problems": template.validate(registry), "slots": template.slots})
        ok = all(not item["problems"] for item in out)
        return emit({"ok": ok, "templates": out, **({} if ok else {"code": "TEMPLATE_INVALID"})}, 0 if ok else 2)
    if action == "save":
        data = read_data(args.file)
        if not isinstance(data, Mapping):
            raise bad_request(CONTENT_INVALID, "템플릿 파일이 사전이 아닙니다")
        template = Template.from_mapping(data)
        path = template.save(args.out)
        return emit({"ok": True, "path": str(path), "template": template.to_mapping()})
    if action == "build":
        theme = theme_from_args(args)
        layout = document_from_template(
            args.name,
            image_slots=args.image_slots,
            drop_links=args.drop_links,
            registry=registry,
            theme=theme,
        )
        written = write_json({"document": layout.document, "slotById": layout.slot_by_id}, args.out) if args.out else None
        return emit(
            {
                "ok": True,
                "out": written,
                "components": len(layout.document["components"]),
                "slots": list(layout.slot_by_id.values()),
                "document": layout.document if not args.out else None,
            }
        )
    return fail("알 수 없는 template 동작", 2, error_code="USAGE_ERROR")


def cmd_fill(args: argparse.Namespace) -> int:
    registry = registry_from_args(args)
    theme = theme_from_args(args)
    content = read_data(args.content)
    if not isinstance(content, Mapping):
        raise bad_request(CONTENT_INVALID, "콘텐츠 파일이 사전이 아닙니다")
    result = fill_document(
        args.template,
        content,
        images=read_data(args.images) if args.images else None,
        hook=args.hook or content.get("hook"),
        cover=args.cover if args.cover is not None else int(content.get("cover") or 0),
        theme=theme,
        registry=registry,
        image_slots=args.image_slots,
        drop_links=args.drop_links,
        apply_theme=not args.no_theme,
    )
    written = write_json(
        {
            "document": result.document,
            "slotById": result.slot_by_id,
            "samples": result.samples_by_id,
            "unfilled": result.unfilled,
            "warnings": result.warnings,
        },
        args.out,
    ) if args.out else None
    if args.preview:
        preview.write_preview(result.document, args.preview, theme=theme)
    ok = result.complete or not args.strict
    payload: dict[str, Any] = {
        "ok": ok,
        "out": written,
        "complete": result.complete,
        "unfilled": result.unfilled,
        "warnings": result.warnings,
        "samples": result.samples_by_id,
        "document": result.document if not args.out else None,
    }
    if not ok:
        payload.update({"code": CONTENT_INVALID, "error": "빈 자리가 있어 strict 로 멈췄습니다", "details": {"unfilled": result.unfilled}})
    return emit(payload, 0 if ok else 2)


def cmd_preview(args: argparse.Namespace) -> int:
    document = _load_document(args.document)
    theme = theme_from_args(args)
    path = preview.write_preview(document, args.out, theme=theme, title=args.title)
    return emit({"ok": True, "path": path, "blocks": preview.summary(document)})


def cmd_bridge(args: argparse.Namespace) -> int:
    document = _load_document(args.document) if args.document else None
    payload = read_data(args.payload) if args.payload else None
    uploads = read_data(args.uploads) if args.uploads else None
    signs = read_data(args.signs) or {}
    images = read_data(args.images) if args.images else None
    plan = read_data(args.plan) if args.plan else None
    files = jsbridge.export_bridge(
        args.out,
        document,
        payload=payload,
        uploads=uploads,
        signs=signs,
        font=args.font,
        align=args.align,
        title=args.title,
        plan=plan,
        images=images,
    )
    return emit(
        {
            "ok": True,
            "files": [str(path) for path in files],
            "payload": bool(payload or uploads),
            "dialog": bool(plan),
        }
    )


def cmd_theme(args: argparse.Namespace) -> int:
    action = args.theme_action
    if action == "list":
        return emit({"ok": True, "themes": [{"name": name, "description": PRESETS[name].get("description", "")} for name in PRESETS]})
    if action == "show":
        theme = load_theme(args.name, parse_override(args.theme_override))
        return emit({"ok": True, "theme": theme.to_dict()})
    if action == "export":
        theme = load_theme(args.name)
        path = theme.save(args.out)
        return emit({"ok": True, "path": str(path), "theme": theme.to_dict()})
    return fail("알 수 없는 theme 동작", 2, error_code="USAGE_ERROR")


def cmd_example(args: argparse.Namespace) -> int:
    """예시 콘텐츠·테마·템플릿·커스텀 블럭 정의를 한 폴더에 쓴다."""
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parents[3] / "examples"
    if source.is_dir():
        import shutil

        for item in sorted(source.iterdir()):
            if item.is_file():
                shutil.copyfile(item, folder / item.name)
    else:  # 설치본(wheel)에는 examples 가 없다 — 최소 예시를 만든다
        _write_fallback_examples(folder)
    return emit(
        {
            "ok": True,
            "out": str(folder),
            "files": sorted(path.name for path in folder.iterdir() if path.is_file()),
            "next": "nbblog fill --template template.yaml --content content.yaml --out doc.json --preview preview.html",
        }
    )


def _write_fallback_examples(folder: Path) -> None:
    import yaml

    content = {
        "title": "예시 글 제목",
        "texts": ["첫 칸 본문", "둘째 칸 본문"],
        "hashtags": ["여행준비", "기내반입"],
        "images": [[{"url": "./photo.jpg", "width": 1200, "height": 800}]],
    }
    (folder / "content.yaml").write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (folder / "theme.yaml").write_text(Theme.default().to_yaml(), encoding="utf-8")
    Template.load("review").save(folder / "template.yaml")
    (folder / "images.sample.json").write_text(
        json.dumps({"https://picsum.photos/1200/800": "./photo.jpg"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _load_document(path: str) -> dict[str, Any]:
    from ..common import load_document

    return load_document(path)


def add_parsers(sub: Any) -> None:
    blocks_parser = sub.add_parser("blocks", help="블럭·프리셋 목록")
    blocks_parser.add_argument("--show", metavar="NAME", help="블럭 하나 자세히")
    add_registry_args(blocks_parser)
    blocks_parser.set_defaults(func=cmd_blocks)

    template_parser = sub.add_parser("template", help="템플릿 목록·보기·만들기·저장·검사")
    template_sub = template_parser.add_subparsers(dest="template_action", required=True)
    template_sub.add_parser("list", help="템플릿 목록").set_defaults(func=cmd_template)
    template_sub.add_parser("path", help="사용자 템플릿 폴더").set_defaults(func=cmd_template)
    show = template_sub.add_parser("show", help="템플릿 정의 보기")
    show.add_argument("name")
    add_registry_args(show)
    show.set_defaults(func=cmd_template)
    validate = template_sub.add_parser("validate", help="템플릿 검사")
    validate.add_argument("names", nargs="+")
    add_registry_args(validate)
    validate.set_defaults(func=cmd_template)
    save = template_sub.add_parser("save", help="템플릿 파일 저장")
    save.add_argument("file")
    save.add_argument("--out", help="저장 경로(없으면 사용자 템플릿 폴더)")
    save.set_defaults(func=cmd_template)
    build = template_sub.add_parser("build", help="빈 문서 만들기")
    build.add_argument("name")
    build.add_argument("--out")
    build.add_argument("--image-slots", type=int, default=0)
    build.add_argument("--drop-links", action="store_true")
    add_theme_args(build)
    add_registry_args(build)
    build.set_defaults(func=cmd_template)

    fill_parser = sub.add_parser("fill", help="템플릿 + 콘텐츠 → 문서")
    fill_parser.add_argument("--template", required=True)
    fill_parser.add_argument("--content", required=True, help="콘텐츠 YAML/JSON 또는 -")
    fill_parser.add_argument("--images", help="사진 입력(콘텐츠 사전의 images 또는 파일 경로)")
    fill_parser.add_argument("--out")
    fill_parser.add_argument("--hook", help="썸네일 문구")
    fill_parser.add_argument("--cover", type=int, default=None, help="문구를 얹을 사진 칸(0부터)")
    fill_parser.add_argument("--image-slots", type=int, default=0)
    fill_parser.add_argument("--drop-links", action="store_true")
    fill_parser.add_argument("--no-theme", action="store_true", help="테마 색·정렬을 입히지 않는다")
    fill_parser.add_argument("--preview", metavar="HTML", help="미리보기 HTML 도 함께 쓰기")
    fill_parser.add_argument("--strict", action="store_true", help="빈 자리가 있으면 실패(exit 2)")
    add_theme_args(fill_parser)
    add_registry_args(fill_parser)
    fill_parser.set_defaults(func=cmd_fill)

    preview_parser = sub.add_parser("preview", help="미리보기 HTML")
    preview_parser.add_argument("--document", required=True)
    preview_parser.add_argument("--out", required=True)
    preview_parser.add_argument("--title")
    add_theme_args(preview_parser)
    preview_parser.set_defaults(func=cmd_preview)

    bridge_parser = sub.add_parser("bridge-js", help="브라우저 브릿지 파일 묶음")
    bridge_parser.add_argument("--document")
    bridge_parser.add_argument("--payload", help="이미 만든 발행 폼 JSON")
    bridge_parser.add_argument("--uploads", help="업로드 기록 JSON")
    bridge_parser.add_argument("--signs")
    bridge_parser.add_argument("--images", help="붙여넣을 사진 {src: 경로} 또는 목록")
    bridge_parser.add_argument("--plan", help="발행 대화상자 계획 JSON")
    bridge_parser.add_argument("--out", required=True)
    bridge_parser.add_argument("--font", default="nanumgothic")
    bridge_parser.add_argument("--align", default="left")
    bridge_parser.add_argument("--title", default="")
    bridge_parser.set_defaults(func=cmd_bridge)

    theme_parser = sub.add_parser("theme", help="테마 목록·보기·내보내기")
    theme_sub = theme_parser.add_subparsers(dest="theme_action", required=True)
    theme_sub.add_parser("list", help="테마 목록").set_defaults(func=cmd_theme)
    theme_show = theme_sub.add_parser("show", help="테마 값 보기")
    theme_show.add_argument("name", nargs="?", default="default")
    theme_show.add_argument("--theme-override", action="append", metavar="KEY=VALUE")
    theme_show.set_defaults(func=cmd_theme)
    theme_export = theme_sub.add_parser("export", help="테마 YAML/JSON 로 저장")
    theme_export.add_argument("name", nargs="?", default="default")
    theme_export.add_argument("--out", required=True)
    theme_export.set_defaults(func=cmd_theme)

    example_parser = sub.add_parser("example", help="예시 콘텐츠·테마·템플릿 쓰기")
    example_parser.add_argument("--out", default="nbexample")
    example_parser.set_defaults(func=cmd_example)
