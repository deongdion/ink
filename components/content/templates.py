"""템플릿 — 글의 뼈대(블럭 순서)와 슬롯 문법.

템플릿은 "어떤 블럭이 어떤 차례로 들어가는가"만 적는다. 글자·사진·표의 내용은
채우기(:mod:`components.content.fill`)가 넣는다.

슬롯 문자열::

    "text"  "text(head)"  "text(section)"  "quote(default_center)"
    "line(line5)"  "map(12345)"  "dummy(사진이름)"  "image"  "table"
    "link"  "hashtags"  "newline"  "hidden"  "sticker"  "cta"(등록한 블럭)

구조화 정의(YAML/JSON)도 같은 뜻이다::

    name: review
    description: 후기 글
    textStyle: {}          # 비우면 테마가 채운다
    blocks:
      - text(head)
      - image
      - type: quote        # 구조화 표기도 된다
        pinned: default_center
      - table
      - hashtags
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import blocks
from .registry import BlockRegistry, default_registry
from ..errors import ComponentError

ENV_DIR = "NB_TEMPLATES_DIR"
TEMPLATE_DIR_NAME = ".components/templates"
BUILTIN_PACKAGE = "components.presets"


class TemplateError(ComponentError, ValueError):
    """템플릿이 잘못됐을 때."""

    code = "TEMPLATE_INVALID"
    exit_code = 2


@dataclass
class BlockSpec:
    """블럭 하나의 뜻 — 종류 + 고정값(모양·문구·주소·표)."""

    type: str
    pinned: str | None = None
    align: str | None = None
    style: dict[str, Any] = field(default_factory=dict)
    text: str | None = None
    url: str | None = None
    rows: list[Any] | None = None
    options: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def parse(cls, item: Any) -> "BlockSpec":
        if isinstance(item, BlockSpec):
            return item
        if isinstance(item, str):
            slot, pinned = blocks.parse_slot(item)
            return cls(type=slot, pinned=pinned)
        if isinstance(item, Mapping):
            raw = item.get("slot")
            slot, pinned = blocks.parse_slot(raw) if raw else (None, None)
            kind = str(item.get("type") or slot or "text")
            known = {"type", "slot", "pinned", "align", "style", "text", "url", "rows"}
            return cls(
                type=kind,
                pinned=str(item.get("pinned") or pinned) if (item.get("pinned") or pinned) else None,
                align=item.get("align"),
                style=dict(item.get("style") or {}),
                text=item.get("text"),
                url=item.get("url"),
                rows=item.get("rows"),
                options={key: value for key, value in item.items() if key not in known},
            )
        raise TemplateError(f"블럭 정의는 문자열이거나 사전이어야 합니다: {item!r}")

    def slot(self) -> str:
        """다시 슬롯 문자열로 — ``text(head)``."""
        return f"{self.type}({self.pinned})" if self.pinned else self.type

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.pinned:
            out["pinned"] = self.pinned
        if self.align:
            out["align"] = self.align
        if self.style:
            out["style"] = dict(self.style)
        if self.text is not None:
            out["text"] = self.text
        if self.url is not None:
            out["url"] = self.url
        if self.rows is not None:
            out["rows"] = self.rows
        out.update(self.options)
        return out


@dataclass
class Template:
    """텍스트로 적은 뼈대 하나."""

    name: str
    blocks: list[BlockSpec]
    description: str = ""
    text_style: dict[str, Any] = field(default_factory=dict)
    title: str = ""
    defaults: dict[str, Any] = field(default_factory=dict)
    version: int = 1

    # -- 읽기·쓰기 ---------------------------------------------------------
    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], *, name: str | None = None) -> "Template":
        if "template" in data and isinstance(data["template"], Mapping):
            data = data["template"]
        raw_blocks = data.get("blocks")
        if not isinstance(raw_blocks, list) or not raw_blocks:
            raise TemplateError("템플릿에 'blocks' 목록이 필요합니다")
        return cls(
            name=str(data.get("name") or name or "unnamed"),
            blocks=[BlockSpec.parse(item) for item in raw_blocks],
            description=str(data.get("description") or ""),
            text_style=dict(data.get("textStyle") or data.get("text_style") or {}),
            title=str(data.get("title") or ""),
            defaults=dict(data.get("defaults") or {}),
            version=int(data.get("version") or 1),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "textStyle": dict(self.text_style),
            **({"title": self.title} if self.title else {}),
            **({"defaults": dict(self.defaults)} if self.defaults else {}),
            "blocks": [spec.to_mapping() for spec in self.blocks],
        }

    @classmethod
    def load(cls, source: Any, *, name: str | None = None) -> "Template":
        """이름 · 경로 · 사전 → 템플릿."""
        if isinstance(source, Template):
            return source
        if isinstance(source, (list, tuple)):
            return cls.from_mapping({"name": name or "inline", "blocks": list(source)}, name=name)
        if isinstance(source, Mapping):
            return cls.from_mapping(source, name=name)
        text = str(source)
        path = Path(text)
        if path.exists():
            return cls._from_file(path)
        builtin = builtin_templates()
        if text in builtin:
            return builtin[text]
        user = templates_dir() / text
        for candidate in (user, user.with_suffix(".yaml"), user.with_suffix(".json")):
            if candidate.exists():
                return cls._from_file(candidate)
        raise TemplateError(
            f"템플릿을 찾을 수 없습니다: '{text}' — 내장: {', '.join(sorted(builtin))}"
        )

    @classmethod
    def _from_file(cls, path: Path) -> "Template":
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml

            data = yaml.safe_load(raw) or {}
        else:
            data = json.loads(raw)
        if not isinstance(data, Mapping):
            raise TemplateError(f"템플릿 파일이 사전이 아닙니다: {path}")
        return cls.from_mapping(data, name=str(data.get("name") or path.stem))

    def save(self, path: str | Path | None = None, *, to_user_dir: bool = False) -> Path:
        """YAML(또는 .json)로 저장. 경로를 안 주면 사용자 템플릿 폴더에 저장한다."""
        if path is None:
            target = templates_dir() / f"{self.name}.yaml"
        else:
            target = Path(path)
            if target.is_dir() or target.suffix == "":
                target = target / f"{self.name}.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.lower() in (".yaml", ".yml"):
            import yaml

            target.write_text(yaml.safe_dump(self.to_mapping(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        else:
            target.write_text(json.dumps(self.to_mapping(), ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    # -- 검사 --------------------------------------------------------------
    def validate(self, registry: BlockRegistry | None = None) -> list[str]:
        """쓸 수 있는 템플릿인지 본다 — 문제 목록을 돌려준다(비면 정상)."""
        registry = registry or default_registry()
        problems: list[str] = []
        if not self.name:
            problems.append("템플릿 이름이 비었습니다")
        if not self.blocks:
            problems.append("블럭이 하나도 없습니다")
        for index, spec in enumerate(self.blocks):
            if spec.type not in registry:
                problems.append(f"{index + 1}번째 블럭: 등록되지 않은 종류 '{spec.type}'")
            if spec.type == "line" and spec.pinned and not spec.pinned.startswith("line"):
                problems.append(f"{index + 1}번째 블럭: 구분선 모양은 line1~line9 입니다 ('{spec.pinned}')")
            if spec.type == "text" and spec.pinned and spec.pinned not in blocks.STYLED_LINE_PINS:
                problems.append(f"{index + 1}번째 블럭: text 의 고정값은 head/section 입니다 ('{spec.pinned}')")
        if not any(spec.type == "text" for spec in self.blocks):
            problems.append("본문 블럭(text)이 하나도 없습니다")
        return problems

    @property
    def slots(self) -> list[str]:
        return [spec.slot() for spec in self.blocks]


# ---------------------------------------------------------------------------
# 보관함
# ---------------------------------------------------------------------------


def templates_dir() -> Path:
    """사용자 템플릿 폴더 — ``NB_TEMPLATES_DIR`` 또는 ``~/.components/templates``."""
    env = os.environ.get(ENV_DIR)
    return Path(env).expanduser() if env else Path.home() / TEMPLATE_DIR_NAME


def _read_builtin(name: str) -> Template:
    path = resources.files(BUILTIN_PACKAGE).joinpath(f"{name}.yaml")
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Template.from_mapping(data, name=name)


_BUILTIN_NAMES = ("review", "info", "place", "simple")
_builtin_cache: dict[str, Template] | None = None


def builtin_templates() -> dict[str, Template]:
    global _builtin_cache
    if _builtin_cache is None:
        _builtin_cache = {name: _read_builtin(name) for name in _BUILTIN_NAMES}
    return _builtin_cache


def list_templates() -> list[dict[str, Any]]:
    """내장 + 사용자 템플릿 목록."""
    out: list[dict[str, Any]] = []
    for name, template in builtin_templates().items():
        out.append(
            {
                "name": name,
                "source": "builtin",
                "description": template.description,
                "blocks": len(template.blocks),
                "path": None,
            }
        )
    folder = templates_dir()
    if folder.exists():
        seen = set()
        for path in sorted(folder.glob("*.y*ml")) + sorted(folder.glob("*.json")):
            try:
                template = Template._from_file(path)
            except Exception as error:  # noqa: BLE001 — 깨진 파일 하나가 목록을 막지 않게
                out.append({"name": path.stem, "source": str(path), "error": str(error), "blocks": 0})
                continue
            seen.add(template.name)
            out.append(
                {
                    "name": template.name,
                    "source": "user",
                    "description": template.description,
                    "blocks": len(template.blocks),
                    "path": str(path),
                }
            )
    return out


def save_template(template: Template | Mapping[str, Any], path: str | Path | None = None) -> Path:
    """템플릿 저장 — 사전을 주면 템플릿으로 바꿔 저장한다."""
    item = template if isinstance(template, Template) else Template.from_mapping(template)
    return item.save(path)


def merge_styles(*styles: Mapping[str, Any] | None) -> dict[str, Any]:
    """여러 textStyle 을 앞에서 뒤로 덮어 합친다(뒤가 우선)."""
    out: dict[str, Any] = {}
    for style in styles:
        if style:
            out.update(style)
    return out


def validate_many(templates: Iterable[Template], registry: BlockRegistry | None = None) -> dict[str, list[str]]:
    return {template.name: template.validate(registry) for template in templates}
