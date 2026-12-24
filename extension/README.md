# Bloub Ink — 네이버 세션 전달 (브라우저 확장, MV3 v0.4.0)

브라우저에 로그인된 네이버 블로그 세션에서 **`NID_AUT`·`NID_SES` 두 쿠키만** 읽어,
**`https://ink.bloub.app` 하나로 고정된** ink 수신기(Cloudflare Worker + D1)에 보냅니다.
쿠키 값은 저장·표시·로그하지 않으며, 쿠키는 AES-GCM 암호문으로만 서버에 저장됩니다.

주소는 고정이라 **주소 입력칸이 없습니다.** 일반 사용자는 주소라는 개념을 볼 필요가 없습니다.

## 권한 (최소)

| 항목 | 이유 |
| --- | --- |
| `cookies` | `.naver.com`의 `NID_AUT`·`NID_SES` **읽기만**. 쓰기 API는 쓰지 않습니다. |
| `storage` | 확장 토큰·감지된 아이디·6자리 코드·마지막 전달 결과만 `chrome.storage.local`에 영구 저장. 쿠키 값은 저장하지 않습니다. |
| `alarms` | 서비스 워커가 잠들어 있을 때 30초마다 `/poll` 을 깨우는 백업 (아래 "지연 범위"). |
| `https://*.naver.com/*` | 쿠키 API가 요구하는 최소 호스트 범위 + 네이버 블로그 아이디 조회(`section.blog.naver.com/ajax/BlogUserInfo.naver`) |
| `https://ink.bloub.app/*` | 수신기 (고정) |

콘텐츠 스크립트 없음(페이지 DOM·입력값·비밀번호를 볼 수 없음), 원격 스크립트 없음, 쿠키 쓰기 없음,
자동 로그인 POST 없음, UA/`navigator.webdriver` 조작 없음. 로그인은 브라우저에서 평소처럼 직접 합니다.

## 연결 — 1회

1. **확장 받기** — <https://ink.bloub.app/download> (`ink.zip`) → 압축 해제 →
   크롬/웨일 주소창에 `chrome://extensions` (웨일은 `whale://extensions`) → **개발자 모드** 켜기 →
   **압축해제된 확장 프로그램 로드** → 압축을 푼 폴더(`manifest.json` 이 있는 폴더)를 고릅니다.
2. 네이버에 로그인된 브라우저에서 **Bloub Ink** 팝업을 열고 **연결**을 누릅니다.
   - 확장이 `NID_AUT`·`NID_SES` 를 읽고, 네이버 공식 `BlogUserInfo.naver` 로 **블로그 아이디(`blog`)·닉네임(`nick`)** 을 자동 감지합니다.
     감지에 실패하면 쿠키만으로 진행하고, 나중에 쿠키가 바뀔 때 다시 찾아 채웁니다.
   - `POST https://ink.bloub.app/start` (관리자 키 불필요) → 세션이 바로 저장되고
     **확장 영구 토큰**(자동 동기화용, 해시만 D1)과 **5분짜리 1회용 6자리 코드**(에이전트 클레임용)를 받습니다.
3. 팝업 첫 화면에 **감지된 네이버 아이디·닉네임**과 **큼직한 6자리 코드**가 보입니다. **코드 복사**를 눌러 에이전트에게 전달하면,
   에이전트가 `POST /pair/claim {code}`(또는 `session.claim(code)`)로 자기 영구 토큰을 받아 갑니다.
4. 브라우저에서 네이버에 로그인돼 있으면 끝. 쿠키가 바뀔 때마다, 브라우저를 다시 켤 때마다 자동으로
   `PUT /session` 이 전송되고 팝업의 아바타 아래에 `전달됨` 이 표시됩니다. `지금 전달` 로 수동 전달도 됩니다.

- **새 코드 발급** — 이미 연결된 상태에서 팝업의 **새 코드 발급**을 누르면 `POST /code`(확장 토큰 Bearer)로
  새 6자리 코드를 받아 다른 에이전트를 추가 연결할 수 있습니다. 이전 코드는 정리됩니다.
- **고급** (톱니바퀴) — 자동 연결이 안 될 때만 기기 토큰을 직접 붙여넣을 수 있습니다. 주소 입력은 없습니다.
- 확장 토큰은 **영구 유효**(서버에서 `DELETE /tokens/:id` 로 폐기하기 전까지) — 다시 입력하거나 재연결할 필요가 없습니다.
- **연결 지우기** 를 누르면 저장된 토큰·코드·상태를 지웁니다.

