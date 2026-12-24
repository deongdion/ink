"""이름이 어긋나거나 겹쳐 조용히 깨지는 것을 막는다."""

from __future__ import annotations

import importlib
import json
import pkgutil
import re

import pytest

import components
from components import fill, guide, session
from components.content import publishform
from components.editor import jsbridge
from components.errors import DENIED, MISSING, Fault
from components.publish import Plan, dialog, verify
from components.session import link, remote


def testfunctions() -> None:
    """bridge.js 는 한 함수로 합쳐진다 — 같은 이름은 뒤엣것이 앞엣것을 덮는다."""
    names = re.findall(r"^  (?:async )?function (\w+)\(", jsbridge.source(), re.M)
    assert sorted(names) == sorted(set(names))


def testshadow() -> None:
    """``var box = box(...)`` 는 자기 자신(undefined)을 부른다."""
    source = jsbridge.source()
    assert re.findall(r"var (\w+) = [^;\n]*(?<![\w.])\1\(", source) == []


def testplan() -> None:
    """발행 창이 읽는 열쇠를 파이썬이 다 보낸다."""
    read = set(re.findall(r"\bplan\.(\w+)", jsbridge.source()))
    sent = dialog(Plan(mode="schedule", at="2099-01-02 09:10", number="27"))
    assert read <= set(sent)
    assert sent["number"] == "27"


def testarguments() -> None:
    for script, keys in ((jsbridge.link(), {"blog", "link"}), (jsbridge.static(), {"blog", "lat", "lng"})):
        assert set(re.findall(r"\bargs\.(\w+)", script)) == keys


def testlayouts() -> None:
    """네이버 값은 밑줄을 지키고, 우리 이름은 짧게 둔다."""
    document = fill(["text", "quote(quotationbubble)", "link"], {
        "title": "t", "texts": ["a"], "quotes": ["q"], "links": [{"url": "https://example.com"}],
    }, styled=False).document
    built = publishform.build(document, signs={"https://example.com": {"oglinkSign": "s"}})["document"]["components"]
    layouts = {item["@ctype"]: item["layout"] for item in built}
    assert layouts["quotation"] == "quotation_bubble"
    assert layouts["oglink"] == "large_image"


@pytest.mark.parametrize("name", [m.name for m in pkgutil.walk_packages(components.__path__, "components.")])
def testexports(name: str) -> None:
    module = importlib.import_module(name)
    assert [item for item in getattr(module, "__all__", []) if not hasattr(module, item)] == []


def testguide() -> None:
    everything = guide()
    assert {"text", "table", "map", "cta"} <= set(everything["blocks"])
    assert "private" in everything["publish"]["visibility"]
    json.dumps(everything)
    with pytest.raises(KeyError):
        guide("없는주제")


def testunknown() -> None:
    result = fill(["text"], {"title": "t", "texts": ["a"], "inlineLinks": []})
    assert any("inlineLinks" in item for item in result.warnings)


def testconnect(monkeypatch, tmp_path) -> None:
    path = tmp_path / "state.json"
    with pytest.raises(Fault) as first:
        session.connect(session=path)
    assert first.value.code == MISSING and "6자리" in str(first.value)

    state = {"cookies": [{"name": name, "value": "secret" + name, "domain": ".naver.com", "path": "/"} for name in ("NID_AUT", "NID_SES")], "origins": []}
    used = []
    monkeypatch.setattr(remote, "claim", lambda code, url: {"token": "secrettoken"})
    monkeypatch.setattr(remote, "peek", lambda url, token, refresh: used.append(token) or {"source": "live", "updated": "u", "expires": "e"})
    monkeypatch.setattr(remote, "fetch", lambda url, token: state)
    monkeypatch.setattr(link, "verify", lambda state, path: {"signed": True, "id": "myblog", "nick": "n"})
    info = session.connect("482913", path)
    assert info["id"] == "myblog" and "secret" not in json.dumps(info)
    assert session.connect(session=path)["id"] == "myblog" and used == ["secrettoken"] * 2

    def denied(url, token, refresh):
        raise session.Error("x", code=DENIED)

    monkeypatch.setattr(remote, "peek", denied)
    with pytest.raises(Fault) as gone:
        session.connect(session=path)
    assert gone.value.code == DENIED and not (tmp_path / "state.token").exists()


def testlisted() -> None:
    raw = '{ "taglist":[ {"msg":"","logno":"2245", "tagName":"%EA%B0%80%2Cb", "encTagName":"x"} ] }'
    assert verify.listed(raw, "2245") == ["가", "b"]
    assert verify.listed(raw, "9") is None
    assert verify.listed(None, "2245") is None


@pytest.mark.parametrize(("name", "mime", "want"), [("a", "image/jpeg", "a.jpg"), ("", "image/png", "image.png"), ("b.JPG", "image/jpeg", "b.JPG"), ("img.php", "image/webp", "img.php.webp")])
def testnamed(name: str, mime: str, want: str) -> None:
    assert jsbridge.prep({"name": name, "mime": mime, "base64": "AA=="})["name"] == want
