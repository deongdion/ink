from __future__ import annotations

import json

import pytest

from components.content.templates import BlockSpec, Template, builtin_templates, list_templates, templates_dir
from components.content.theme import Theme


def test_builtins_are_valid() -> None:
    for name, template in builtin_templates().items():
        assert template.validate() == [], name
        assert template.blocks[0].type == "text"
    assert set(builtin_templates()) == {"review", "info", "place", "simple"}


def test_slots_strings() -> None:
    template = Template.load("review")
    assert "text(head)" in template.slots
    assert "text(section)" in template.slots
    assert "quote(default_center)" in template.slots


def test_structured_spec() -> None:
    spec = BlockSpec.parse({"slot": "text(head)", "align": "center"})
    assert (spec.type, spec.pinned, spec.align) == ("text", "head", "center")
    assert spec.slot() == "text(head)"

    spec = BlockSpec.parse("line(line2)")
    assert spec.slot() == "line(line2)"


def test_from_mapping_and_roundtrip() -> None:
    data = {
        "name": "mine",
        "description": "내 템플릿",
        "textStyle": {"headingSize": "fs19"},
        "blocks": ["text(head)", {"type": "image"}, "hashtags"],
    }
    template = Template.from_mapping(data)
    again = Template.from_mapping(template.to_mapping())
    assert again.name == "mine"
    assert again.slots == template.slots
    assert again.text_style == {"headingSize": "fs19"}


def test_save_and_load_by_name(tmp_path, monkeypatch) -> None:
    from components.content import templates as templates_module

    monkeypatch.setattr(templates_module, "templates_dir", lambda: tmp_path)
    template = Template.from_mapping({"name": "custom_one", "blocks": ["text", "hashtags"]})
    path = template.save()
    assert path.parent == tmp_path
    loaded = Template.load("custom_one")
    assert loaded.name == "custom_one"
    listed = {item["name"] for item in list_templates()}
    assert "custom_one" in listed


def test_save_json(tmp_path) -> None:
    template = Template.from_mapping({"name": "j", "blocks": ["text"]})
    path = template.save(tmp_path / "j.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["name"] == "j"


def test_validation_reports_problems() -> None:
    template = Template.from_mapping({"name": "bad", "blocks": ["text", "nope", "line(nope)"]})
    problems = template.validate()
    assert any("nope" in problem for problem in problems)
    assert any("line1~line9" in problem for problem in problems)


def test_missing_template_error() -> None:
    with pytest.raises(Exception, match="찾을 수 없습니다"):
        Template.load("없는템플릿")


def test_templates_dir_default() -> None:
    from pathlib import Path

    assert templates_dir() == Path.home() / ".components" / "templates"


def test_default_theme_fills_text_style() -> None:
    template = Template.load("simple")
    assert template.text_style == {}
    theme = Theme.default()
    assert theme.text_style["headingSize"] == "fs19"
