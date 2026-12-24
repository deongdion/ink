"""브라우저 확장(MV3) 정적 검사 — 최소 권한·금지 행위·쿠키 값 처리·원격·페어링 UI."""

from __future__ import annotations

import json
from pathlib import Path

EXT = Path(__file__).resolve().parents[1] / "extension"


def manifest() -> dict:
    return json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))


def testpermission() -> None:
    data = manifest()
    assert data["manifest_version"] == 3
    assert sorted(data["permissions"]) == ["cookies", "storage"]
    assert sorted(data["host_permissions"]) == [
        "http://127.0.0.1:8766/*",
        "https://*.naver.com/*",
        "https://ink.bloub.app/*",
    ]
    joined = json.dumps(data)
    for forbidden in ("<all_urls>", "scripting", "webRequest", "webNavigation", "tabs", "activeTab", "history",
                      "nativeMessaging", "content_scripts", "externally_connectable", "alarms"):
        assert forbidden not in joined
    assert data["content_security_policy"]["extension_pages"] == "script-src 'self'; object-src 'self'"
    assert data["background"]["type"] == "module"
    assert data["action"]["default_popup"] == "popup.html"
    assert data["options_ui"]["page"] == "options.html"
    for size in ("16", "48", "128"):
        assert (EXT / data["icons"][size]).is_file()


def testloopback() -> None:
    source = (EXT / "background.js").read_text(encoding="utf-8")
    # 읽기만 — 쿠키 쓰기 API 없음
    for forbidden in (".set(", ".remove(", ".clear("):
        if forbidden in source:
            # chrome.storage.local.set/remove 만 허용한다
            for line in source.splitlines():
                if forbidden in line:
                    assert "chrome.storage.local" in line, line
    for forbidden in ("chrome.cookies.set", "chrome.cookies.remove", "chrome.cookies.clear",
                      "navigator.webdriver", "AutomationControlled", "XMLHttpRequest",
                      "https://pc.rockp.in", "console.log"):
        assert forbidden not in source
    assert 'wanted = ["NID_AUT", "NID_SES"]' in source
    # HTTPS 원격은 어디든, http 는 loopback 만
    assert "function allowed" in source and "127.0.0.1" in source
    assert 'parsed.protocol === "https:"' in source
    assert '"/session"' in source and '"PUT"' in source
    # 기기 토큰은 chrome.storage.local 에 영구 저장, 브라우저 재시작 때도 자동 전달
    assert 'chrome.storage.local.get(["url", "token"' in source
    assert "chrome.runtime.onStartup" in source
    assert "https://*.naver.com" not in source  # 확장은 호스트 권한 말고 원격 주소를 모른다
    # 값은 저장소·화면으로 가지 않는다
    assert "cookies: cookies" in source  # 전송 본문에만 실린다
    assert "last" in source and "expires" in source


def testpairing() -> None:
    html = (EXT / "options.html").read_text(encoding="utf-8")
    script = (EXT / "options.js").read_text(encoding="utf-8")
    # 메인 UI — 수신기 주소 + 6자리 페어링 코드 + 연결 버튼
    assert 'id="receiver"' in html and 'id="code"' in html and 'id="pair"' in html
    assert "https://ink.bloub.app" in html
    assert 'maxlength="6"' in html and 'inputmode="numeric"' in html
    assert html.index('id="code"') < html.index("<details>")  # 수동 토큰은 접힌 보조
    assert 'id="token"' in html and "<details>" in html
    # 페어링 코드 → POST /pair/claim → 토큰 자동 저장
    assert '"/pair/claim"' in script
    assert "/^\\d{6}$/" in script
    assert "chrome.storage.local.set" in script
    assert "function allowed" in script and 'parsed.protocol === "https:"' in script
    assert "http:" in script and "127.0.0.1" in script


def testinformation() -> None:
    for name in ("popup.js", "options.js"):
        source = (EXT / name).read_text(encoding="utf-8")
        assert "cookie.value" not in source
        assert ".value" in source or name == "popup.js"  # options 는 입력칸 값만 다룬다
    for name in ("popup.html", "options.html"):
        assert (EXT / name).is_file()
    assert (EXT / "README.md").is_file()
