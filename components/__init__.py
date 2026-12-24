"""components — 네이버 블로그 스마트에디터 ONE 블럭 도구.

블럭 컴포넌트 → 템플릿 → 채우기 → 발행(로컬 Playwright 또는 집 PC 크롬)까지.
세션은 PC의 브라우저 확장이 loopback 수신기로 전달한다(값은 PC 밖으로 나가지 않는다).

    from components import Template, Theme, fill, BlockRegistry

    theme = Theme.default()            # 범용 기본 스타일 (theme.yaml 로 브랜딩)
    result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
    document = result.document

CLI 는 ``nbblog``.
"""

from __future__ import annotations

from .categories import CategoryError, fetch_categories
from .content.blocks import (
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
    is_animated_sticker,
    parse_slot,
    split_align,
    sticker_url,
)
from .content.fill import (
    FillResult,
    Layout,
    apply_content,
    document_from_template,
    fill,
    with_represent_image,
)
from .content.publishform import Upload, to_publish_document
from .content.registry import BlockContext, BlockRegistry, RegistryError, default_registry
from .content.templates import BlockSpec, Template, TemplateError, list_templates, save_template, templates_dir
from .content.theme import Theme, ThemeError, load_theme
from .editor.version import VERSION as BRIDGE_VERSION
from .errors import ComponentError
from .publish import (
    NaverBlogPublisher,
    NotConfigured,
    PublishBlocked,
    PublishError,
    PublishPlan,
    PublishResult,
    publish_document,
)
from .session import SessionError, SessionStore, check_session

__version__ = "0.2.0"

__all__ = [
    "ALIGN_SUFFIXES",
    "BRIDGE_VERSION",
    "BlockContext",
    "BlockRegistry",
    "BlockSpec",
    "CategoryError",
    "ComponentError",
    "DEFAULT_OVERLAY",
    "DUMMY_PIECES",
    "DUMMY_SIZE",
    "FillResult",
    "HEAD_PIN",
    "HEAD_TEXT",
    "Layout",
    "NOTE_MARKS",
    "NaverBlogPublisher",
    "NotConfigured",
    "PublishBlocked",
    "PublishError",
    "PublishPlan",
    "PublishResult",
    "RegistryError",
    "SECTION_PIN",
    "SECTION_TEXT",
    "SLOTS",
    "SessionError",
    "SessionStore",
    "Template",
    "TemplateError",
    "Theme",
    "ThemeError",
    "Upload",
    "apply_content",
    "check_session",
    "create_block",
    "default_registry",
    "document_from_template",
    "fetch_categories",
    "fill",
    "is_animated_sticker",
    "list_templates",
    "load_theme",
    "parse_slot",
    "publish_document",
    "save_template",
    "split_align",
    "sticker_url",
    "templates_dir",
    "to_publish_document",
    "with_represent_image",
    "__version__",
]
