from __future__ import annotations

import pytest

from components.content import blocks
from components.content.registry import Context, Registry, Error, default


def ctx(**content) -> Context:
    return Context(slug="SE-custom-1", content=content, sheet={"head": "fs19"})


def testinformation() -> None:
    registry = default()
    for slot in blocks.SLOTS:
        assert slot in registry
    assert registry.custom("cta")
    assert {"cta", "callout", 'notice'} <= set(registry.names())


def testcontact() -> None:
    registry = Registry.builtin()

    @registry.register("twolines", description="문단 둘")
    def twolines(context: Context):
        return [blocks.make("text", context.id("1")), blocks.make("text", context.id("2"))]

    made = registry.create("twolines", ctx())
    assert [component["id"] for component in made] == ["SE-custom-1-1", "SE-custom-1-2"]


def testbusiness() -> None:
    registry = Registry.builtin()
    with pytest.raises(Error):
        registry.register("text", lambda context: None)


def testonline() -> None:
    registry = Registry.builtin()
    registry.register("mine", lambda context: [blocks.make("text", context.slug)], aliases=("mm",))
    assert registry.create("mm", ctx())


def testservices() -> None:
    registry = Registry.builtin()
    registry.preset(
        "quotecta",
        {
            "description": "인용 + 링크",
            "blocks": [
                {"type": "quote", "layout": "defaultcenter", "from": "quote"},
                {"type": "link", "url": "{url}"},
            ],
        },
    )
    made = registry.create("quotecta", ctx(quote="한 줄", url="https://example.com"))
    assert made[0]["value"][0]["nodes"][0]["value"] == "한 줄"
    assert made[1]["link"] == "https://example.com"


def testtable() -> None:
    registry = Registry.builtin()
    registry.preset(
        "summary",
        {
            "blocks": [
                {"type": "text", "text": "{title} 요약", "align": "center", "style": {"bold": True}},
                {"type": "table", "rowsfrom": "rows"},
            ]
        },
    )
    made = registry.create("summary", ctx(title="글", rows=[["항목", "값"], ["무게", "1kg"]]))
    assert made[0]["value"][0]["nodes"][0]["value"] == "글 요약"
    assert made[0]["value"][0]["style"]["align"] == "center"
    assert made[1]["@ctype"] == "table"


def testheading() -> None:
    registry = Registry.builtin()
    registry.preset("headline", {"blocks": [{"type": "head", "from": "title"}]})
    made = registry.create("headline", ctx(title="소제목\n본문"))
    assert made[0]["value"][0]["nodes"][0]["style"]["fontSizeCode"] == "fs19"
    assert made[0]["value"][0]["nodes"][0]["value"] == "소제목"


def testpreset() -> None:
    registry = default()
    made = registry.create(
        'notice',
        Context(slug="SE-nb", content={"title": "예약 안내", "lines": [{"text": "전화", "url": "tel:1"}]}),
    )
    assert made[0]["@ctype"] == "table"
    assert made[0]["rows"][0]["cells"][0]["value"][0]["nodes"][0]["value"] == "예약 안내"


def testmapping(tmp_path) -> None:
    registry = Registry.builtin()
    path = tmp_path / "blocks.yaml"
    path.write_text(
        "blocks:\n  little:\n    description: 작은 문단\n    blocks:\n      - type: text\n        text: '고정 문구'\n",
        encoding="utf-8",
    )
    added = registry.load(path)
    assert added == ["little"]
    assert registry.create("little", ctx())[0]["value"][0]["nodes"][0]["value"] == "고정 문구"


def testerror() -> None:
    with pytest.raises(KeyError):
        Registry.builtin().create("없는블럭", ctx())


def testrejected() -> None:
    registry = Registry.builtin()
    with pytest.raises(Error):
        registry.register("Bad-Name", lambda context: None)


def testkind() -> None:
    described = {item["name"]: item for item in default().describe()}
    assert described["text"]["kind"] == "builtin"
    assert described["cta"]["kind"] == "preset"
    assert described['notice']["kind"] == "custom"
