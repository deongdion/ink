"""명령줄 — 피클이 ``shell`` 에서 JSON 으로 바로 쓰는 도구.

    nbblog blocks
    nbblog template list
    nbblog template build review --out doc.json
    nbblog fill --template review --content content.yaml --out doc.json
    nbblog payload --document doc.json --uploads uploads.json --out payload.json
    nbblog preview --document doc.json --out preview.html
    nbblog bridge-js --document doc.json --out bridge/
    nbblog session import --cookie "NID_AUT=...; NID_SES=..."
    nbblog publish --document doc.json --blog-id myblog --mode draft --images images.json
    nbblog publish --document doc.json --blog-id myblog --mode schedule --at "2026-12-07 09:00" --category 여행
    nbblog categories --blog-id myblog
    nbblog search "여행 준비물" --count 10 --analyze 3
    nbblog analyze https://blog.naver.com/myblog/123456789012
    nbblog analyze --keyword "여행 준비물" --limit 5
    nbblog keyword "여행 준비물" --verify
    nbblog neighbors list --all
    nbblog neighbors posts --rss
    nbblog neighbors add someone another --dry-run

모든 명령은 표준출력에 JSON 한 덩어리를 낸다 — ``ok`` 가 false 면 ``error`` 가 있다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping

from . import __version__, adpost as adpost_mod, analytics, audit as audit_mod, categories as categories_mod, jsbridge, keywords as keywords_mod, neighbors as neighbors_mod, preview, publish, research, session
from .fill import document_from_template, fill as fill_document
from .adpost import AdPostClient, AdPostError
from .analytics import CAError, CAClient, blog_stats
from .browser import BrowserError
from .registry import BlockRegistry, default_registry
from .templates import Template, TemplateError, list_templates, templates_dir
from .theme import PRESETS, Theme, ThemeError, load_theme, parse_override


# ---------------------------------------------------------------------------
# 입출력
# ---------------------------------------------------------------------------


def read_data(path: str | None) -> Any:
    """JSON/YAML 파일 또는 ``-``(표준입력)."""
    if path in (None, ""):
        return None
    if path == "-":
        text = sys.stdin.read()
        return json.loads(text)
    file = Path(path).expanduser()
    raw = file.read_text(encoding="utf-8")
    if file.suffix.lower() in (".yaml", ".yml"):
        import yaml

        return yaml.safe_load(raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        import yaml

        return yaml.safe_load(raw)


def write_json(data: Any, path: str | None) -> str | None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if not path or path == "-":
        print(text)
        return None
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return str(target)


def load_document(path: str) -> dict[str, Any]:
    data = read_data(path)
    if not isinstance(data, Mapping):
        raise ValueError(f"문서 파일이 사전이 아닙니다: {path}")
    if "document" in data and isinstance(data["document"], Mapping):
        return dict(data["document"])
    if "components" not in data:
        raise ValueError("문서에 components 가 없습니다 — fill 결과나 SE 문서 JSON 을 주세요")
    return dict(data)


def emit(payload: Mapping[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def fail(message: str, code: int = 1, **extra: Any) -> int:
    return emit({"ok": False, "error": message, **extra}, code)


def _theme(args: argparse.Namespace) -> Theme:
    overrides = parse_override(getattr(args, "theme_override", None))
    return load_theme(getattr(args, "theme", None), overrides)


def _registry(args: argparse.Namespace) -> BlockRegistry:
    registry = default_registry()
    for path in getattr(args, "registry", None) or []:
        registry.load(path)
    return registry


def _uploads(document: Mapping[str, Any], data: Any) -> dict[str, Any]:
    """업로드 기록 → ``{문서 src: 기록}``. 목록이면 사진 순서대로 붙인다."""
    if data is None:
        return {}
    if isinstance(data, Mapping):
        if "uploads" in data and isinstance(data["uploads"], (list, Mapping)):
            return _uploads(document, data["uploads"])
        return {str(key): value for key, value in data.items()}
    if isinstance(data, list):
        sources = [
            str(component.get("src") or "")
            for component in document.get("components") or []
            if component.get("@ctype") == "image" and not component.get("hiddenImage")
        ]
        out: dict[str, Any] = {}
        free = [item for item in data if isinstance(item, Mapping)]
        by_src = {str(item.get("src") or ""): item for item in free if item.get("src")}
        for src in sources:
            if src in by_src:
                out[src] = by_src[src]
        remaining = [item for item in free if not item.get("src")]
        for src in sources:
            if src not in out and remaining:
                out[src] = remaining.pop(0)
        if remaining:
            raise ValueError(f"업로드 기록이 사진보다 많습니다 ({len(remaining)}개 남음)")
        return out
    raise ValueError("uploads 는 사전이거나 목록이어야 합니다")


def _images(document: Mapping[str, Any], data: Any) -> dict[str, Any] | list[Any] | None:
    if data is None:
        return None
    if isinstance(data, Mapping):
        if "images" in data and isinstance(data["images"], (list, Mapping)):
            return _images(document, data["images"])
        return {str(key): value for key, value in data.items()}
    if isinstance(data, list):
        return data
    raise ValueError("images 는 사전이거나 목록이어야 합니다")


# ---------------------------------------------------------------------------
# 명령
# ---------------------------------------------------------------------------


def cmd_blocks(args: argparse.Namespace) -> int:
    registry = _registry(args)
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
    registry = _registry(args)
    if args.template_action == "list":
        return emit({"ok": True, "templates": list_templates(), "dir": str(templates_dir())})
    if args.template_action == "path":
        return emit({"ok": True, "dir": str(templates_dir())})
    if args.template_action == "show":
        template = Template.load(args.name)
        return emit({"ok": True, "template": template.to_mapping(), "slots": template.slots, "problems": template.validate(registry)})
    if args.template_action == "validate":
        out = []
        for target in args.names:
            template = Template.load(target)
            out.append({"name": template.name, "problems": template.validate(registry), "slots": template.slots})
        return emit({"ok": all(not item["problems"] for item in out), "templates": out})
    if args.template_action == "save":
        data = read_data(args.file)
        if not isinstance(data, Mapping):
            return fail("템플릿 파일이 사전이 아닙니다")
        template = Template.from_mapping(data)
        path = template.save(args.out)
        return emit({"ok": True, "path": str(path), "template": template.to_mapping()})
    if args.template_action == "build":
        theme = _theme(args)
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
    return fail("알 수 없는 template 동작")


def cmd_fill(args: argparse.Namespace) -> int:
    registry = _registry(args)
    theme = _theme(args)
    content = read_data(args.content)
    if not isinstance(content, Mapping):
        return fail("콘텐츠 파일이 사전이 아닙니다")
    result = fill_document(
        args.template,
        content,
        images=_images({}, read_data(args.images)) if args.images else None,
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
    code = 0 if (result.complete or not args.strict) else 2
    return emit(
        {
            "ok": result.complete or not args.strict,
            "out": written,
            "complete": result.complete,
            "unfilled": result.unfilled,
            "warnings": result.warnings,
            "samples": result.samples_by_id,
            "document": result.document if not args.out else None,
        },
        code,
    )


def cmd_payload(args: argparse.Namespace) -> int:
    document = load_document(args.document)
    uploads = _uploads(document, read_data(args.uploads)) if args.uploads else {}
    signs = read_data(args.signs) or {}
    if not isinstance(signs, Mapping):
        return fail("signs 는 사전이어야 합니다")
    result = publishform_payload(document, uploads=uploads, signs=signs, font=args.font, align=args.align, represent=args.represent)
    written = write_json(result, args.out) if args.out else None
    return emit({"ok": True, "out": written, "components": len(result["document"]["components"]), "payload": result if not args.out else None})


def publishform_payload(
    document: Mapping[str, Any],
    *,
    uploads: Mapping[str, Any],
    signs: Mapping[str, Any],
    font: str,
    align: str,
    represent: str | None,
) -> dict[str, Any]:
    from . import publishform

    return publishform.to_publish_document(
        document,
        font=font,
        align=align,
        uploads=uploads,
        signs=signs,
        represent_id=represent if represent else publishform.UNSET,
    )


def cmd_preview(args: argparse.Namespace) -> int:
    document = load_document(args.document)
    theme = _theme(args)
    path = preview.write_preview(document, args.out, theme=theme, title=args.title)
    return emit({"ok": True, "path": path, "blocks": preview.summary(document)})


def cmd_bridge(args: argparse.Namespace) -> int:
    document = load_document(args.document) if args.document else None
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
    if args.theme_action == "list":
        return emit({"ok": True, "themes": [{"name": name, "description": PRESETS[name].get("description", "")} for name in PRESETS]})
    if args.theme_action == "show":
        theme = load_theme(args.name, parse_override(args.theme_override))
        return emit({"ok": True, "theme": theme.to_dict()})
    if args.theme_action == "export":
        theme = load_theme(args.name)
        path = theme.save(args.out)
        return emit({"ok": True, "path": str(path), "theme": theme.to_dict()})
    return fail("알 수 없는 theme 동작")


def cmd_login(args: argparse.Namespace) -> int:
    path = session.login_interactive(args.out, headless=not args.headed, timeout=args.timeout)
    return emit({"ok": True, "path": str(path), "session": session.cookie_summary(session.load_storage_state(path))})


def cmd_session(args: argparse.Namespace) -> int:
    if args.session_action == "import":
        if args.cookie:
            path = session.import_cookie_header(args.cookie, args.out)
        elif args.file:
            state = session.state_from_cookies_file(args.file)
            path = session.save_storage_state(state, args.out)
        else:
            return fail("--cookie 문자열이나 --file 경로가 필요합니다")
        return emit({"ok": True, "path": str(path), "session": session.cookie_summary(session.load_storage_state(path))})
    if args.session_action == "info":
        state = session.load_storage_state(args.storage_state)
        return emit({"ok": True, "found": bool(state), "session": session.cookie_summary(state), "path": str(args.storage_state or session.default_state_path())})
    if args.session_action == "check":
        state = session.load_storage_state(args.storage_state)
        result = session.check_session(state, headless=not args.headed)
        return emit({"ok": bool(result.get("logged_in")), **result})
    return fail("알 수 없는 session 동작")


def cmd_publish(args: argparse.Namespace) -> int:
    if not (args.blog_id or "").strip():
        return fail("--blog-id 가 필요합니다 (또는 NB_BLOG_ID 환경변수에 내 블로그 아이디를 넣으세요)")
    document = load_document(args.document)
    theme = _theme(args)
    document = theme.apply(document)
    plan = publish.PublishPlan(
        mode=args.mode,
        category=args.category or "",
        category_no=args.category_no or "",
        category_parent=args.category_parent or "",
        tags=[tag for tag in (args.tags or "").split(",") if tag.strip()],
        visibility=args.visibility or "",
        schedule_at=args.at,
        dwell_seconds=args.dwell,
        allow_missing_images=args.allow_missing_images,
    )
    try:
        dialog = publish.dialog_plan(plan)
    except ValueError as error:
        return fail(str(error))
    images = _images(document, read_data(args.images)) if args.images else None
    if args.dry_run:
        return emit(
            {
                "ok": True,
                "dryRun": True,
                "blogId": args.blog_id,
                "plan": {**plan.__dict__, "schedule_at": str(plan.schedule_at) if plan.schedule_at else None},
                "dialog": dialog,
                "images": len(images) if images else 0,
                "blocks": preview.summary(document),
                "theme": theme.name,
            }
        )
    result = publish.publish_document(
        document,
        args.blog_id,
        plan,
        images=images,
        storage_state=args.storage_state,
        cookies=session.parse_cookie_header(args.cookie) if args.cookie else None,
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


def cmd_stats(args: argparse.Namespace) -> int:
    """크리에이터 어드바이저 성과 — 조회수·방문자·인기 글·유입 검색어."""
    cookies = session.parse_cookie_header(args.cookie) if args.cookie else None
    try:
        with CAClient(
            storage_state=args.storage_state,
            cookies=cookies,
            headless=not args.headed,
            blog_id=args.blog_id,
        ) as client:
            if args.channels:
                return emit({"ok": True, "channels": client.channels()})
            if args.raw_path:
                params = dict(parse_param(item) for item in args.param or [])
                return emit({"ok": True, "path": args.raw_path, "params": params, "data": client.get(args.raw_path, params)})
            report = blog_stats(
                client,
                interval=args.interval,
                date=args.date,
                days=args.days,
                limit=args.limit,
                include=[item.strip() for item in args.include.split(",") if item.strip()] if args.include else None,
            )
    except (CAError, BrowserError, session.SessionError) as error:
        return fail(str(error), 1, status=getattr(error, "status", None))
    text = analytics.summary_lines(report)
    if args.out:
        write_json({**report, "text": text}, args.out)
    return emit({**report, "text": text})


def parse_param(item: str) -> tuple[str, str]:
    if "=" not in item:
        raise ValueError(f"--param 은 key=value 꼴입니다: {item!r}")
    key, value = item.split("=", 1)
    return key.strip(), value.strip()


def cmd_adpost(args: argparse.Namespace) -> int:
    """애드포스트 — 예상 수익·노출·클릭·CTR·매체."""
    cookies = session.parse_cookie_header(args.cookie) if args.cookie else None
    try:
        with AdPostClient(
            storage_state=args.storage_state,
            cookies=cookies,
            headless=not args.headed,
        ) as client:
            if args.report == "media":
                data = {"ok": True, "media": client.media()}
            elif args.report == "sales":
                data = {"ok": True, **client.sales(args.start, args.end)}
            elif args.report == "revenue":
                data = {"ok": True, **client.revenue(args.start, args.end)}
            elif args.report == "payment":
                data = {"ok": True, **client.payment(args.start, args.end)}
            elif args.report == "table":
                data = {"ok": True, **client.report_table(args.table_of or "revenue")}
            else:
                data = client.summary(args.start, args.end)
                data["text"] = adpost_mod.summary_lines(data)
    except (AdPostError, BrowserError, session.SessionError) as error:
        return fail(str(error), 1, status=getattr(error, "status", None))
    if args.out:
        write_json(data, args.out)
    return emit(data)


def cmd_categories(args: argparse.Namespace) -> int:
    """블로그 카테고리 — 번호·부모·글 수까지."""
    if not (args.blog_id or "").strip():
        return fail("--blog-id 가 필요합니다 (또는 NB_BLOG_ID 환경변수에 내 블로그 아이디를 넣으세요)")
    try:
        data = categories_mod.fetch_categories(
            args.blog_id,
            storage_state=args.storage_state,
            cookie=args.cookie,
        )
    except categories_mod.CategoryError as error:
        return fail(str(error), 1, status=error.status)
    payload = {"ok": True, **data, "text": categories_mod.summary_lines(data)}
    if args.out:
        write_json(payload, args.out)
    return emit(payload)


def cmd_search(args: argparse.Namespace) -> int:
    """블로그 글 검색 — 원하면 상위 N개를 바로 분석한다."""
    try:
        found = research.search_blogs(
            args.keyword,
            page=args.page,
            count=args.count,
            order=args.order,
            start_date=args.start_date or "",
            end_date=args.end_date or "",
            mode=args.mode,
        )
    except research.SearchError as error:
        return fail(str(error), 1, status=error.status)
    data: dict[str, Any] = {"ok": True, **found}
    if args.analyze:
        targets = [item["url"] for item in found["items"][: max(1, args.analyze)]]
        batch = research.analyze_posts(targets)
        data["analysis"] = batch
        data["summary"] = research.summarize(batch["posts"])
        data["text"] = research.summary_lines({"keyword": args.keyword, "summary": data["summary"]})
    if args.out:
        write_json(data, args.out)
    return emit(data)


def cmd_analyze(args: argparse.Namespace) -> int:
    """글 하나 또는 검색어 묶음 — 구조·디자인·템플릿 슬롯."""
    cookie = args.cookie
    try:
        if args.keyword:
            report: dict[str, Any] = research.analyze_search(
                args.keyword,
                limit=args.limit,
                order=args.order,
                mode=args.mode,
                storage_state=args.storage_state,
                cookie=cookie,
                include_text=args.text,
            )
            report["text"] = research.summary_lines(report)
        elif args.target:
            batch = research.analyze_posts(
                args.target,
                storage_state=args.storage_state,
                cookie=cookie,
                include_text=args.text,
            )
            report = {**batch["posts"][0]} if len(batch["posts"]) == 1 else {"ok": True, **batch}
        else:
            return fail("글 주소나 --keyword 중 하나가 필요합니다", 2)
    except research.SearchError as error:
        return fail(str(error), 1, status=error.status)
    if args.out:
        write_json(report, args.out)
    return emit(report, 0 if report.get("ok") else 1)


def cmd_audit(args: argparse.Namespace) -> int:
    """발행 전 글 품질·SEO 진단 — 네트워크 없이 로컬 판정."""
    content = read_data(args.content)
    document = read_data(args.document)
    if not content and not document:
        return fail("--content 또는 --document 가 필요합니다.", 2)
    if content and isinstance(content, dict):
        meta = content.get("content") if isinstance(content.get("content"), dict) else content
        title = args.title or meta.get("title")
        if title:
            meta = {**meta, "title": title}
        content = meta
    result = audit_mod.audit(content, document, keyword=args.keyword or "")
    payload = {"ok": result["ok"], **result, "text": audit_mod.summary_lines(result)}
    if args.out:
        write_json(payload, args.out)
    return emit(payload, code=0 if result["ok"] else 3)


def cmd_keyword(args: argparse.Namespace) -> int:
    """씨앗 키워드를 넓히고, ``--verify`` 면 문서 수·상위 글 품질로 검증한다."""
    extra: list[str] = []
    for word in args.with_word or []:
        extra.extend(part for part in str(word).split(",") if part)
    try:
        result = keywords_mod.expand(args.seeds, extra_words=extra, limit=args.limit)
    except keywords_mod.NetError as error:
        return fail(str(error), 1)
    except ValueError as error:
        return fail(str(error), 2)
    payload: dict[str, Any] = {**result, "text": keywords_mod.summary_lines(result)}
    if getattr(args, "verify", False):
        verified: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        for seed in result["seeds"]:
            try:
                verified.append(
                    keywords_mod.verify_keyword(seed, limit=args.verify_limit, mode=args.mode)
                )
            except (research.SearchError, keywords_mod.NetError, ValueError) as error:
                failures.append({"keyword": seed, "error": str(error)})
        payload["verified"] = verified
        if failures:
            payload["verifyErrors"] = failures
        lines = list(payload["text"])
        for item in verified:
            lines.append("")
            lines.extend(keywords_mod.verify_summary_lines(item))
        for item in failures:
            lines.append(f"- 검증 실패 {item['keyword']}: {item['error']}")
        payload["text"] = lines
        payload["ok"] = bool(verified) or not failures
        if args.out:
            write_json(payload, args.out)
        return emit(payload, 0 if payload["ok"] else 1)
    if args.out:
        write_json(payload, args.out)
    return emit(payload)


def cmd_neighbors(args: argparse.Namespace) -> int:
    """서로이웃 — 내 이웃·받은 신청·이웃 새 글, 그리고 신청·수락·거절."""
    action = args.neighbors_action
    if action == "requests" and not (args.blog_id or "").strip():
        return fail("--blog-id 가 필요합니다 (또는 NB_BLOG_ID 환경변수에 내 블로그 아이디를 넣으세요)")
    common: dict[str, Any] = {"storage_state": args.storage_state, "cookie": args.cookie}
    try:
        if action == "list":
            if args.all:
                data = neighbors_mod.fetch_all_buddies(
                    count=args.count, group_id=args.group_id, search=args.search or "", **common
                )
            else:
                data = neighbors_mod.fetch_buddies(
                    page=args.page,
                    count=args.count,
                    group_id=args.group_id,
                    search=args.search or "",
                    **common,
                )
            payload: dict[str, Any] = {"ok": True, "kind": "list", **data}
        elif action == "groups":
            payload = {"ok": True, "kind": "groups", **neighbors_mod.fetch_groups(**common)}
        elif action == "requests":
            payload = {"ok": True, "kind": "requests", **neighbors_mod.fetch_pending_requests(args.blog_id, **common)}
            try:
                payload["invites"] = neighbors_mod.fetch_invite_count(**common)
            except neighbors_mod.NeighborError:
                payload["invites"] = None
        elif action == "posts":
            blogs = [item for item in (args.blogs or "").split(",") if item.strip()]
            if args.rss or blogs:
                if not blogs:
                    buddies = neighbors_mod.fetch_all_buddies(count=100, **common)["buddies"]
                    blogs = [buddy["blogId"] for buddy in buddies[: max(1, args.max_neighbors)]]
                data = neighbors_mod.collect_rss_posts(blogs, per_blog=args.per_blog)
            else:
                data = neighbors_mod.fetch_posts(page=args.page, group_id=args.group_id, **common)
            payload = {"ok": True, "kind": "posts", **data}
        elif action in ("add", "accept"):
            worker = neighbors_mod.send_requests if action == "add" else neighbors_mod.accept_requests
            data = worker(
                args.targets,
                limit=args.limit,
                dry_run=args.dry_run,
                delay=args.delay,
                state=args.state,
                **common,
            )
            payload = {**data, "text": neighbors_mod.summary_lines(data)}
            if args.out:
                write_json(payload, args.out)
            return emit(payload, 0 if payload.get("ok") else 1)
        elif action == "reject":
            if args.dry_run:
                data = neighbors_mod.reject_requests(
                    args.targets, session=None, dry_run=True, blog_id=args.blog_id, state=args.state
                )
            else:
                from .browser import BrowserSession

                with BrowserSession(
                    storage_state=args.storage_state,
                    cookies=session.parse_cookie_header(args.cookie) if args.cookie else None,
                    headless=not args.headed,
                ) as browser:
                    data = neighbors_mod.reject_requests(
                        args.targets,
                        session=browser,
                        blog_id=args.blog_id,
                        delay=args.delay,
                        state=args.state,
                    )
            payload = {**data, "text": neighbors_mod.summary_lines(data)}
            if args.out:
                write_json(payload, args.out)
            return emit(payload, 0 if payload.get("ok") else 1)
        else:
            return fail("알 수 없는 neighbors 동작")
    except neighbors_mod.NeighborError as error:
        return fail(str(error), 1, status=error.status)
    payload["text"] = neighbors_mod.summary_lines(payload)
    if args.out:
        write_json(payload, args.out)
    return emit(payload)


def cmd_example(args: argparse.Namespace) -> int:
    """예시 콘텐츠·테마·템플릿·커스텀 블럭 정의를 한 폴더에 쓴다."""
    import yaml

    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    content = {
        "title": "예시 글 제목",
        "texts": [
            "여행 준비에서 가장 헷갈리는 것이 기내 반입 규정이에요.\n이 글에서는 자주 문제가 되는 물건을 종류별로 정리했어요.",
            "국제선은 액체류를 용기 하나당 100ml 이하로만 기내에 가져갈 수 있어요.\n투명 지퍼백 한 장에 담아 꺼내기 쉽게 준비하세요.",
            "보조배터리는 반드시 기내에 가져가야 하고 위탁수하물에는 넣을 수 없어요.",
            "자주 가져가는 물건을 기내와 위탁으로 나눠 표로 정리했어요.",
            "결국 핵심은 출발 전에 이용할 항공사의 안내를 한 번 더 확인하는 거예요.",
            "궁금한 점은 댓글로 남겨 주세요.",
        ],
        "quotes": [{"text": "출발 전 항공사 안내 한 번만 더 확인하면 대부분의 문제는 피할 수 있어요.", "style": "default_center"}],
        "tables": [[["항목", "기내", "위탁"], ["액체류", "100ml 이하", "가능"], ["보조배터리", "가능", "불가"]]],
        "inlineLinks": [{"text": "항공사별 기내 규정 확인하기", "url": "https://example.com/airline", "at": "tail"}],
        "hashtags": ["여행준비", "기내반입", "보조배터리"],
        "images": [
            [{"url": "./photo.jpg", "width": 1200, "height": 800}],
            [{"url": "./photo-2.jpg", "width": 1200, "height": 800}],
        ],
        "textStyle": {"headingNumber": "0"},
    }
    (folder / "content.yaml").write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (folder / "theme.yaml").write_text(Theme.default().to_yaml(), encoding="utf-8")
    Template.load("review").save(folder / "template.yaml")
    (folder / "blocks.yaml").write_text(
        yaml.safe_dump(
            {
                "blocks": {
                    "cta_box": {
                        "description": "가운데 굵은 문구 + 안내 박스",
                        "blocks": [
                            {"type": "text", "text": "{text}", "align": "center", "style": {"bold": True}},
                            {"type": "quote", "layout": "default_center", "from": "note"},
                        ],
                    }
                }
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (folder / "images.sample.json").write_text(
        json.dumps({"https://picsum.photos/1200/800": "./photo.jpg"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (folder / "plan.sample.json").write_text(
        json.dumps(
            {
                "category": "여행",
                "tags": ["여행준비", "기내반입"],
                "visibility": "public",
                "date": "2099. 01. 02",
                "hour": "09",
                "minute": "00",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (folder / "uploads.sample.json").write_text(
        json.dumps(
            {
                "./photo.jpg": {
                    "url": "https://blogfiles.pstatic.net/example/photo.jpg",
                    "path": "photo.jpg",
                    "domain": "https://blogfiles.pstatic.net",
                    "fileName": "photo.jpg",
                    "width": 1200,
                    "height": 800,
                    "originalWidth": 1200,
                    "originalHeight": 800,
                    "fileSize": 123456,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return emit(
        {
            "ok": True,
            "out": str(folder),
            "files": sorted(path.name for path in folder.iterdir()),
            "next": "nbblog fill --template template.yaml --content content.yaml --out doc.json --preview preview.html",
        }
    )


def cmd_mcp(args: argparse.Namespace) -> int:
    from . import mcpserver

    return mcpserver.main()


def cmd_sanitize(args: argparse.Namespace) -> int:
    """사진 후처리 — AI 지문·고정 규격·메타 흔적을 지운다."""
    from . import image_sanitize as images

    if args.report:
        return emit({"ok": True, "signature": images.strippable_signature(args.report)})
    if not args.source:
        raise ValueError("--in 이 필요합니다")
    if args.kind == "thumb" or len(args.source) == 1:
        rows = [
            images.sanitize_file(src, args.out, kind=args.kind,
                                 seed=None if args.seed is None else args.seed + index).to_dict()
            for index, src in enumerate(args.source)
        ]
    else:
        rows = [item.to_dict() for item in images.sanitize_post(
            args.source, args.out, thumb_index=0, seed=args.seed)]
    return emit({"ok": True, "out": str(args.out), "images": rows})


def cmd_pc(args: argparse.Namespace) -> int:
    """집 PC(진짜 크롬·한국 IP)로 확인·발행."""
    from . import pc_publish

    if args.check:
        return emit({"ok": True, "check": pc_publish.check_pc(
            args.token, blog_id=args.blog_id, remote_root=args.remote_root)})
    if args.login:
        return emit({"ok": True, "login": pc_publish.login_pc(
            args.token, blog_id=args.blog_id, wait_seconds=args.wait,
            local_shot=args.shot, remote_root=args.remote_root)})
    if not args.document:
        raise ValueError("--document 또는 --check 가 필요합니다")
    document = read_data(args.document)
    result = pc_publish.publish_on_pc(
        document, args.images or None, token=args.token, blog_id=args.blog_id, title=args.title,
        mode=args.mode, remote_root=args.remote_root)
    return emit({"ok": bool(result.get("ok")), "result": result}, 0 if result.get("ok") else 1)


# ---------------------------------------------------------------------------
# 파서
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nbblog",
        description="네이버 블로그 스마트에디터 ONE 블럭 컴포넌트 · 템플릿 · 채우기 · 발행 (PC·크롬 확장 불필요)",
    )
    parser.add_argument("--version", action="version", version=f"nbcomponents {__version__}")

    def theme_args(sub: argparse.ArgumentParser, *, default: str | None = "default") -> None:
        sub.add_argument("--theme", default=default, help="default | classic | 테마 YAML/JSON 경로")
        sub.add_argument("--theme-override", action="append", metavar="KEY=VALUE", help="테마 값 하나 바꾸기")

    def registry_args(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--registry", action="append", metavar="FILE", help="커스텀 블럭 정의 YAML/JSON")

    sub = parser.add_subparsers(dest="command", required=True)

    blocks_parser = sub.add_parser("blocks", help="블럭·프리셋 목록")
    blocks_parser.add_argument("--show", metavar="NAME", help="블럭 하나 자세히")
    registry_args(blocks_parser)
    blocks_parser.set_defaults(func=cmd_blocks)

    template_parser = sub.add_parser("template", help="템플릿 목록·보기·만들기·저장·검사")
    template_sub = template_parser.add_subparsers(dest="template_action", required=True)
    template_sub.add_parser("list", help="템플릿 목록").set_defaults(func=cmd_template)
    template_sub.add_parser("path", help="사용자 템플릿 폴더").set_defaults(func=cmd_template)
    show = template_sub.add_parser("show", help="템플릿 정의 보기")
    show.add_argument("name")
    registry_args(show)
    show.set_defaults(func=cmd_template)
    validate = template_sub.add_parser("validate", help="템플릿 검사")
    validate.add_argument("names", nargs="+")
    registry_args(validate)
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
    theme_args(build)
    registry_args(build)
    build.set_defaults(func=cmd_template)

    fill_parser = sub.add_parser("fill", help="템플릿 + 콘텐츠 → 문서")
    fill_parser.add_argument("--template", required=True)
    fill_parser.add_argument("--content", required=True, help="콘텐츠 YAML/JSON 또는 -")
    fill_parser.add_argument("--images", help="사진 {src: 경로} 또는 목록")
    fill_parser.add_argument("--out")
    fill_parser.add_argument("--hook", help="썸네일 문구")
    fill_parser.add_argument("--cover", type=int, default=None, help="문구를 얹을 사진 칸(0부터)")
    fill_parser.add_argument("--image-slots", type=int, default=0)
    fill_parser.add_argument("--drop-links", action="store_true")
    fill_parser.add_argument("--no-theme", action="store_true", help="테마 색·정렬을 입히지 않는다")
    fill_parser.add_argument("--preview", metavar="HTML", help="미리보기 HTML 도 함께 쓰기")
    fill_parser.add_argument("--strict", action="store_true", help="빈 자리가 있으면 실패(exit 2)")
    theme_args(fill_parser)
    registry_args(fill_parser)
    fill_parser.set_defaults(func=cmd_fill)

    payload_parser = sub.add_parser("payload", help="발행 폼 문서 만들기")
    payload_parser.add_argument("--document", required=True)
    payload_parser.add_argument("--uploads", help="업로드 기록 JSON (사전 또는 사진 순서 목록)")
    payload_parser.add_argument("--signs", help="oglink 응답 JSON")
    payload_parser.add_argument("--font", default="nanumgothic")
    payload_parser.add_argument("--align", default="left")
    payload_parser.add_argument("--represent", help="대표 이미지 블럭 id")
    payload_parser.add_argument("--out")
    payload_parser.set_defaults(func=cmd_payload)

    preview_parser = sub.add_parser("preview", help="미리보기 HTML")
    preview_parser.add_argument("--document", required=True)
    preview_parser.add_argument("--out", required=True)
    preview_parser.add_argument("--title")
    theme_args(preview_parser)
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

    login_parser = sub.add_parser("login", help="브라우저로 로그인하고 세션 저장")
    login_parser.add_argument("--out")
    login_parser.add_argument("--headed", action="store_true", help="화면 있는 브라우저를 연다")
    login_parser.add_argument("--timeout", type=int, default=300)
    login_parser.set_defaults(func=cmd_login)

    session_parser = sub.add_parser("session", help="로그인 세션 가져오기·확인")
    session_sub = session_parser.add_subparsers(dest="session_action", required=True)
    import_parser = session_sub.add_parser("import", help="쿠키 문자열에서 세션 저장")
    import_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
    import_parser.add_argument("--file", help="쿠키 문자열이 든 파일")
    import_parser.add_argument("--out")
    import_parser.set_defaults(func=cmd_session)
    info_parser = session_sub.add_parser("info", help="세션 파일 요약(값은 안 보여준다)")
    info_parser.add_argument("--storage-state")
    info_parser.set_defaults(func=cmd_session)
    check_parser = session_sub.add_parser("check", help="실제로 로그인되는지 확인")
    check_parser.add_argument("--storage-state")
    check_parser.add_argument("--headed", action="store_true")
    check_parser.set_defaults(func=cmd_session)

    publish_parser = sub.add_parser("publish", help="Playwright 로 발행 (PC·확장 불필요)")
    publish_parser.add_argument("--document", required=True)
    publish_parser.add_argument("--blog-id", default=os.environ.get("NB_BLOG_ID"), help="내 블로그 아이디 (없으면 NB_BLOG_ID 환경변수)")
    publish_parser.add_argument("--mode", choices=("editor", "draft", "publish", "schedule"), default="draft")
    publish_parser.add_argument("--category")
    publish_parser.add_argument("--category-no")
    publish_parser.add_argument("--category-parent")
    publish_parser.add_argument("--tags", help="쉼표로 구분")
    publish_parser.add_argument("--visibility", help="public|neighbor|mutual|private")
    publish_parser.add_argument("--at", help="예약 시각 'YYYY-MM-DD HH:MM'")
    publish_parser.add_argument("--images", help="{문서 src: 경로/URL} 또는 사진 순서 목록")
    publish_parser.add_argument("--storage-state", help="storage_state.json")
    publish_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
    publish_parser.add_argument("--title")
    publish_parser.add_argument("--headless", dest="headed", action="store_false")
    publish_parser.add_argument("--headed", dest="headed", action="store_true")
    publish_parser.set_defaults(headed=False)
    publish_parser.add_argument("--dwell", type=int, default=0, help="발행 전 머무는 초(네이버 부하·차단 완화)")
    publish_parser.add_argument("--allow-missing-images", action="store_true")
    publish_parser.add_argument("--dry-run", action="store_true", help="브라우저를 열지 않고 계획만 확인")
    publish_parser.add_argument("--out")
    theme_args(publish_parser)
    publish_parser.set_defaults(func=cmd_publish)

    stats_parser = sub.add_parser("stats", help="블로그 성과 (크리에이터 어드바이저)")
    stats_parser.add_argument("--interval", choices=("day", "week", "month"), default="day")
    stats_parser.add_argument("--date", help="기준일 YYYY-MM-DD (없으면 최근 집계일)")
    stats_parser.add_argument("--days", type=int, default=7, help="기간 길이(일/주/월 단위)")
    stats_parser.add_argument("--limit", type=int, default=20)
    stats_parser.add_argument("--include", help="views,visitors,popular,keywords,referrers,demographics,devices,hours")
    stats_parser.add_argument("--blog-id", default=os.environ.get("NB_BLOG_ID"))
    stats_parser.add_argument("--storage-state")
    stats_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
    stats_parser.add_argument("--headed", action="store_true")
    stats_parser.add_argument("--channels", action="store_true", help="채널 목록만")
    stats_parser.add_argument("--raw-path", help="원시 호출 경로 예: /integrated-analysis/view-count")
    stats_parser.add_argument("--param", action="append", metavar="KEY=VALUE")
    stats_parser.add_argument("--out")
    stats_parser.set_defaults(func=cmd_stats)

    adpost_parser = sub.add_parser("adpost", help="애드포스트 성과 — 수익·노출·클릭·CTR")
    adpost_parser.add_argument("--start", help="YYYY-MM-DD")
    adpost_parser.add_argument("--end", help="YYYY-MM-DD")
    adpost_parser.add_argument("--report", choices=("summary", "sales", "revenue", "media", "payment", "table"), default="summary")
    adpost_parser.add_argument("--table-of", choices=("revenue", "sales", "payment"), default="revenue")
    adpost_parser.add_argument("--storage-state")
    adpost_parser.add_argument("--cookie")
    adpost_parser.add_argument("--headed", action="store_true")
    adpost_parser.add_argument("--out")
    adpost_parser.set_defaults(func=cmd_adpost)

    categories_parser = sub.add_parser("categories", help="블로그 카테고리 목록 — 부모·글 수까지")
    categories_parser.add_argument("--blog-id", default=os.environ.get("NB_BLOG_ID"), help="내 블로그 아이디 (없으면 NB_BLOG_ID 환경변수)")
    categories_parser.add_argument("--storage-state", help="비공개·이웃공개 블로그용 세션")
    categories_parser.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
    categories_parser.add_argument("--out")
    categories_parser.set_defaults(func=cmd_categories)

    search_parser = sub.add_parser("search", help="블로그 글 검색 (제목·주소·요약)")
    search_parser.add_argument("keyword")
    search_parser.add_argument("--page", type=int, default=1)
    search_parser.add_argument("--count", type=int, default=10)
    search_parser.add_argument("--order", choices=("sim", "recentdate"), default="sim")
    search_parser.add_argument("--start-date", dest="start_date", help="YYYY-MM-DD")
    search_parser.add_argument("--end-date", dest="end_date", help="YYYY-MM-DD")
    search_parser.add_argument("--mode", choices=("auto", "section", "naver"), default="auto")
    search_parser.add_argument("--analyze", type=int, default=0, metavar="N", help="상위 N개 글도 분석")
    search_parser.add_argument("--out")
    search_parser.set_defaults(func=cmd_search)

    analyze_parser = sub.add_parser("analyze", help="블로그 글 구조·디자인·템플릿 슬롯 분석")
    analyze_parser.add_argument("target", nargs="*", help="글 주소 또는 blogId/logNo")
    analyze_parser.add_argument("--keyword", help="검색어 — 상위 글을 묶어 평균·공통 패턴")
    analyze_parser.add_argument("--limit", type=int, default=5)
    analyze_parser.add_argument("--order", choices=("sim", "recentdate"), default="sim")
    analyze_parser.add_argument("--mode", choices=("auto", "section", "naver"), default="auto")
    analyze_parser.add_argument("--storage-state")
    analyze_parser.add_argument("--cookie")
    analyze_parser.add_argument("--text", action="store_true", help="본문 전문도 함께")
    analyze_parser.add_argument("--out")
    analyze_parser.set_defaults(func=cmd_analyze)

    audit_parser = sub.add_parser("audit", help="발행 전 글 품질·SEO 진단 (로컬)")
    audit_parser.add_argument("--content", help="콘텐츠 YAML/JSON (제목·본문·표)")
    audit_parser.add_argument("--document", help="fill 로 만든 doc.json")
    audit_parser.add_argument("--keyword", help="목표 키워드 — 제목·첫 문단·스터핑 검사")
    audit_parser.add_argument("--title", help="콘텐츠 제목 덮어쓰기")
    audit_parser.add_argument("--json", action="store_true", help="(기본이 JSON) 사람용 요약만 보기")
    audit_parser.add_argument("--out")
    audit_parser.set_defaults(func=cmd_audit)

    keyword_parser = sub.add_parser("keyword", help="키워드 확장 — 네이버·구글 자동완성 (--verify 로 검증)")
    keyword_parser.add_argument("seeds", nargs="+", help="씨앗 키워드 (여러 개 가능)")
    keyword_parser.add_argument("--with-word", dest="with_word", action="append",
                                help="꼬리말 묶음 (예: '방법,후기,조건,가격')")
    keyword_parser.add_argument("--limit", type=int, default=40)
    keyword_parser.add_argument("--verify", action="store_true",
                                help="문서 수·상위 글 품질·(키가 있으면) 검색량으로 황금키워드 점수·등급")
    keyword_parser.add_argument("--verify-limit", dest="verify_limit", type=int, default=5,
                                help="검증할 상위 글 수(기본 5)")
    keyword_parser.add_argument("--mode", choices=("auto", "section", "naver"), default="auto")
    keyword_parser.add_argument("--out")
    keyword_parser.set_defaults(func=cmd_keyword)

    neighbors_parser = sub.add_parser("neighbors", help="서로이웃 — 목록·신청·이웃 새 글")
    neighbors_sub = neighbors_parser.add_subparsers(dest="neighbors_action", required=True)

    def session_args(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--storage-state", help="storage_state.json")
        sub.add_argument("--cookie", help="NID_AUT=...; NID_SES=...")
        sub.add_argument("--out")

    list_parser = neighbors_sub.add_parser("list", help="내 이웃·서로이웃 목록")
    list_parser.add_argument("--page", type=int, default=1)
    list_parser.add_argument("--count", type=int, default=100)
    list_parser.add_argument("--group-id", dest="group_id", type=int, default=-1)
    list_parser.add_argument("--search", help="별명·블로그 이름으로 찾기")
    list_parser.add_argument("--all", action="store_true", help="페이지를 끝까지 넘겨 모두")
    session_args(list_parser)
    list_parser.set_defaults(func=cmd_neighbors)

    groups_parser = neighbors_sub.add_parser("groups", help="이웃 그룹")
    session_args(groups_parser)
    groups_parser.set_defaults(func=cmd_neighbors)

    requests_parser = neighbors_sub.add_parser("requests", help="받은 서로이웃 신청(수락 대기)")
    requests_parser.add_argument("--blog-id", dest="blog_id", default=os.environ.get("NB_BLOG_ID"), help="내(관리 화면) 블로그 아이디 (없으면 NB_BLOG_ID 환경변수)")
    session_args(requests_parser)
    requests_parser.set_defaults(func=cmd_neighbors)

    posts_parser = neighbors_sub.add_parser("posts", help="이웃 새 글")
    posts_parser.add_argument("--page", type=int, default=1)
    posts_parser.add_argument("--group-id", dest="group_id", type=int, default=0)
    posts_parser.add_argument("--rss", action="store_true", help="이웃 블로그 RSS 로 모으기(로그인 없이도 됨)")
    posts_parser.add_argument("--blogs", help="RSS 로 읽을 블로그 아이디(쉼표)")
    posts_parser.add_argument("--per-blog", dest="per_blog", type=int, default=3)
    posts_parser.add_argument("--max-neighbors", dest="max_neighbors", type=int, default=30)
    session_args(posts_parser)
    posts_parser.set_defaults(func=cmd_neighbors)

    for name, verb in (("add", "서로이웃 신청 보내기"), ("accept", "받은 신청 수락"), ("reject", "받은 신청 거절")):
        action_parser = neighbors_sub.add_parser(name, help=verb)
        action_parser.add_argument("targets", nargs="+", help="블로그 아이디 또는 주소")
        action_parser.add_argument("--dry-run", dest="dry_run", action="store_true", help="아무것도 보내지 않고 계획만")
        action_parser.add_argument("--limit", type=int, default=None, help=f"오늘 처리 한도(기본 {neighbors_mod.DEFAULT_DAILY_LIMIT}건)")
        action_parser.add_argument("--delay", type=float, default=neighbors_mod.DEFAULT_DELAY, help="건사이 대기 초")
        action_parser.add_argument("--state", help="활동 기록 파일(기본 ~/.components/neighboractivity.json)")
        action_parser.add_argument("--blog-id", dest="blog_id", default=os.environ.get("NB_BLOG_ID"), help="관리 화면 주소를 만들 내 블로그 아이디(reject 에 필요, 없으면 NB_BLOG_ID 환경변수)")
        action_parser.add_argument("--headed", action="store_true", help="(reject) 화면 있는 브라우저")
        session_args(action_parser)
        action_parser.set_defaults(func=cmd_neighbors)

    example_parser = sub.add_parser("example", help="예시 콘텐츠·테마·템플릿 쓰기")
    example_parser.add_argument("--out", default="nbexample")
    example_parser.set_defaults(func=cmd_example)

    sanitize_parser = sub.add_parser("sanitize", help="사진 지문·규격·메타 후처리")
    sanitize_parser.add_argument("--in", dest="source", action="append", default=[],
                                 help="입력 사진(여러 번 줄 수 있다)")
    sanitize_parser.add_argument("--out", default=".", help="출력 폴더")
    sanitize_parser.add_argument("--kind", default="body", choices=("body", "thumb"))
    sanitize_parser.add_argument("--seed", type=int, default=None)
    sanitize_parser.add_argument("--report", default=None, help="이 파일의 지문만 출력")
    sanitize_parser.set_defaults(func=cmd_sanitize)

    pc_parser = sub.add_parser("pc", help="집 PC(진짜 크롬·한국 IP)로 확인·발행")
    pc_parser.add_argument("--check", action="store_true", help="PC 로그인·브라우저 상태만 확인")
    pc_parser.add_argument("--login", action="store_true", help="PC 크롬 로그인 창을 열어 둔다(사람이 로그인·QR 승인)")
    pc_parser.add_argument("--wait", type=int, default=240, help="로그인 기다리는 초")
    pc_parser.add_argument("--shot", default=None, help="로그인 창 그림을 저장할 작업 공간 경로")
    pc_parser.add_argument("--document", default=None, help="doc.json 경로")
    pc_parser.add_argument("--images", action="append", default=[], metavar="FILE",
                           help="문서의 사진 자리 순서대로 주는 사진 경로 (여러 번 줄 수 있다)")
    pc_parser.add_argument("--title", default="")
    pc_parser.add_argument("--mode", default="editor", choices=("editor", "draft", "publish", "schedule"))
    pc_parser.add_argument("--blog-id", default="deongdion")
    pc_parser.add_argument("--token", default=None, help="PC 토큰(없으면 PC_AGENT_TOKEN)")
    pc_parser.add_argument("--remote-root", default="blogauto")
    pc_parser.set_defaults(func=cmd_pc)

    mcp_parser = sub.add_parser("mcp", help="MCP 서버 실행(stdio)")
    mcp_parser.set_defaults(func=cmd_mcp)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (ValueError, TemplateError, ThemeError, KeyError) as error:
        return fail(str(error), 2)
    except (CAError, AdPostError) as error:
        return fail(str(error), 1, status=getattr(error, "status", None))
    except (categories_mod.CategoryError, research.SearchError, research.PostError) as error:
        return fail(str(error), 1, status=getattr(error, "status", None))
    except Exception as error:  # noqa: BLE001 — PC·발행 오류는 도구별 예외가 많다
        from .pcrpc import PcAgentError
        from .publish import PublishError

        if isinstance(error, (PcAgentError, PublishError)):
            return fail(str(error), 1)
        raise
    except KeyboardInterrupt:  # pragma: no cover
        return fail("중단했습니다", 130)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
