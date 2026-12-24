"""커스텀 블럭 레지스트리 — 기본 블럭에 없는 내 블럭을 등록하고 템플릿에서 쓴다.

두 가지 길이 있다.

1. **Python 데코레이터** — 자유도가 높다. 원하는 블럭을 몇 개든 돌려준다::

       from components import BlockRegistry

       registry = BlockRegistry.builtin()

       @registry.register("cta", description="가운데 문구 + 링크 카드")
       def cta(ctx):
           return [
               blocks.text_block(ctx.id("t"), ctx.get("text"), align="center"),
               blocks.create_block("link", ctx.id("l")),
           ]

2. **JSON/YAML 정의** — 코드 없이 조합만으로 만든다::

       blocks:
         cta:
           description: 가운데 문구 + 링크
           blocks:
             - type: text
               from: text
               align: center
               style: {bold: true}
             - type: link
               url: "{url}"

템플릿 슬롯에서는 등록한 이름을 그대로 쓴다: ``["title", "cta", "hashtags"]``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import blocks, tables
from ..errors import ComponentError

NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_FIELD = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_.]*)\}")
_ESCAPE = "\x00NB_OPEN\x00"


class RegistryError(ComponentError, ValueError):
    """등록·정의가 잘못됐을 때."""

    code = "TEMPLATE_INVALID"
    exit_code = 2


@dataclass
class BlockContext:
    """블럭 하나를 만들 때 넘기는 재료.

    ``content`` 는 채우기 단계의 콘텐츠 사전이다(템플릿만 만들 때는 비어 있다).
    ``id(part)`` 는 ``<블럭 id>-<part>`` 를 만든다 — 한 블럭이 여러 컴포넌트를
    낼 때 겹치지 않게 한다.
    """

    block_id: str
    pinned: str | None = None
    content: Mapping[str, Any] = field(default_factory=dict)
    text_style: Mapping[str, Any] = field(default_factory=dict)
    index: int = 0

    def id(self, part: str = "") -> str:
        return self.block_id if not part else f"{self.block_id}-{part}"

    def get(self, key: str, default: Any = "") -> Any:
        value: Any = self.content
        for step in key.split("."):
            if isinstance(value, Mapping) and step in value:
                value = value[step]
            else:
                return default
        return value

    @property
    def heading(self) -> dict[str, Any]:
        return blocks.head_style(self.text_style)


Factory = Callable[[BlockContext], Any]


@dataclass
class Entry:
    name: str
    factory: Factory
    description: str = ""
    kind: str = "custom"  # builtin | custom | preset
    aliases: tuple[str, ...] = ()
    definition: Any = None


class BlockRegistry:
    """블럭 이름 → 만드는 함수. 기본 블럭도 여기 들어 있어 한눈에 보인다."""

    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}

    # -- 만들기 ------------------------------------------------------------
    @classmethod
    def builtin(cls) -> "BlockRegistry":
        """기본 블럭 + 내장 프리셋(cta·callout·notice_box)."""
        registry = cls()
        registry._install_builtins()
        return registry

    def _install_builtins(self) -> None:
        descriptions = {
            "text": "본문 문단(줄바꿈 하나가 문단 하나)",
            "image": "사진 한 장",
            "sticker": "스티커(정적/애니메이션 팩)",
            "quote": "인용구 — quote(default_center) 처럼 모양+정렬",
            "line": "가로 구분선 — line(line5)",
            "link": "링크 카드(oglink)",
            "table": "표 — 마크다운 표를 넣으면 자동 변환",
            "hashtags": "해시태그 줄",
            "newline": "빈 줄(빈 본문 블럭)",
            "hidden": "네이버 사진 주소를 그대로 가리키는 사진",
            "dummy": "사진 한 장을 5조각 콜라주로",
            "map": "네이버 지도 — map(<placeId>)",
        }
        for slot in blocks.SLOTS:
            self._entries[slot] = Entry(
                slot,
                lambda ctx, _slot=slot: blocks.create_block(_slot, ctx.block_id, ctx.pinned),
                descriptions.get(slot, ""),
                "builtin",
            )
        # 프리셋 — 코드 없이 조합으로 만든 블럭
        self.preset(
            "cta",
            {
                "description": "가운데 굵은 문구 한 줄 + 링크 카드",
                "blocks": [
                    {"type": "text", "from": "text", "align": "center", "style": {"bold": True}},
                    {"type": "blank"},
                    {"type": "link", "url": "{url}"},
                ],
            },
        )
        self.preset(
            "callout",
            {
                "description": "가운데 정렬 인용구 한 칸",
                "blocks": [
                    {"type": "quote", "layout": "default_center", "from": "text"},
                ],
            },
        )
        self.register(
            "notice_box",
            self._notice_box,
            description="테두리 안내 박스 — title + lines(줄마다 {text, url})",
        )

    # -- 등록 --------------------------------------------------------------
    def register(
        self,
        name: str,
        factory: Factory | None = None,
        *,
        aliases: Iterable[str] = (),
        description: str = "",
        replace: bool = False,
    ):
        """블럭을 등록한다. ``@registry.register("이름")`` 또는 직접 호출."""
        self._check_name(name, replace)

        def install(function: Factory) -> Factory:
            self._entries[name] = Entry(
                name,
                function,
                description or (function.__doc__ or "").strip().split("\n")[0],
                "custom",
                tuple(aliases),
            )
            for alias in aliases:
                self._check_name(alias, replace)
                self._entries[alias] = self._entries[name]
            return function

        return install(factory) if factory is not None else install

    def preset(
        self,
        name: str,
        definition: Any,
        *,
        aliases: Iterable[str] = (),
        description: str = "",
        replace: bool = False,
    ) -> None:
        """선언형 정의(JSON/YAML 과 같은 모양)를 블럭으로 등록한다."""
        self._check_name(name, replace)
        factory, spec = compile_preset(definition)
        self._entries[name] = Entry(
            name,
            factory,
            description or str(spec.get("description") or ""),
            "preset",
            tuple(aliases),
            definition,
        )
        for alias in aliases:
            self._check_name(alias, replace)
            self._entries[alias] = self._entries[name]

    def load(self, source: Mapping[str, Any] | str | Path, *, replace: bool = False) -> list[str]:
        """JSON/YAML 정의 파일(또는 사전)에서 여러 블럭을 한 번에 등록한다.

        모양::

            blocks:
              cta:
                description: ...
                blocks: [ {type: text, ...}, ... ]
        """
        data = _read_definition(source)
        if not isinstance(data, Mapping):
            raise RegistryError("블럭 정의는 사전이어야 합니다")
        items = data.get("blocks", data)
        if not isinstance(items, Mapping):
            raise RegistryError("'blocks' 아래에 블럭 정의를 두세요")
        added = []
        for name, spec in items.items():
            if name.startswith("_"):
                continue
            if isinstance(spec, Mapping):
                self.preset(
                    name,
                    spec,
                    aliases=spec.get("aliases") or (),
                    description=str(spec.get("description") or ""),
                    replace=replace,
                )
            else:
                raise RegistryError(f"'{name}' 정의는 사전이어야 합니다")
            added.append(name)
        return added

    # -- 쓰기 --------------------------------------------------------------
    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def is_custom(self, name: str) -> bool:
        """기본 슬롯이 아닌 내가 등록한 블럭인가."""
        return name in self._entries and self._entries[name].kind != "builtin"

    def entry(self, name: str) -> Entry:
        if name not in self._entries:
            near = ", ".join(self.names()[:12])
            raise KeyError(f"등록되지 않은 블럭 '{name}' — 쓸 수 있는 이름: {near} …")
        return self._entries[name]

    def create(self, name: str, ctx: BlockContext) -> list[dict[str, Any]]:
        """블럭을 만든다 — 한 블럭이 컴포넌트 여럿을 낼 수 있어 목록으로 돌려준다."""
        made = self.entry(name).factory(ctx)
        if made is None:
            return []
        items = made if isinstance(made, (list, tuple)) else [made]
        out: list[dict[str, Any]] = []
        for index, item in enumerate(items):
            if not isinstance(item, Mapping):
                raise RegistryError(f"블럭 '{name}' 이 컴포넌트 사전이 아닌 값을 냈습니다")
            component = dict(item)
            component.setdefault("id", ctx.id(str(index + 1)))
            out.append(component)
        return out

    def names(self) -> list[str]:
        return [name for name, entry in self._entries.items() if entry.name == name]

    def describe(self) -> list[dict[str, Any]]:
        """``nbblog blocks`` 가 내는 목록."""
        seen = set()
        out = []
        for entry in self._entries.values():
            if entry.name in seen:
                continue
            seen.add(entry.name)
            out.append(
                {
                    "name": entry.name,
                    "kind": entry.kind,
                    "description": entry.description,
                    "aliases": list(entry.aliases),
                }
            )
        return sorted(out, key=lambda item: (item["kind"] != "builtin", item["name"]))

    # -- 내부 --------------------------------------------------------------
    def _check_name(self, name: str, replace: bool) -> None:
        if not NAME.match(name or ""):
            raise RegistryError(f"블럭 이름은 소문자·숫자·밑줄 2~41자입니다: '{name}'")
        if name in self._entries and not replace:
            raise RegistryError(f"이미 있는 블럭 이름입니다: '{name}' (replace=True 로 덮어쓰기)")

    @staticmethod
    def _notice_box(ctx: BlockContext) -> dict[str, Any]:
        lines = ctx.get("lines") or []
        made = []
        for line in lines:
            if isinstance(line, Mapping):
                made.append({"text": str(line.get("text") or ""), "url": str(line.get("url") or "")})
            else:
                made.append({"text": str(line), "url": ""})
        return tables.box(ctx.block_id, str(ctx.get("title") or ctx.pinned or ""), made)


# ---------------------------------------------------------------------------
# 선언형 정의 → 함수
# ---------------------------------------------------------------------------


def compile_preset(definition: Any) -> tuple[Factory, dict[str, Any]]:
    """``{blocks: [...]}`` 정의를 블럭 함수로 바꾼다."""
    if isinstance(definition, list):
        spec: dict[str, Any] = {"blocks": definition}
    elif isinstance(definition, Mapping):
        spec = dict(definition)
    else:
        raise RegistryError("프리셋은 단계 목록이거나 {blocks: [...]} 사전이어야 합니다")
    steps = spec.get("blocks")
    if not isinstance(steps, list) or not steps:
        raise RegistryError("프리셋에 'blocks' 단계 목록이 필요합니다")

    def factory(ctx: BlockContext) -> list[dict[str, Any]]:
        counter = {"n": 0}

        def next_id() -> str:
            counter["n"] += 1
            return ctx.id("" if counter["n"] == 1 else str(counter["n"]))

        return _steps(steps, ctx, next_id)

    return factory, spec


def _steps(steps: list[Any], ctx: BlockContext, next_id: Callable[[], str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in steps:
        if isinstance(step, str):
            step = {"type": step}
        if not isinstance(step, Mapping):
            raise RegistryError("프리셋 단계는 문자열이거나 사전이어야 합니다")
        kind = str(step.get("type") or "text")
        if kind == "blocks":
            out.extend(_steps(list(step.get("blocks") or []), ctx, next_id))
            continue
        if kind == "blank":
            out.append(blocks.text_block(next_id(), "", align=step.get("align")))
            continue
        if kind in ("text", "head"):
            value = _text_of(step, ctx)
            style = dict(step.get("style") or {})
            align = step.get("align")
            if kind == "head":
                parts = blocks.with_head(
                    [{"text": value, "style": style}] if value else [], ctx.heading["style"],
                    None,
                )
                out.append(blocks.text_block(next_id(), parts, align=align))
            else:
                parts = [{"text": value, "style": style}] if value else ""
                out.append(blocks.text_block(next_id(), parts, align=align))
            continue
        if kind == "quote":
            block = blocks.create_block("quote", next_id(), step.get("layout") or step.get("pinned"))
            value = _text_of(step, ctx)
            align = step.get("align") or blocks.paragraph_align(block)
            block["value"] = [blocks.paragraph(block["id"], value, align)]
            out.append(block)
            continue
        if kind == "table":
            rows = step.get("rows", ctx.get(str(step.get("rows_from") or ""), None))
            block = blocks.create_block("table", next_id())
            if rows:
                normalized = tables.normalize_rows(rows)
                if normalized:
                    block = tables.component(block["id"], normalized, header=step.get("header", True) is not False)
            out.append(block)
            continue
        if kind == "link":
            block = blocks.create_block("link", next_id(), step.get("pinned"))
            block["link"] = _format(str(step.get("url") or ctx.get("url") or ""), ctx)
            block["title"] = _format(str(step.get("title") or ""), ctx)
            block["description"] = _format(str(step.get("description") or ""), ctx)
            out.append(block)
            continue
        if kind == "image":
            block = blocks.create_block("image", next_id(), step.get("pinned"))
            src = str(step.get("src") or ctx.get("src") or "")
            if src:
                block["src"] = _format(src, ctx)
            out.append(block)
            continue
        if kind == "hidden":
            src = str(step.get("src") or ctx.get("src") or "")
            if not src:
                continue
            block = blocks.create_block("hidden", next_id(), step.get("pinned"))
            block["src"] = _format(src, ctx)
            out.append(block)
            continue
        if kind == "dummy":
            out.extend(blocks.dummy_blocks(next_id(), step.get("pinned")))
            continue
        if kind == "sticker":
            block = blocks.create_block("sticker", next_id(), step.get("pinned"))
            if step.get("pack"):
                block["packCode"] = str(step["pack"])
            if step.get("seq") is not None:
                block["seq"] = int(step["seq"])  # type: ignore[arg-type]
            block["thumbnail"] = {
                **block.get("thumbnail", {}),
                "src": blocks.sticker_url(block["packCode"], int(block["seq"])),
            }
            out.append(block)
            continue
        if kind == "hashtags":
            block = blocks.create_block("hashtags", next_id())
            tags = ctx.get("hashtags") or []
            if tags:
                block["value"] = [blocks.paragraph(block["id"], " ".join(_tags(tags)))]
            out.append(block)
            continue
        if kind == "map":
            place = ctx.get("place") or {}
            pinned = str(step.get("pinned") or (place or {}).get("placeId") or "")
            block = blocks.create_block("map", next_id(), pinned)
            if place:
                block = blocks.map_component(block["id"], place)
            out.append(block)
            continue
        if kind == "line":
            out.append(blocks.create_block("line", next_id(), step.get("layout") or step.get("pinned")))
            continue
        raise RegistryError(f"프리셋 단계에 모르는 type: '{kind}'")
    return out


def _text_of(step: Mapping[str, Any], ctx: BlockContext) -> str:
    if "text" in step:
        return _format(str(step.get("text") or ""), ctx)
    key = str(step.get("from") or "text")
    value = ctx.get(key, "")
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(item) for item in value)
    return str(value or "")


def _format(template: str, ctx: BlockContext) -> str:
    """``{title}`` · ``{url}`` 같은 자리를 콘텐츠 값으로 채운다. 없는 값은 빈 글자."""
    if not template:
        return ""
    text = template.replace("{{", _ESCAPE).replace("}}", "}")
    text = _FIELD.sub(lambda match: str(ctx.get(match.group(1), "") or ""), text)
    return text.replace(_ESCAPE, "{")


def _tags(tags: Any) -> list[str]:
    out = []
    for raw in tags or []:
        tag = str(raw).strip().lstrip("#").strip()
        if tag:
            out.append(f"#{tag}")
    return out


def _read_definition(source: Mapping[str, Any] | str | Path) -> Any:
    if isinstance(source, Mapping):
        return source
    path = Path(source)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        import yaml

        return yaml.safe_load(text) or {}
    return json.loads(text)


_default: BlockRegistry | None = None


def default_registry() -> BlockRegistry:
    """내장 블럭 + 프리셋이 든 기본 레지스트리(프로세스당 하나)."""
    global _default
    if _default is None:
        _default = BlockRegistry.builtin()
    return _default


def load_definitions(registry: BlockRegistry, paths: Iterable[str | Path], *, replace: bool = False) -> list[str]:
    """정의 파일 여럿을 한 레지스트리에 등록하고 등록된 이름을 돌려준다."""
    added: list[str] = []
    for path in paths:
        added.extend(registry.load(path, replace=replace))
    return added
