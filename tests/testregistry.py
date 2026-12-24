from __future__ import annotations

import pytest

from components.content import blocks
from components.content.registry import BlockContext, BlockRegistry, RegistryError, default_registry


def ctx(**content) -> BlockContext:
    return BlockContext(block_id="SE-custom-1", content=content, text_style={"headingSize": "fs19"})


def test_builtin_registry_has_slots_and_presets() -> None:
    registry = default_registry()
    for slot in blocks.SLOTS:
        assert slot in registry
    assert registry.is_custom("cta")
    assert {"cta", "callout", "notice_box"} <= set(registry.names())


def test_decorator_registration() -> None:
    registry = BlockRegistry.builtin()

    @registry.register("two_lines", description="문단 둘")
    def two_lines(context: BlockContext):
        return [blocks.create_block("text", context.id("1")), blocks.create_block("text", context.id("2"))]

    made = registry.create("two_lines", ctx())
    assert [component["id"] for component in made] == ["SE-custom-1-1", "SE-custom-1-2"]


def test_duplicate_name_is_rejected() -> None:
    registry = BlockRegistry.builtin()
    with pytest.raises(RegistryError):
        registry.register("text", lambda context: None)


def test_alias() -> None:
    registry = BlockRegistry.builtin()
    registry.register("mine", lambda context: [blocks.create_block("text", context.block_id)], aliases=("mm",))
    assert registry.create("mm", ctx())


def test_declarative_preset_formats_content() -> None:
    registry = BlockRegistry.builtin()
    registry.preset(
        "quote_cta",
        {
            "description": "인용 + 링크",
            "blocks": [
                {"type": "quote", "layout": "default_center", "from": "quote"},
                {"type": "link", "url": "{url}"},
            ],
        },
    )
    made = registry.create("quote_cta", ctx(quote="한 줄", url="https://example.com"))
    assert made[0]["value"][0]["nodes"][0]["value"] == "한 줄"
    assert made[1]["link"] == "https://example.com"


def test_preset_text_and_table() -> None:
    registry = BlockRegistry.builtin()
    registry.preset(
        "summary",
        {
            "blocks": [
                {"type": "text", "text": "{title} 요약", "align": "center", "style": {"bold": True}},
                {"type": "table", "rows_from": "rows"},
            ]
        },
    )
    made = registry.create("summary", ctx(title="글", rows=[["항목", "값"], ["무게", "1kg"]]))
    assert made[0]["value"][0]["nodes"][0]["value"] == "글 요약"
    assert made[0]["value"][0]["style"]["align"] == "center"
    assert made[1]["@ctype"] == "table"


def test_preset_head_uses_theme_heading() -> None:
    registry = BlockRegistry.builtin()
    registry.preset("headline", {"blocks": [{"type": "head", "from": "title"}]})
    made = registry.create("headline", ctx(title="소제목\n본문"))
    assert made[0]["value"][0]["nodes"][0]["style"]["fontSizeCode"] == "fs19"
    assert made[0]["value"][0]["nodes"][0]["value"] == "소제목"


def test_notice_box_preset() -> None:
    registry = default_registry()
    made = registry.create(
        "notice_box",
        BlockContext(block_id="SE-nb", content={"title": "예약 안내", "lines": [{"text": "전화", "url": "tel:1"}]}),
    )
    assert made[0]["@ctype"] == "table"
    assert made[0]["rows"][0]["cells"][0]["value"][0]["nodes"][0]["value"] == "예약 안내"


def test_load_definitions_from_mapping(tmp_path) -> None:
    registry = BlockRegistry.builtin()
    path = tmp_path / "blocks.yaml"
    path.write_text(
        "blocks:\n  little:\n    description: 작은 문단\n    blocks:\n      - type: text\n        text: '고정 문구'\n",
        encoding="utf-8",
    )
    added = registry.load(path)
    assert added == ["little"]
    assert registry.create("little", ctx())[0]["value"][0]["nodes"][0]["value"] == "고정 문구"


def test_unknown_block_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        BlockRegistry.builtin().create("없는블럭", ctx())


def test_bad_name_rejected() -> None:
    registry = BlockRegistry.builtin()
    with pytest.raises(RegistryError):
        registry.register("Bad-Name", lambda context: None)


def test_describe_lists_kind() -> None:
    described = {item["name"]: item for item in default_registry().describe()}
    assert described["text"]["kind"] == "builtin"
    assert described["cta"]["kind"] == "preset"
    assert described["notice_box"]["kind"] == "custom"
