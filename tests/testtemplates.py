from __future__ import annotations

import json

import pytest

from components.content.templates import Spec, Template, builtins, names, home
from components.content.theme import Theme


def testvalid() -> None:
    for name, template in builtins().items():
        assert template.validate() == [], name
        assert template.blocks[0].type == "text"
    assert set(builtins()) == {"review", "info", "place", "simple"}


def teststring() -> None:
    template = Template.load("review")
    assert "text(head)" in template.slots
    assert "text(section)" in template.slots
    assert "quote(defaultcenter)" in template.slots


def testspec() -> None:
    spec = Spec.parse({"slot": "text(head)", "align": "center"})
    assert (spec.type, spec.pinned, spec.align) == ("text", "head", "center")
    assert spec.slot() == "text(head)"

    spec = Spec.parse("line(line2)")
    assert spec.slot() == "line(line2)"


def testtrip() -> None:
    data = {
        "name": "mine",
        "description": "내 템플릿",
        "textStyle": {"headingSize": "fs19"},
        "blocks": ["text(head)", {"type": "image"}, "hashtags"],
    }
    template = Template.read(data)
    again = Template.read(template.dump())
    assert again.name == "mine"
    assert again.slots == template.slots
    assert again.sheet == {"headingSize": "fs19"}


def testinformation(tmp_path, monkeypatch) -> None:
    from components.content import templates as library

    monkeypatch.setattr(library, 'home', lambda: tmp_path)
    template = Template.read({"name": "customone", "blocks": ["text", "hashtags"]})
    path = template.save()
    assert path.parent == tmp_path
    loaded = Template.load("customone")
    assert loaded.name == "customone"
    listed = {item["name"] for item in names()}
    assert "customone" in listed


def testjson(tmp_path) -> None:
    template = Template.read({"name": "j", "blocks": ["text"]})
    path = template.save(tmp_path / "j.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["name"] == "j"


def testproblem() -> None:
    template = Template.read({"name": "bad", "blocks": ["text", "nope", "line(nope)"]})
    problems = template.validate()
    assert any("nope" in problem for problem in problems)
    assert any("line1~line9" in problem for problem in problems)


def testerror() -> None:
    with pytest.raises(Exception, match="찾을 수 없습니다"):
        Template.load("없는템플릿")


def testdefault() -> None:
    from pathlib import Path

    assert home() == Path.home() / ".components" / "templates"


def teststyle() -> None:
    template = Template.load("simple")
    assert template.sheet == {}
    theme = Theme.default()
    assert theme.sheet["head"] == "fs19"
