"""components — 네이버 블로그 스마트에디터 ONE 블럭 도구 (순수 Python 라이브러리).

    from components import Blog, fill, render, sanitize, templates, blocks, themes, session

    theme = themes.Theme.default()          # themes.load("classic") / theme.yaml
    result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
    blog = Blog()                            # 세션 파일을 자동으로 읽고 blogid 도 세션에서 감지
    blog.post("review", {"title": "제목", "texts": ["본문"]}, mode="draft")

세션 파일 기본 위치: Windows ``%LOCALAPPDATA%\\nbcomponents\\state.json``,
그 밖 ``~/.config/nbcomponents/state.json``. 브라우저 확장이 같은 PC의
loopback 수신기(127.0.0.1:8766)로 ``NID_AUT``·``NID_SES`` 두 쿠키만 전달한다.
"""

from __future__ import annotations

from . import render, session
from .content import blocks, templates
from .content import theme as themes
from .images import sanitize
from .blog import Blog
from .categories import Category, CategoryError, fetchcategories
from .content.blocks import (
    ALIGNSUFFIXES,
    DEFAULTOVERLAY,
    DUMMYPIECES,
    DUMMYSIZE,
    HEADPIN,
    HEADTEXT,
    NOTEMARKS,
    SECTIONPIN,
    SECTIONTEXT,
    SLOTS,
    createblock,
    isanimatedsticker,
    parseslot,
    splitalign,
    stickerurl,
)
from .content.fill import (
    FillResult,
    Layout,
    applycontent,
    documentfromtemplate,
    fill,
    withrepresentimage,
)
from .content.publishform import Upload, topublishdocument
from .content.registry import BlockContext, BlockRegistry, RegistryError, defaultregistry
from .content.templates import BlockSpec, Template, TemplateError, listtemplates, savetemplate, templatesdir
from .content.theme import PRESETS, Theme, ThemeError, loadtheme
from .editor.version import VERSION as BRIDGEVERSION
from .errors import (
    BLOGIDMISSING,
    CATEGORYNOTFOUND,
    CONTENTINVALID,
    IMAGEMISSING,
    IMAGEUPLOADFAILED,
    PCAGENTUNREACHABLE,
    PCJOBFAILED,
    PLAYWRIGHTMISSING,
    PUBLISHBLOCKED,
    RECEIVERAUTHFAILED,
    RECEIVERBADPAYLOAD,
    SCHEDULEINVALID,
    SESSIONEXPIRED,
    SESSIONMISSING,
    TEMPLATEINVALID,
    VISIBILITYNOTFOUND,
    ComponentError,
)
from .publish import (
    NaverBlogPublisher,
    NotConfigured,
    PublishBlocked,
    PublishError,
    PublishPlan,
    PublishResult,
    dialogplan,
    parseschedule,
    publishdocument,
)
from .session import SessionError, SessionStore, checksession

__version__ = "0.3.0"

__all__ = [
    "ALIGNSUFFIXES",
    "BLOGIDMISSING",
    "BRIDGEVERSION",
    "Blog",
    "BlockContext",
    "BlockRegistry",
    "BlockSpec",
    "CATEGORYNOTFOUND",
    "CONTENTINVALID",
    "Category",
    "CategoryError",
    "ComponentError",
    "DEFAULTOVERLAY",
    "DUMMYPIECES",
    "DUMMYSIZE",
    "FillResult",
    "HEADPIN",
    "HEADTEXT",
    "IMAGEMISSING",
    "IMAGEUPLOADFAILED",
    "Layout",
    "NOTEMARKS",
    "NaverBlogPublisher",
    "NotConfigured",
    "PCAGENTUNREACHABLE",
    "PCJOBFAILED",
    "PLAYWRIGHTMISSING",
    "PRESETS",
    "PUBLISHBLOCKED",
    "PublishBlocked",
    "PublishError",
    "PublishPlan",
    "PublishResult",
    "RECEIVERAUTHFAILED",
    "RECEIVERBADPAYLOAD",
    "RegistryError",
    "SCHEDULEINVALID",
    "SECTIONPIN",
    "SECTIONTEXT",
    "SESSIONEXPIRED",
    "SESSIONMISSING",
    "SLOTS",
    "SessionError",
    "SessionStore",
    "TEMPLATEINVALID",
    "Template",
    "TemplateError",
    "Theme",
    "ThemeError",
    "Upload",
    "VISIBILITYNOTFOUND",
    "applycontent",
    "blocks",
    "checksession",
    "createblock",
    "defaultregistry",
    "dialogplan",
    "documentfromtemplate",
    "fetchcategories",
    "fill",
    "isanimatedsticker",
    "listtemplates",
    "loadtheme",
    "parseschedule",
    "parseslot",
    "publishdocument",
    "render",
    "sanitize",
    "savetemplate",
    "session",
    "splitalign",
    "stickerurl",
    "templates",
    "templatesdir",
    "themes",
    "topublishdocument",
    "withrepresentimage",
    "__version__",
]
