"""components — 네이버 블로그 스마트에디터 ONE 블럭 도구 (순수 Python 라이브러리).

    from components import Blog, fill, render, sanitize, templates, blocks, themes, session

    theme = themes.Theme.default()          # themes.load("classic") / theme.yaml
    result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
    blog = Blog()                            # 세션 파일을 자동으로 읽고 blog_id 도 세션에서 감지
    blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")

세션 파일 기본 위치: Windows ``%LOCALAPPDATA%\\nbcomponents\\storage_state.json``,
그 밖 ``~/.config/nbcomponents/storage_state.json``. 브라우저 확장이 같은 PC의
loopback 수신기(127.0.0.1:8766)로 ``NID_AUT``·``NID_SES`` 두 쿠키만 전달한다.
"""

from __future__ import annotations

from . import render, session
from .content import blocks, templates
from .content import theme as themes
from .images import sanitize
from .blog import Blog
from .categories import Category, CategoryError, fetch_categories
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
from .content.theme import PRESETS, Theme, ThemeError, load_theme
from .editor.version import VERSION as BRIDGE_VERSION
from .errors import (
    BLOG_ID_MISSING,
    CATEGORY_NOT_FOUND,
    CONTENT_INVALID,
    IMAGE_MISSING,
    IMAGE_UPLOAD_FAILED,
    PC_AGENT_UNREACHABLE,
    PC_JOB_FAILED,
    PLAYWRIGHT_MISSING,
    PUBLISH_BLOCKED,
    RECEIVER_AUTH_FAILED,
    RECEIVER_BAD_PAYLOAD,
    SCHEDULE_INVALID,
    SESSION_EXPIRED,
    SESSION_MISSING,
    TEMPLATE_INVALID,
    VISIBILITY_NOT_FOUND,
    ComponentError,
)
from .publish import (
    NaverBlogPublisher,
    NotConfigured,
    PublishBlocked,
    PublishError,
    PublishPlan,
    PublishResult,
    dialog_plan,
    parse_schedule,
    publish_document,
)
from .session import SessionError, SessionStore, check_session

__version__ = "0.3.0"

__all__ = [
    "ALIGN_SUFFIXES",
    "BLOG_ID_MISSING",
    "BRIDGE_VERSION",
    "Blog",
    "BlockContext",
    "BlockRegistry",
    "BlockSpec",
    "CATEGORY_NOT_FOUND",
    "CONTENT_INVALID",
    "Category",
    "CategoryError",
    "ComponentError",
    "DEFAULT_OVERLAY",
    "DUMMY_PIECES",
    "DUMMY_SIZE",
    "FillResult",
    "HEAD_PIN",
    "HEAD_TEXT",
    "IMAGE_MISSING",
    "IMAGE_UPLOAD_FAILED",
    "Layout",
    "NOTE_MARKS",
    "NaverBlogPublisher",
    "NotConfigured",
    "PC_AGENT_UNREACHABLE",
    "PC_JOB_FAILED",
    "PLAYWRIGHT_MISSING",
    "PRESETS",
    "PUBLISH_BLOCKED",
    "PublishBlocked",
    "PublishError",
    "PublishPlan",
    "PublishResult",
    "RECEIVER_AUTH_FAILED",
    "RECEIVER_BAD_PAYLOAD",
    "RegistryError",
    "SCHEDULE_INVALID",
    "SECTION_PIN",
    "SECTION_TEXT",
    "SESSION_EXPIRED",
    "SESSION_MISSING",
    "SLOTS",
    "SessionError",
    "SessionStore",
    "TEMPLATE_INVALID",
    "Template",
    "TemplateError",
    "Theme",
    "ThemeError",
    "Upload",
    "VISIBILITY_NOT_FOUND",
    "apply_content",
    "blocks",
    "check_session",
    "create_block",
    "default_registry",
    "dialog_plan",
    "document_from_template",
    "fetch_categories",
    "fill",
    "is_animated_sticker",
    "list_templates",
    "load_theme",
    "parse_schedule",
    "parse_slot",
    "publish_document",
    "render",
    "sanitize",
    "save_template",
    "session",
    "split_align",
    "sticker_url",
    "templates",
    "templates_dir",
    "themes",
    "to_publish_document",
    "with_represent_image",
    "__version__",
]
