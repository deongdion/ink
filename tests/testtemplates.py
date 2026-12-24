from __future__ import annotations

import json

import pytest

from components.content.templates import BlockSpec, Template, builtintemplates, listtemplates, templatesdir
from components.content.theme import Theme


def testbuiltinsarevalid() -> None:
    for name, template in builtintemplates().items():
        assert template.validate() == [], name
        assert template.blocks[0].type == "text"
    assert set(builtintemplates()) == {"review", "info", "place", "simple"}


def testslotsstrings() -> None:
    template = Template.load("review")
    assert "text(head)" in template.slots
    assert "text(section)" in template.slots
    assert "quote(defaultcenter)" in template.slots


def teststructuredspec() -> None:
    spec = BlockSpec.parse({"slot": "text(head)", "align": "center"})
    assert (spec.type, spec.pinned, spec.align) == ("text", "head", "center")
    assert spec.slot() == "text(head)"

    spec = BlockSpec.parse("line(line2)")
    assert spec.slot() == "line(line2)"


def testfrommappingandroundtrip() -> None:
    data = {
        "name": "mine",
        "description": "내 템플릿",
        "textStyle": {"headingSize": "fs19"},
        "blocks": ["text(head)", {"type": "image"}, "hashtags"],
    }
    template = Template.frommapping(data)
    again = Template.frommapping(template.tomapping())
    assert again.name == "mine"
    assert again.slots == template.slots
    assert again.textstyle == {"headingSize": "fs19"}


def testsaveandloadbyname(tmp_path, monkeypatch) -> None:
    from components.content import templates as templatesmodule

    monkeypatch.setattr(templatesmodule, "templatesdir", lambda: tmp_path)
    template = Template.frommapping({"name": "customone", "blocks": ["text", "hashtags"]})
    path = template.save()
    assert path.parent == tmp_path
    loaded = Template.load("customone")
    assert loaded.name == "customone"
    listed = {item["name"] for item in listtemplates()}
    assert "customone" in listed


def testsavejson(tmp_path) -> None:
    template = Template.frommapping({"name": "j", "blocks": ["text"]})
    path = template.save(tmp_path / "j.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["name"] == "j"


def testvalidationreportsproblems() -> None:
    template = Template.frommapping({"name": "bad", "blocks": ["text", "nope", "line(nope)"]})
    problems = template.validate()
    assert any("nope" in problem for problem in problems)
    assert any("line1~line9" in problem for problem in problems)


def testmissingtemplateerror() -> None:
    with pytest.raises(Exception, match="찾을 수 없습니다"):
        Template.load("없는템플릿")


def testtemplatesdirdefault() -> None:
    from pathlib import Path

    assert templatesdir() == Path.home() / ".components" / "templates"


def testdefaultthemefillstextstyle() -> None:
    template = Template.load("simple")
    assert template.textstyle == {}
    theme = Theme.default()
    assert theme.textstyle["headingSize"] == "fs19"
