from __future__ import annotations

import json
from pathlib import Path

import pytest

from components import cli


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


def test_help(capsys) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["--help"])
    assert caught.value.code == 0
    text = capsys.readouterr().out
    for command in ("blocks", "template", "fill", "preview", "payload", "bridge-js", "theme", "session", "publish", "post", "categories", "pc", "sanitize", "example"):
        assert command in text
    for removed in ("stats", "adpost", "analyze", "audit", "keyword", "neighbors", "mcp"):
        assert f" {removed} " not in text


def test_unknown_command_is_json_usage_error(capsys) -> None:
    code, data = run(capsys, "nosuch")
    assert code == 2
    assert data["ok"] is False
    assert data["code"] == "USAGE_ERROR"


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


def test_template_invalid_is_coded_error(capsys) -> None:
    code, data = run(capsys, "template", "show", "no-such-template")
    assert code == 2
    assert data["ok"] is False and data["code"] == "TEMPLATE_INVALID"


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
    assert data["code"] == "CONTENT_INVALID"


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


def test_categories_command(capsys, monkeypatch) -> None:
    from components import categories as categories_mod

    def fake(blog_id: str, **kwargs: object) -> dict:
        assert blog_id == "myblog"
        return {
            "blogId": blog_id,
            "count": 2,
            "postCount": 5,
            "flat": [
                {"no": "1", "name": "여행 준비", "depth": 0, "postCount": 3},
                {"no": "24", "name": "출국 준비", "depth": 1, "postCount": 2},
            ],
            "tree": [],
        }

    monkeypatch.setattr(categories_mod, "fetch_categories", fake)
    code, data = run(capsys, "categories", "--blog-id", "myblog")
    assert code == 0 and data["ok"] is True
    assert data["count"] == 2
    assert "여행 준비" in data["text"]


def test_categories_command_reports_error(capsys, monkeypatch) -> None:
    from components import categories as categories_mod

    def fake(blog_id: str, **kwargs: object) -> dict:
        raise categories_mod.CategoryError("블로그를 찾지 못했습니다", status=404)

    monkeypatch.setattr(categories_mod, "fetch_categories", fake)
    code, data = run(capsys, "categories", "--blog-id", "nobody")
    assert code == 1 and data["ok"] is False
    assert data["code"] == "CATEGORY_NOT_FOUND"
    assert data["status"] == 404


def test_session_import_and_status(capsys, tmp_path) -> None:
    state = tmp_path / "state.json"
    code, data = run(capsys, "session", "import", "--cookie", "NID_AUT=secret1; NID_SES=secret2", "--out", str(state))
    assert data["ok"] is True
    assert data["session"]["hasLogin"] is True
    assert "NID_AUT" in data["session"]["names"]
    assert "secret1" not in json.dumps(data["session"])
    assert "secret2" not in json.dumps(data["session"])
    code, data = run(capsys, "session", "status", "--storage-state", str(state))
    assert data["found"] is True and data["hasLogin"] is True
    assert data["expiresAt"] is None


