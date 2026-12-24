# Bloub Ink — 네이버 세션 전달 (브라우저 확장, MV3)

브라우저에 로그인된 네이버 블로그 세션에서 **`NID_AUT`·`NID_SES` 두 쿠키만** 읽어,
설정한 **ink 수신기** 하나로 보냅니다. 쿠키 값은 저장·표시·로그하지 않습니다.

| 수신기 | 주소 | 비고 |
| --- | --- | --- |
| **원격 (기본 제안)** | `https://ink.bloub.app` | Cloudflare Worker + D1. 쿠키는 AES-GCM 암호문으로만 저장 |
| 로컬 loopback (선택) | `http://127.0.0.1:8766` | 같은 PC 한 대에서만. `session.serve()` |

원격은 HTTPS 만 허용하고, `http://` 는 이 PC의 loopback(`127.0.0.1`·`localhost`)만 허용합니다.

## 권한 (최소)

| 항목 | 이유 |
| --- | --- |
| `cookies` | `.naver.com`의 `NID_AUT`·`NID_SES` **읽기만**. 쓰기 API는 쓰지 않습니다. |
| `storage` | 수신기 주소·기기 토큰·마지막 전달 결과만 `chrome.storage.local`에 영구 저장. 쿠키 값은 저장하지 않습니다. |
| `https://*.naver.com/*` | 쿠키 API가 요구하는 최소 호스트 범위 |
| `http://127.0.0.1:8766/*` | 같은 PC의 loopback 수신기 |
| `https://ink.bloub.app/*` | 원격 수신기 |

콘텐츠 스크립트 없음(페이지 DOM·입력값·비밀번호를 볼 수 없음), 원격 스크립트 없음, 쿠키 쓰기 없음,
자동 로그인 POST 없음, UA/`navigator.webdriver` 조작 없음. 로그인은 브라우저에서 평소처럼 직접 합니다.

## 1회 설정 — 원격 `https://ink.bloub.app` (기본)

1. **확장 받기** — <https://ink.bloub.app/download> (`ink.zip`) → 압축 해제 →
   크롬/웨일 주소창에 `chrome://extensions` (웨일은 `whale://extensions`) → **개발자 모드** 켜기 →
   **압축해제된 확장 프로그램 로드** → 압축을 푼 폴더(`manifest.json` 이 있는 폴더)를 고릅니다.
   *(zip 이 아직 없으면 저장소 아카이브의 `extension/` 폴더를 그대로 쓰면 됩니다.)*
2. **관리자가 6자리 페어링 코드를 만듭니다** (5분 유효·1회용) —
   ```bash
   curl -sS -X POST https://ink.bloub.app/pair \
     -H "Authorization: Bearer $ADMIN" -H "Content-Type: application/json" \
     -d '{"user":"<유저id>","device":"chrome"}'
   ```
3. 확장 팝업의 **연결 설정**(오른쪽 위 톱니바퀴)에서 수신기 주소(`https://ink.bloub.app`)와 6자리 코드를 넣고 **연결**을 누릅니다.
   확장이 `POST /pair/claim` 을 부르고, 발급된 **기기 토큰을 `chrome.storage.local` 에 영구 저장**합니다.
4. 브라우저에서 네이버에 로그인돼 있으면 끝. 쿠키가 바뀔 때마다, 브라우저를 다시 켤 때마다 자동으로
   `PUT /session` 이 전송되고 팝업의 아바타 아래에 `전달됨` 이 표시됩니다. `지금 전달` 로 수동 전달도 됩니다.

기기 토큰은 **최초 1회 페어링 후 영구 유효(관리자가 `DELETE /tokens/:id` 로 폐기하기 전까지)** —
다시 입력하거나 재페어링할 필요가 없습니다. 폐기됐거나 코드가 만료됐으면 연결 설정에서 새 코드로 다시 연결합니다.

## 1회 설정 — 로컬 loopback (선택)

1. PC에서 `from components import session; session.pair(reveal=True)` → 토큰 파일 생성.
2. PC에서 `session.serve()` → `127.0.0.1:8766` 에만 바인딩.
3. 확장 팝업의 연결 설정에서 수신기 주소를 `http://127.0.0.1:8766` 으로 바꾸고,
   **토큰 직접 입력** 을 열어 토큰 파일의 내용을 붙여넣고 저장합니다.

## 전달 프로토콜

```
PUT https://ink.bloub.app/session          (로컬 loopback 도 PUT /session — 옛 POST /v1/session 도 받음)
Authorization: Bearer <기기 토큰>
Content-Type: application/json
```

```json
{"schema": 1, "captured": "2026-12-25T00:30:00+09:00",
 "cookies": [
   {"name": "NID_AUT", "value": "…", "domain": ".naver.com", "path": "/",
    "secure": true, "httpOnly": true, "session": false, "expirationDate": 1790000000},
   {"name": "NID_SES", "value": "…", "domain": ".naver.com", "path": "/", "session": true}
 ]}
```

응답은 `{ok, saved, valid, names, expires}` (값 없음). 실패는 `{ok:false, code, error}`.
원격 수신기는 `NID_AUT`·`NID_SES` 만 골라 AES-GCM 으로 암호화해 D1 에 저장하고,
로컬 수신기는 `Host`·`Origin`(chrome-extension)·`Bearer`·8KB 제한을 확인해 `state.json`(0600, 원자적)으로 저장합니다.
원격은 `POST /pair/claim` 에 rate-limit 이 있고, 기기 토큰은 해시로만 저장합니다.

확장 UI 는 BloubAgent/client 의 "나의 블롭" 화면을 따릅니다 — 아바타와 이름표(상태 표시), 아이콘이 있는 행과 카드,
Pretendard, 다크/라이트(`prefers-color-scheme`). 모든 화면이 팝업 하나에 있고 별도 옵션 페이지는 없습니다.

## 파일

- `manifest.json` — MV3, 최소 권한, `https://ink.bloub.app/*` 포함
- `background.js` — 서비스 워커: 쿠키 변경 감지(2.5초 디바운스) + 브라우저 시작 시 전달 + 상태 메시지
- `popup.html/.js/.css` — 상태 표시 + `지금 전달`
- `connect.js` — 팝업 안의 연결 설정: 수신기 URL + 6자리 페어링 코드 · 토큰 직접 입력(접힘)
- `press.js` — 버튼 누름 효과
- `avatar.js` — 움직이는 아바타(WebGL2). BloubAgent/avatar 의 `src/component/element.ts` 를 `defineAvatarElement("agent-avatar")` 로
  등록하는 한 줄짜리 진입 파일을 만들어 `rolldown <진입 파일> --file avatar.js --format iife --minify` 로 묶은 것. 직접 고치지 않습니다.
- `images/` — WebGL2 가 없을 때 대신 보일 아바타 · `fonts/` — Pretendard(OFL, `fonts/LICENSE.txt`)
- `icons/` — 16/48/128 PNG