## 강제 동기화 (`/poll` · `want`) 와 지연 범위

에이전트가 `GET /session?refresh=1` 을 부르면 서버가 그 계정의 `want` 를 세우고, 확장이 `/poll` 로 확인해
`want: true` 면 그 자리에서 최신 쿠키를 `PUT /session` 으로 올립니다(서버가 `want` 를 비웁니다).

| 상태 | `/poll` 주기 | `refresh=1` 체감 |
| --- | --- | --- |
| 서비스 워커가 깨어 있음 | 약 **4초** (`setInterval`) | 보통 1~4초 안에 최신(`source: live`) |
| 서비스 워커가 잠듦 | `chrome.alarms` **30초** 백업 | 에이전트는 최대 약 8초 기다린 뒤 마지막 캐시(`source: cache`)로 진행 |
| 브라우저가 꺼져 있음 | — | 항상 마지막 캐시(`source: cache`) |

- MV3 서비스 워커는 유휴 30초쯤에 잠들기 때문에, 브라우저를 켜 둔 직후나 방금 쿠키가 바뀐 뒤가 아니면
  `refresh=True` 가 캐시로 떨어질 수 있습니다. 그때는 확장이 다음 알람(최대 30초 뒤)에 깨어나 최신 쿠키를 올려 둡니다.
- `refresh` 없는 `PUT /session`·`GET /session` 은 폴링과 무관하게 기존처럼 동작합니다.

## 전달 프로토콜

```
PUT https://ink.bloub.app/session
Authorization: Bearer <확장 토큰>
Content-Type: application/json
```

```json
{"schema": 1, "captured": "2026-12-25T00:30:00+09:00", "blog": "deongdion", "nick": "지원",
 "cookies": [
   {"name": "NID_AUT", "value": "…", "domain": ".naver.com", "path": "/",
    "secure": true, "httpOnly": true, "session": false, "expirationDate": 1790000000},
   {"name": "NID_SES", "value": "…", "domain": ".naver.com", "path": "/", "session": true}
 ]}
```

응답은 `{ok, saved, blog, nick, valid, names, expires}` (값 없음). 실패는 `{ok:false, code, error}`.
원격 수신기는 `NID_AUT`·`NID_SES` 만 골라 AES-GCM 으로 암호화해 D1 에 저장하고,
`POST /start`·`POST /pair/claim` 에 IP rate-limit 이 있고, 토큰은 해시로만 저장합니다.

확장 UI 는 BloubAgent/client 의 "나의 블롭" 화면을 따릅니다 — 아바타와 이름표(상태 표시), 아이콘이 있는 행과 카드,
Pretendard, 다크/라이트(`prefers-color-scheme`). 모든 화면이 팝업 하나에 있고 별도 옵션 페이지는 없습니다.

## 파일

- `manifest.json` — MV3 v0.4.0, 최소 권한(`cookies`, `storage`, `alarms`), `https://ink.bloub.app/*` · `https://*.naver.com/*`
- `background.js` — 서비스 워커: 연결(`POST /start`), 네이버 아이디 자동 감지, 새 코드(`POST /code`), 자동 전달(`PUT /session`),
  폴링(`GET /poll` → `want:true` 면 즉시 전달), 쿠키 변경 감지(2.5초 디바운스) + 브라우저 시작 시 전달
- `popup.html/.js/.css` — 상태 표시, **연결**, 감지된 아이디·닉네임, 큼직한 6자리 코드, **코드 복사**, **새 코드 발급**, `지금 전달`
- `connect.js` — 고급(톱니바퀴): 기기 토큰 직접 입력(접힘) · 연결 지우기
- `press.js` — 버튼 누름 효과
- `avatar.js` — 움직이는 아바타(WebGL2). BloubAgent/avatar 의 `src/component/element.ts` 를 `defineAvatarElement("agent-avatar")` 로
  등록하는 한 줄짜리 진입 파일을 만들어 `rolldown <진입 파일> --file avatar.js --format iife --minify` 로 묶은 것. 직접 고치지 않습니다.
- `images/` — WebGL2 가 없을 때 대신 보일 아바타 · `fonts/` — Pretendard(OFL, `fonts/LICENSE.txt`)
- `icons/` — 16/48/128 PNG