def test_session_status_missing_is_ok_but_not_logged_in(capsys, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("NB_STORAGE_STATE", raising=False)
    code, data = run(capsys, "session", "status", "--storage-state", str(tmp_path / "none.json"))
    assert code == 0
    assert data["ok"] is True and data["found"] is False and data["hasLogin"] is False


def test_session_status_check_missing_is_coded_error(capsys, tmp_path) -> None:
    code, data = run(capsys, "session", "status", "--storage-state", str(tmp_path / "none.json"), "--check")
    assert code == 1
    assert data["ok"] is False and data["code"] == "SESSION_MISSING"


def test_session_status_check_uses_http_check(capsys, tmp_path, monkeypatch) -> None:
    state = tmp_path / "state.json"
    run(capsys, "session", "import", "--cookie", "NID_AUT=a; NID_SES=b", "--out", str(state))
    from components import session

    monkeypatch.setattr(
        session,
        "check_session",
        lambda **kw: {"logged_in": True, "blog_id": "myblog", "nick_name": "나", "http_status": 200},
    )
    code, data = run(capsys, "session", "status", "--storage-state", str(state), "--check")
    assert code == 0 and data["ok"] is True
    assert data["checked"] == {"loggedIn": True, "blogId": "myblog", "nickName": "나"}

    monkeypatch.setattr(
        session,
        "check_session",
        lambda **kw: {"logged_in": False, "blog_id": None, "nick_name": None, "http_status": 200, "reason": "만료"},
    )
    code, data = run(capsys, "session", "status", "--storage-state", str(state), "--check")
    assert code == 1 and data["ok"] is False and data["code"] == "SESSION_EXPIRED"


def test_session_pair_writes_token_without_echo(capsys, tmp_path, monkeypatch) -> None:
    token_file = tmp_path / "receiver-token"
    monkeypatch.setenv("NB_RECEIVER_TOKEN_FILE", str(token_file))
    code, data = run(capsys, "session", "pair")
    assert code == 0 and data["ok"] is True
    assert data["tokenFile"] == str(token_file)
    raw = token_file.read_text(encoding="utf-8").strip()
    assert len(raw) >= 32
    assert raw not in json.dumps(data)
    code, data = run(capsys, "session", "pair", "--rotate")
    assert data["rotated"] is True
    assert token_file.read_text(encoding="utf-8").strip() != raw


def test_session_clear(capsys, tmp_path) -> None:
    state = tmp_path / "state.json"
    run(capsys, "session", "import", "--cookie", "NID_AUT=a; NID_SES=b", "--out", str(state))
    code, data = run(capsys, "session", "clear", "--storage-state", str(state))
    assert data["removed"] is True
    assert not state.exists()


def _dry_run_document(tmp_path) -> Path:
    document = {
        "components": [
            {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "제목"}]}]},
            {"@ctype": "text", "value": [{"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": "본문"}]}]},
        ]
    }
    path = tmp_path / "doc.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def test_publish_reads_blog_id_from_env(capsys, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NB_BLOG_ID", "myblog")
    code, data = run(capsys, "publish", "--document", str(_dry_run_document(tmp_path)), "--dry-run")
    assert code == 0
    assert data["blogId"] == "myblog"


def test_publish_without_blog_id_is_coded_error(capsys, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("NB_BLOG_ID", raising=False)
    code, data = run(capsys, "publish", "--document", str(_dry_run_document(tmp_path)), "--dry-run")
    assert code == 2
    assert data["ok"] is False
    assert data["code"] == "BLOG_ID_MISSING"
    assert "NB_BLOG_ID" in data["error"]


def test_categories_without_blog_id_is_coded_error(capsys, monkeypatch) -> None:
    monkeypatch.delenv("NB_BLOG_ID", raising=False)
    code, data = run(capsys, "categories")
    assert code == 2 and data["ok"] is False and data["code"] == "BLOG_ID_MISSING"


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
        "myblog",
        "--mode",
        "schedule",
        "--at",
        "2099-01-02 09:07",
        "--dry-run",
    )
    assert data["ok"] is True
    assert data["dryRun"] is True
    assert data["dialog"]["date"] == "2099. 01. 02"


def test_publish_invalid_schedule_is_coded(capsys, tmp_path) -> None:
    code, data = run(
        capsys,
        "publish",
        "--document",
        str(_dry_run_document(tmp_path)),
        "--blog-id",
        "myblog",
        "--mode",
        "schedule",
        "--at",
        "2020-01-01 09:00",
        "--dry-run",
    )
    assert code == 2 and data["ok"] is False and data["code"] == "SCHEDULE_INVALID"


def test_publish_invalid_visibility_is_coded(capsys, tmp_path) -> None:
    code, data = run(
        capsys,
        "publish",
        "--document",
        str(_dry_run_document(tmp_path)),
        "--blog-id",
        "myblog",
        "--visibility",
        "everyone",
        "--dry-run",
    )
    assert code == 2 and data["ok"] is False and data["code"] == "VISIBILITY_NOT_FOUND"


def test_post_dry_run(capsys, tmp_path) -> None:
    content = {
        "title": "제목",
        "texts": ["첫 칸", "둘째 칸"],
        "hashtags": ["태그"],
        "images": [[{"url": "https://example.com/a.png", "width": 1200, "height": 800}]],
    }
    content_path = tmp_path / "content.json"
    content_path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    doc_path = tmp_path / "doc.json"
    code, data = run(
        capsys,
        "post",
        "--template",
        "simple",
        "--content",
        str(content_path),
        "--out",
        str(doc_path),
        "--mode",
        "draft",
        "--category",
        "여행",
        "--tags",
        "가,나",
        "--dry-run",
    )
    assert code == 0 and data["ok"] is True
    assert data["dryRun"] is True and data["mode"] == "draft"
    assert data["dialog"]["category"] == "여행"
    assert data["dialog"]["tags"] == ["가", "나"]
    assert data["components"] >= 3
    assert doc_path.exists()
    assert data["document"] is None
