"""components — 네이버 블로그 스마트에디터 ONE 블럭 도구 (순수 Python 라이브러리).

    from components import Blog, guide, fill, render, sanitize, templates, blocks, themes, session

    theme = themes.Theme.default()          # themes.load("classic") / theme.yaml
    result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
    blog = Blog()                            # 세션 파일을 자동으로 읽고 id 도 세션에서 감지
    blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")

세션 파일 기본 위치: Windows ``%LOCALAPPDATA%\\ink\\state.json``,
그 밖 ``~/.config/ink/state.json``. 확장은 세션을 ink.bloub.app 으로
보내므로, 이 파일은 ``session.connect("6자리 코드")`` 로 만든다(AGENTS.md).
"""

from __future__ import annotations

from . import errors, render, session
from .content import blocks, templates
from .content import theme as themes
from .images import sanitize
from .blog import Blog
from .guide import guide
from .categories import Category, fetch
from .content.blocks import (
    SUFFIXES,
    OVERLAY,
    PIECES,
    SQUARE,
    HEAD,
    HEADING,
    MARKS,
    SECTION,
    TITLE,
    SLOTS,
    make,
    animated,
    parse,
    split,
    sticker,
)
from .content.fill import (
    Result,
    Layout,
    paint,
    blank,
    fill,
    lead,
)
from .content.publishform import Upload, build
from .content.registry import Context, Registry, default
from .content.templates import Spec, Template, names, save, home
from .content.theme import PRESETS, Theme, load
from .editor.version import VERSION as BRIDGE
from .errors import (
    NIL,
    TEMPLATE,
    CONTENT,
    MISSING,
    EXPIRED,
    ABSENT,
    FAILED,
    CATEGORY,
    HIDDEN,
    SCHEDULE,
    BLOCKED,
    UNINSTALLED,
    UNREACHABLE,
    CRASHED,
    DENIED,
    CORRUPT,
    LIMIT,
    REQUEST,
    ERROR,
    Fault,
)
from .publish import (
    Publisher,
    Missing,
    Blocked,
    Plan,
    dialog,
    when,
    run,
)
from .session import Store, verify

__version__ = "0.5.0"

__all__ = [
    "SUFFIXES",
    "NIL",
    "BRIDGE",
    "LIMIT",
    "Blog",
    "Context",
    "Registry",
    "Spec",
    "CATEGORY",
    "CONTENT",
    "Category",
    "Fault",
    "OVERLAY",
    "PIECES",
    "SQUARE",
    "Result",
    "HEAD",
    "HEADING",
    "ABSENT",
    "FAILED",
    "Layout",
    "MARKS",
    "Publisher",
    "Missing",
    "UNREACHABLE",
    "CRASHED",
    "UNINSTALLED",
    "PRESETS",
    "BLOCKED",
    "Blocked",
    "Plan",
    "DENIED",
    "CORRUPT",
    "SCHEDULE",
    "SECTION",
    "TITLE",
    "EXPIRED",
    "MISSING",
    "SLOTS",
    "Store",
    "TEMPLATE",
    "Template",
    "Theme",
    "Upload",
    "HIDDEN",
    "REQUEST",
    "ERROR",
    "paint",
    "animated",
    "blank",
    "blocks",
    "verify",
    "make",
    "default",
    "dialog",
    "fetch",
    "fill",
    "guide",
    "names",
    "load",
    "when",
    "parse",
    "run",
    "render",
    "sanitize",
    "save",
    "session",
    "errors",
    "home",
    "split",
    "sticker",
    "templates",
    "themes",
    "build",
    "lead",
    "__version__",
]
