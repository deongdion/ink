"""브라우저 확장(MV3) 정적 검사 — 최소 권한·금지 행위·고정 주소·6자리 코드·폴링."""

from __future__ import annotations

import json
from pathlib import Path

EXT = Path(__file__).resolve().parents[1] / "extension"


def manifest() -> dict:
    return json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))


def testpermission() -> None:
    data = manifest()
    assert data["manifest_version"] == 3
    assert data["version"] == "0.5.0"
    assert sorted(data["permissions"]) == ["alarms", "cookies", "storage"]
    # 수신기 주소는 https://ink.bloub.app 고정 — loopback 호스트 권한도 없다
    assert sorted(data["host_permissions"]) == [
        "https://*.naver.com/*",
        "https://ink.bloub.app/*",
    ]
    joined = json.dumps(data)
    assert "127.0.0.1" not in joined and "localhost" not in joined
    for forbidden in ("<all_urls>", "scripting", "webRequest", "webNavigation", "tabs", "activeTab", "history",
                      "nativeMessaging", "content_scripts", "externally_connectable"):
        assert forbidden not in joined
    assert data["content_security_policy"]["extension_pages"] == "script-src 'self'; object-src 'self'"
    assert data["background"]["type"] == "module"
    assert data["action"]["default_popup"] == "popup.html"
    assert "options_ui" not in data and "options_page" not in data  # 화면은 팝업 하나뿐이다
    for size in ("16", "48", "128"):
        assert (EXT / data["icons"][size]).is_file()


def testfixedaddress() -> None:
    source = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'const BASE = "https://ink.bloub.app";' in source
    assert "127.0.0.1" not in source and "localhost" not in source
    # 확장은 쿠키를 읽기만 한다 — 쓰기 API 없음
    for forbidden in (".set(", ".remove(", ".clear("):
        if forbidden in source:
            for line in source.splitlines():
                if forbidden in line:
                    assert "chrome.storage.local" in line or "chrome.alarms" in line, line
    for forbidden in ("chrome.cookies.set", "chrome.cookies.remove", "chrome.cookies.clear",
                      "navigator.webdriver", "AutomationControlled", "XMLHttpRequest",
                      "https://pc.rockp.in", "console.log"):
        assert forbidden not in source
    assert 'wanted = ["NID_AUT", "NID_SES"]' in source
    assert "https://*.naver.com" not in source  # 확장은 호스트 권한 말고 원격 주소를 모른다
    assert "cookies: cookies" in source  # 쿠키 값은 전송 본문에만 실린다
    assert 'storage.local.get(["token", "user", "blog", "nick", "code", "last", "fault"]' in source


def testconnect() -> None:
    source = (EXT / "background.js").read_text(encoding="utf-8")
    # 연결 — POST /start, 네이버 아이디 자동 감지, 확장 토큰·6자리 코드 저장
    assert 'fetch(BASE + "/start"' in source
    assert 'method: "POST"' in source
    assert "section.blog.naver.com/ajax/BlogUserInfo.naver" in source
    assert 'credentials: "include"' in source
    assert "domainIdOrUserId" in source and "nickName" in source
    assert "token: data.token" in source
    assert "code: { value: data.code, expires: data.expires || null }" in source
    assert "blog: data.blog" in source and "nick: data.nick" in source
    # 새 코드 발급 — POST /code (확장 토큰 Bearer)
    assert 'fetch(BASE + "/code"' in source
    assert '"Authorization": "Bearer " + config.token' in source
    # 쿠키 변경·브라우저 시작 때 기존처럼 자동 전달
    assert "chrome.cookies.onChanged" in source
    assert "chrome.runtime.onStartup" in source
    assert '"/session"' in source and '"PUT"' in source


def testpolling() -> None:
    source = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'fetch(BASE + "/poll"' in source
    assert "data.want" in source
    assert 'deliver("want")' in source
    assert "setInterval(poll, pollms)" in source
    assert "const pollms = 4000;" in source
    assert "chrome.alarms.create(alarm, { periodInMinutes: 0.5 })" in source
    assert "chrome.alarms.onAlarm" in source
    assert "startpoll()" in source


def testpairing() -> None:
    html = (EXT / "popup.html").read_text(encoding="utf-8")
    script = (EXT / "connect.js").read_text(encoding="utf-8")
    popup = (EXT / "popup.js").read_text(encoding="utf-8")
    # 주소 입력칸 자체가 없다 — 주소는 https://ink.bloub.app 고정
    assert 'id="receiver"' not in html and 'type="url"' not in html
    assert "127.0.0.1" not in html and "127.0.0.1" not in script and "127.0.0.1" not in popup
    assert html.count("<input") == 1 and 'id="token"' in html  # 입력칸은 기기 토큰 하나뿐
    assert 'receiver' not in script and 'receiver' not in popup
    # 온보딩 — 로그인 → 연결 → 코드 → 완료를 한 화면에 하나씩, 큰 단추는 하나
    for ident in ('id="guide"', 'id="next"', 'id="later"', 'id="paircode"', 'id="renew"', 'id="who"'):
        assert ident in html, ident
    for step in ("login:", "connect:", "code:", "stale:", "done:"):
        assert step in popup, step
    assert 'class="digits"' in html
    # 수동 토큰은 접힌 details 안에만 남긴다
    assert 'id="token"' in html and "<details>" in html
    assert html.index("<details>") < html.index('id="token"')
    # 연결 → background 의 connect 메시지
    assert 'ask("connect"' in popup
    assert 'ask("renew"' in popup
    assert "navigator.clipboard.writeText" in popup
    # 연결 해제는 서버의 세션과 에이전트 토큰까지 없앤다
    background = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'type: "stop"' in script and 'fetch(BASE + "/stop"' in background
    assert "chrome.storage.local.set" in script


def testinformation() -> None:
    for name in ("popup.js", "connect.js"):
        source = (EXT / name).read_text(encoding="utf-8")
        assert "cookie.value" not in source
    assert (EXT / "popup.html").is_file()
    assert (EXT / "README.md").is_file()
