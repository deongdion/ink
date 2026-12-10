"""PC 실행기 — 작업 JSON 해석(네트워크·브라우저 없이)."""

from __future__ import annotations

from components import pc_runner


def test_module_imports() -> None:
    # 2026-12-10: docstring 과 import 가 한 줄로 붙어 SyntaxError 였던 자리 — 다시 깨지지 않게
    assert callable(pc_runner.run_job)
    assert callable(pc_runner._open_context)


def test_wrapper_document_is_unwrapped() -> None:
    inner = {"components": [{"@ctype": "text"}]}
    document = pc_runner._document({"version": "2.0.0", "theme": "default", "document": inner})
    assert document["components"] == inner["components"]


def test_plain_document_kept_as_is() -> None:
    document = pc_runner._document({"components": [{"@ctype": "oglink", "layout": "large_image"}]})
    assert document["components"][0]["layout"] == "large_image"


def test_empty_document_gets_components() -> None:
    assert pc_runner._document(None) == {"components": []}
    assert pc_runner._document({}) == {"components": []}
