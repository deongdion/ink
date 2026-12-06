from __future__ import annotations

import json
from pathlib import Path

import pytest

from nb_components import cli


def run(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    text = captured.out.strip()
    assert text, captured.err
    return code, json.loads(text)


def test_version(capsys) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["--version"])
    assert caught.value.code == 0


def test_blocks(capsys) -> None:
    code, data = run(capsys, "blocks")
    assert code == 0 and data["ok"] is True
    assert any(block["name"] == "cta" for block in data["blocks"])


def test_blocks_show(capsys) -> None:
    code, data = run(capsys, "blocks", "--show", "cta")
    assert data["ok"] is True
    assert data["kind"] == "preset"


def test_templates(capsys) -> None:
    code, data = run(capsys, "template", "list")
    assert data["ok"] is True
    assert {item["name"] for item in data["templates"]} >= {"review", "simple"}


def test_template_validate(capsys) -> None:
    code, data = run(capsys, "template", "validate", "review", "simple")
    assert data["ok"] is True


def test_template_build(capsys, tmp_path) -> None:
    out = tmp_path / "doc.json"
    code, data = run(capsys, "template", "build", "simple", "--out", str(out))
    assert data["ok"] is True
    document = json.loads(out.read_text(encoding="utf-8"))["document"]
    assert document["components"][0]["@ctype"] == "documentTitle"


def test_fill_payload_preview_and_bridge(capsys, tmp_path) -> None:
    photo = tmp_path / "a.png"
    photo.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "hashtags": ["태그"],
        "images": [[{"url": str(photo), "width": 1200, "height": 800}]],
    }
    content_path = tmp_path / "content.json"
    content_path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    doc_path = tmp_path / "doc.json"
    preview_path = tmp_path / "preview.html"
    code, data = run(
        capsys,
        "fill",
        "--template",
        "simple",
        "--content",
        str(content_path),
        "--out",
        str(doc_path),
        "--preview",
        str(preview_path),
    )
    assert data["ok"] is True
    assert data["complete"] is True
    assert preview_path.exists()

    code, data = run(capsys, "payload", "--document", str(doc_path), "--out", str(tmp_path / "payload.json"))
    assert data["ok"] is True
    payload = json.loads((tmp_path / "payload.json").read_text(encoding="utf-8"))
    assert payload["document"]["components"][0]["@ctype"] == "documentTitle"

    code, data = run(capsys, "bridge-js", "--document", str(doc_path), "--out", str(tmp_path / "bridge"))
    assert data["ok"] is True
    assert any(path.endswith("RUN.md") for path in data["files"])


def test_fill_strict_exit_code(capsys, tmp_path) -> None:
    content_path = tmp_path / "c.json"
    content_path.write_text(json.dumps({"title": "제목", "texts": ["하나"]}), encoding="utf-8")
    code, data = run(capsys, "fill", "--template", "simple", "--content", str(content_path), "--strict")
    assert code == 2
    assert data["ok"] is False


def test_theme_commands(capsys, tmp_path) -> None:
    code, data = run(capsys, "theme", "list")
    assert {item["name"] for item in data["themes"]} >= {"default", "classic"}
    code, data = run(capsys, "theme", "show", "default")
    assert data["theme"]["font_family"] == "nanumsquare"
    out = tmp_path / "theme.yaml"
    code, data = run(capsys, "theme", "export", "classic", "--out", str(out))
    assert out.exists()


def test_example(capsys, tmp_path) -> None:
    code, data = run(capsys, "example", "--out", str(tmp_path))
    assert data["ok"] is True
    assert (tmp_path / "content.yaml").exists()
    assert (tmp_path / "template.yaml").exists()


def test_session_import_and_info(capsys, tmp_path) -> None:
    state = tmp_path / "state.json"
    code, data = run(capsys, "session", "import", "--cookie", "NID_AUT=a; NID_SES=b", "--out", str(state))
    assert data["ok"] is True
    assert data["session"]["has_login"] is True
    code, data = run(capsys, "session", "info", "--storage-state", str(state))
    assert data["found"] is True


def test_stats_without_session(capsys, monkeypatch) -> None:
    for name in ("NAVER_COOKIE", "NAVER_NID_AUT", "NAVER_NID_SES", "NB_STORAGE_STATE"):
        monkeypatch.delenv(name, raising=False)
    from nb_components import session

    monkeypatch.setattr(session, "DEFAULT_STATE", "/nonexistent/state.json")
    code, data = run(capsys, "stats", "--storage-state", "/nonexistent/state.json")
    assert code == 1
    assert data["ok"] is False
    assert "세션" in data["error"]


def test_adpost_without_session(capsys, monkeypatch) -> None:
    for name in ("NAVER_COOKIE", "NAVER_NID_AUT", "NAVER_NID_SES", "NB_STORAGE_STATE"):
        monkeypatch.delenv(name, raising=False)
    from nb_components import session

    monkeypatch.setattr(session, "DEFAULT_STATE", "/nonexistent/state.json")
    code, data = run(capsys, "adpost", "--storage-state", "/nonexistent/state.json")
    assert code == 1
    assert data["ok"] is False


def test_publish_dry_run(capsys, tmp_path) -> None:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"@type": "textNode", "@ctype": "textNode", "value": "제목"}]}]},
            {"@ctype": "text", "value": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "본문"}]}]},
        ]
    }
    path = tmp_path / "doc.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    code, data = run(
        capsys,
        "publish",
        "--document",
        str(path),
        "--blog-id",
        "deongdion",
        "--mode",
        "schedule",
        "--at",
        "2099-01-02 09:07",
        "--dry-run",
    )
    assert data["ok"] is True
    assert data["dryRun"] is True
    assert data["dialog"]["date"] == "2099. 01. 02"
