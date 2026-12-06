"""MCP 서버 — 피클 밖의 MCP 클라이언트에서도 블럭·발행·성과를 쓴다.

    python -m components.mcpserver      (또는 nbblog mcp)

``mcp`` 패키지가 없으면 그 사실을 알리고 끝난다(설치: ``pip install 'nbcomponents[mcp]'``).
도구는 전부 JSON 사전을 돌려준다 — 실패하면 ``{"ok": false, "error": ...}``.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

try:  # 선택 의존성
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover - mcp 미설치
    FastMCP = None  # type: ignore[assignment,misc]

from . import __version__, categories as categories_mod, jsbridge, keywords as keywords_mod, neighbors as neighbors_mod, preview, publish, publishform, research
from .fill import document_from_template, fill as fill_document
from .adpost import AdPostClient, AdPostError, summary_lines as adpost_lines
from .analytics import CAError, CAClient, blog_stats, summary_lines as stats_lines
from .registry import default_registry
from .session import SessionError, cookie_summary, load_storage_state
from .templates import Template, list_templates, save_template
from .theme import Theme, ThemeError, load_theme, parse_override

MCP_HINT = (
    "mcp 패키지가 없습니다 — `pip install 'nbcomponents[mcp]'` 로 설치한 뒤 다시 실행하세요 "
    "(블럭·채우기·발행은 설치 없이도 CLI/모듈로 쓸 수 있습니다)"
)

if FastMCP is not None:
    mcp = FastMCP("nbblog")

    def _theme(name: Any, overrides: Mapping[str, Any] | None = None) -> Theme:
        return load_theme(name, overrides)

    @mcp.tool()
    def list_blocks() -> dict[str, Any]:
        """등록된 블럭·프리셋 목록과 사용법."""
        return {"ok": True, "blocks": default_registry().describe(), "version": __version__}

    @mcp.tool()
    def list_templates_tool() -> dict[str, Any]:
        """내장·사용자 템플릿 목록."""
        return {"ok": True, "templates": list_templates()}

    @mcp.tool()
    def get_template(name: str) -> dict[str, Any]:
        """템플릿 정의(블럭 순서)를 본다."""
        template = Template.load(name)
        return {"ok": True, "template": template.to_mapping(), "slots": template.slots}

    @mcp.tool()
    def build_document(template: str = "review", image_slots: int = 0, theme: str = "default") -> dict[str, Any]:
        """템플릿만으로 빈 SE 문서를 만든다(무엇이 들어갈 자리인지 확인용)."""
        layout = document_from_template(
            template, image_slots=image_slots, theme=_theme(theme)
        )
        return {"ok": True, "document": layout.document, "slotById": layout.slot_by_id}

    @mcp.tool()
    def fill_document(
        template: str,
        content: dict[str, Any],
        theme: str = "default",
        image_slots: int = 0,
        hook: str = "",
        strict: bool = False,
    ) -> dict[str, Any]:
        """템플릿 + 콘텐츠 → 완성 문서.

        content: {title, texts[], quotes[], tables[], inlineLinks[], hashtags[],
                  images[[{url,width,height}]], places{}, textStyle{}}
        """
        result = fill_document(
            template,
            content,
            theme=_theme(theme),
            image_slots=image_slots,
            hook=hook or content.get("hook"),
            cover=int(content.get("cover") or 0),
        )
        if strict and not result.complete:
            return {"ok": False, "error": "빈 자리가 있습니다", "unfilled": result.unfilled}
        return {
            "ok": True,
            "document": result.document,
            "slotById": result.slot_by_id,
            "unfilled": result.unfilled,
            "warnings": result.warnings,
            "samples": result.samples_by_id,
        }

    @mcp.tool()
    def save_template_tool(name: str, definition: dict[str, Any]) -> dict[str, Any]:
        """템플릿을 사용자 폴더(~/.components/templates)에 저장한다."""
        data = {**definition, "name": definition.get("name") or name}
        path = save_template(data)
        return {"ok": True, "path": str(path)}

    @mcp.tool()
    def publish_payload(
        document: dict[str, Any],
        uploads: dict[str, Any] | None = None,
        signs: dict[str, Any] | None = None,
        font: str = publishform.DEFAULT_FONT,
        align: str = publishform.DEFAULT_ALIGN,
    ) -> dict[str, Any]:
        """발행 폼 문서(SE 가 발행에 보내는 모양)로 바꾼다."""
        payload = publishform.to_publish_document(
            document, font=font, align=align, uploads=uploads or {}, signs=signs or {}
        )
        return {"ok": True, "payload": payload, "components": len(payload["document"]["components"])}

    @mcp.tool()
    def preview_document(document: dict[str, Any], theme: str = "default") -> dict[str, Any]:
        """미리보기 HTML 문자열과 블럭 요약."""
        return {
            "ok": True,
            "html": preview.preview_html(document, theme=_theme(theme)),
            "blocks": preview.summary(document),
        }

    @mcp.tool()
    def export_browser_bridge(
        document: dict[str, Any],
        out_dir: str = "bridge",
        uploads: dict[str, Any] | None = None,
        signs: dict[str, Any] | None = None,
        theme: str = "default",
        title: str = "",
    ) -> dict[str, Any]:
        """browser_evaluate 용 자립형 JS 묶음을 폴더에 쓴다."""
        theme_obj = _theme(theme)
        files = jsbridge.export_bridge(
            out_dir,
            theme_obj.apply(document),
            uploads=uploads,
            signs=signs or {},
            font=theme_obj.font_family,
            align=theme_obj.body_align,
            title=title,
        )
        return {"ok": True, "files": [str(path) for path in files]}

    @mcp.tool()
    def publish_document_tool(
        document: dict[str, Any],
        blog_id: str,
        mode: str = "draft",
        category: str = "",
        tags: str = "",
        visibility: str = "",
        schedule_at: str = "",
        images: dict[str, Any] | None = None,
        storage_state: str = "",
        theme: str = "default",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Playwright 로 발행한다(PC·확장 불필요).

        mode: editor(넣기만) | draft(임시저장) | publish(즉시) | schedule(예약)
        images: {문서 사진 src: 파일 경로 또는 URL}
        """
        theme_obj = _theme(theme)
        doc = theme_obj.apply(document)
        plan = publish.PublishPlan(
            mode=mode,
            category=category,
            tags=[tag for tag in tags.split(",") if tag.strip()],
            visibility=visibility,
            schedule_at=schedule_at or None,
        )
        if dry_run:
            return {
                "ok": True,
                "dryRun": True,
                "dialog": publish.dialog_plan(plan),
                "blocks": preview.summary(doc),
            }
        result = publish.publish_document(
            doc,
            blog_id,
            plan,
            images=images,
            storage_state=storage_state or None,
            font=theme_obj.font_family,
            align=theme_obj.body_align,
        )
        return {"ok": result.ok, **result.to_dict()}

    @mcp.tool()
    def get_blog_stats(
        interval: str = "day",
        date: str = "",
        days: int = 7,
        limit: int = 20,
        blog_id: str = "",
        storage_state: str = "",
        include: str = "",
    ) -> dict[str, Any]:
        """크리에이터 어드바이저 성과 — 조회수·방문자·인기 글·유입 검색어·성별/연령.

        interval: day | week | month, date: YYYY-MM-DD(없으면 최근 집계일)
        include: 쉼표 구분(views,visitors,popular,keywords,referrers,demographics,devices,hours)
        """
        wanted = [item.strip() for item in include.split(",") if item.strip()] or None
        try:
            with CAClient(storage_state=storage_state or None, blog_id=blog_id or None) as client:
                report = blog_stats(
                    client, interval=interval, date=date or None, days=days, limit=limit, include=wanted
                )
            return {**report, "text": stats_lines(report)}
        except CAError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        except (SessionError, RuntimeError) as error:
            return {"ok": False, "error": str(error)}

    @mcp.tool()
    def get_blog_channels(storage_state: str = "", blog_id: str = "") -> dict[str, Any]:
        """크리에이터 어드바이저에 연결된 채널 목록."""
        try:
            with CAClient(storage_state=storage_state or None, blog_id=blog_id or None) as client:
                return {"ok": True, "channels": client.channels()}
        except CAError as error:
            return {"ok": False, "error": str(error), "status": error.status}

    @mcp.tool()
    def get_ca_raw(path: str, params: str = "", storage_state: str = "") -> dict[str, Any]:
        """크리에이터 어드바이저 원시 호출 — path 는 '/integrated-analysis/view-count' 꼴.

        params: 'interval=day&date=2026-12-01' 꼴
        """
        from urllib.parse import parse_qsl

        try:
            with CAClient(storage_state=storage_state or None) as client:
                data = client.get(path, dict(parse_qsl(params)))
            return {"ok": True, "data": data}
        except CAError as error:
            return {"ok": False, "error": str(error), "status": error.status}

    @mcp.tool()
    def get_adpost_stats(
        start: str = "",
        end: str = "",
        storage_state: str = "",
        report: str = "summary",
    ) -> dict[str, Any]:
        """애드포스트 성과 — 예상 수익·노출·클릭·CTR·매체.

        report: summary | sales | revenue | media | payment
        """
        try:
            with AdPostClient(storage_state=storage_state or None) as client:
                if report == "media":
                    return {"ok": True, "media": client.media()}
                if report == "sales":
                    return {"ok": True, **client.sales(start or None, end or None)}
                if report == "revenue":
                    return {"ok": True, **client.revenue(start or None, end or None)}
                if report == "payment":
                    return {"ok": True, **client.payment(start or None, end or None)}
                data = client.summary(start or None, end or None)
            return {**data, "text": adpost_lines(data)}
        except AdPostError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        except (SessionError, RuntimeError) as error:
            return {"ok": False, "error": str(error)}

    @mcp.tool()
    def get_blog_categories(blog_id: str, storage_state: str = "") -> dict[str, Any]:
        """블로그 카테고리 목록 — 번호·부모·글 수·트리까지.

        이름이 겹치는 하위 카테고리를 구분할 수 있게 parentNo·parentName·path 를
        같이 돌려준다. 비공개·이웃공개 블로그는 storage_state(세션 파일)를 준다.
        """
        try:
            data = categories_mod.fetch_categories(blog_id, storage_state=storage_state or None)
        except categories_mod.CategoryError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        return {"ok": True, **data, "text": categories_mod.summary_lines(data)}

    @mcp.tool()
    def get_neighbors(
        page: int = 1,
        count: int = 100,
        search: str = "",
        all_pages: bool = False,
        storage_state: str = "",
    ) -> dict[str, Any]:
        """내 이웃·서로이웃 목록 — 아이디·별명·블로그·관계·그룹.

        네이버 로그인 세션(storage_state)이 필요하다. all_pages 면 끝까지 넘긴다.
        """
        try:
            if all_pages:
                data = neighbors_mod.fetch_all_buddies(
                    count=count, search=search, storage_state=storage_state or None
                )
            else:
                data = neighbors_mod.fetch_buddies(
                    page=page, count=count, search=search, storage_state=storage_state or None
                )
        except neighbors_mod.NeighborError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        result = {"ok": True, "kind": "list", **data}
        return {**result, "text": neighbors_mod.summary_lines(result)}

    @mcp.tool()
    def get_neighbor_posts(
        page: int = 1,
        group_id: int = 0,
        storage_state: str = "",
        blogs: str = "",
        per_blog: int = 3,
    ) -> dict[str, Any]:
        """이웃 새 글 — 제목·주소·작성자·날짜.

        blogs(쉼표 구분)를 주면 RSS 로 읽는다(로그인 없이도 됨).
        """
        try:
            if blogs.strip():
                data = neighbors_mod.collect_rss_posts(
                    [item for item in blogs.split(",") if item.strip()], per_blog=per_blog
                )
            else:
                data = neighbors_mod.fetch_posts(
                    page=page, group_id=group_id, storage_state=storage_state or None
                )
        except neighbors_mod.NeighborError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        result = {"ok": True, "kind": "posts", **data}
        return {**result, "text": neighbors_mod.summary_lines(result)}

    @mcp.tool()
    def get_neighbor_requests(blog_id: str, storage_state: str = "") -> dict[str, Any]:
        """받은 서로이웃 신청(수락 대기) 목록 — 관리 화면에서 읽는다."""
        try:
            data = neighbors_mod.fetch_pending_requests(blog_id, storage_state=storage_state or None)
        except neighbors_mod.NeighborError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        result = {"ok": True, "kind": "requests", **data}
        return {**result, "text": neighbors_mod.summary_lines(result)}

    @mcp.tool()
    def add_neighbors(
        blog_ids: str,
        storage_state: str = "",
        dry_run: bool = True,
        limit: int = 0,
    ) -> dict[str, Any]:
        """서로이웃 신청 보내기 — 기본은 dry-run(계획만).

        하루 한도·중복·건사이 대기를 지킨다. 실제로 보내려면 dry_run=false.
        """
        targets = [item.strip() for item in blog_ids.split(",") if item.strip()]
        try:
            data = neighbors_mod.send_requests(
                targets,
                storage_state=storage_state or None,
                dry_run=dry_run,
                limit=limit or None,
            )
        except neighbors_mod.NeighborError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        return {**data, "text": neighbors_mod.summary_lines(data)}

    @mcp.tool()
    def verify_keyword_tool(keyword: str, limit: int = 5, mode: str = "auto") -> dict[str, Any]:
        """키워드 검증 — 문서 수·상위 글 품질·(키가 있으면) 검색량 → 점수·등급·이유.

        네이버 검색광고 API 키(환경변수)가 없어도 동작한다.
        """
        try:
            result = keywords_mod.verify_keyword(keyword, limit=limit, mode=mode)
        except (research.SearchError, keywords_mod.NetError, ValueError) as error:
            return {"ok": False, "error": str(error)}
        return {**result, "text": keywords_mod.verify_summary_lines(result)}

    @mcp.tool()
    def search_blogs(
        keyword: str,
        count: int = 10,
        page: int = 1,
        order: str = "sim",
        mode: str = "auto",
    ) -> dict[str, Any]:
        """블로그 글 검색 — 제목·주소·블로그·작성일·요약·썸네일.

        order: sim(정확도) | recentdate(최신), mode: auto | section | naver
        """
        try:
            return {"ok": True, **research.search_blogs(keyword, page=page, count=count, order=order, mode=mode)}
        except research.SearchError as error:
            return {"ok": False, "error": str(error), "status": error.status}

    @mcp.tool()
    def analyze_blog_post(url: str, include_text: bool = False) -> dict[str, Any]:
        """블로그 글 하나 — 메타·본문 통계·디자인·템플릿 슬롯 순서.

        inferredSlots 는 ['text(head)', 'image', 'table', …] 처럼 components 템플릿의
        슬롯 문자열이라 그대로 template 으로 저장할 수 있다.
        """
        try:
            return {"ok": True, **research.analyze_post(url, include_text=include_text)}
        except research.PostError as error:
            return {"ok": False, "error": str(error), "status": error.status}

    @mcp.tool()
    def analyze_blog_keyword(
        keyword: str,
        limit: int = 5,
        order: str = "sim",
        mode: str = "auto",
    ) -> dict[str, Any]:
        """검색어로 상위 글을 묶어 분석 — 평균 글자·사진·표, 가장 흔한 슬롯 순서."""
        try:
            report = research.analyze_search(keyword, limit=limit, order=order, mode=mode)
        except research.SearchError as error:
            return {"ok": False, "error": str(error), "status": error.status}
        return {**report, "text": research.summary_lines(report)}

    @mcp.tool()
    def get_session_info(storage_state: str = "") -> dict[str, Any]:
        """세션 파일에 로그인 쿠키가 있는지만 본다(값은 보여주지 않는다)."""
        state = load_storage_state(storage_state or None)
        return {"ok": True, "found": bool(state), "session": cookie_summary(state)}


def main() -> int:
    if FastMCP is None:
        print(MCP_HINT)
        return 2
    mcp.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
