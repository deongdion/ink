"""components — 네이버 블로그 스마트에디터 ONE 블럭 도구.

블럭 컴포넌트 → 템플릿 → 채우기 → 발행 → 성과 조회까지, 사용자 PC·크롬 확장
없이 피클/서버에서 단독으로 도는 모음이다.

    from components import Template, Theme, fill, BlockRegistry

    theme = Theme.default()            # 범용 기본 스타일 (theme.yaml 로 브랜딩)
    result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
    document = result.document

CLI 는 ``nbblog``, MCP 서버는 ``nbblogmcp``.
"""

from __future__ import annotations

from .blocks import (
    ALIGN_SUFFIXES,
    DEFAULT_OVERLAY,
    DUMMY_PIECES,
    DUMMY_SIZE,
    HEAD_PIN,
    HEAD_TEXT,
    NOTE_MARKS,
    SECTION_PIN,
    SECTION_TEXT,
    SLOTS,
    create_block,
    parse_slot,
    split_align,
    sticker_url,
)
from .categories import CategoryError, fetch_categories
from .fill import FillResult, Layout, apply_content, document_from_template, fill, with_represent_image
from .keywords import verify_keyword
from .neighbors import (
    NeighborError,
    accept_requests,
    collect_rss_posts,
    fetch_all_buddies,
    fetch_buddies,
    fetch_pending_requests,
    fetch_posts,
    send_requests,
)
from .publishform import Upload, to_publish_document
from .research import PostError, SearchError, analyze_post, analyze_search, search_blogs
from .registry import BlockContext, BlockRegistry, RegistryError, default_registry
from .templates import BlockSpec, Template, TemplateError, list_templates, save_template, templates_dir
from .theme import Theme, ThemeError, load_theme

__version__ = "0.1.0"

__all__ = [
    "ALIGN_SUFFIXES",
    "BlockContext",
    "BlockRegistry",
    "BlockSpec",
    "CategoryError",
    "DEFAULT_OVERLAY",
    "DUMMY_PIECES",
    "DUMMY_SIZE",
    "FillResult",
    "HEAD_PIN",
    "HEAD_TEXT",
    "Layout",
    "NOTE_MARKS",
    "NeighborError",
    "PostError",
    "RegistryError",
    "SearchError",
    "SECTION_PIN",
    "SECTION_TEXT",
    "SLOTS",
    "Template",
    "TemplateError",
    "Theme",
    "ThemeError",
    "Upload",
    "accept_requests",
    "analyze_post",
    "analyze_search",
    "apply_content",
    "collect_rss_posts",
    "create_block",
    "default_registry",
    "document_from_template",
    "fetch_all_buddies",
    "fetch_buddies",
    "fetch_categories",
    "fetch_pending_requests",
    "fetch_posts",
    "fill",
    "list_templates",
    "load_theme",
    "parse_slot",
    "save_template",
    "search_blogs",
    "send_requests",
    "split_align",
    "sticker_url",
    "templates_dir",
    "to_publish_document",
    "verify_keyword",
    "with_represent_image",
    "__version__",
]
