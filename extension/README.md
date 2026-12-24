# Bloub Ink — 네이버 세션 전달 (브라우저 확장, MV3 v0.5.0)

브라우저에 로그인된 네이버 블로그 세션에서 **`NID_AUT`·`NID_SES` 두 쿠키만** 읽어,
**`https://ink.bloub.app` 하나로 고정된** ink 수신기(Cloudflare Worker + D1)에 보냅니다.
확장은 쿠키 값을 저장·표시·로그하지 않고, 서버는 AES-GCM 암호문으로만 보관합니다.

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
2. **Bloub Ink** 팝업을 열면 한 화면에 하나씩 안내합니다. 팝업을 닫았다 열어도 하던 단계에서 이어집니다.

| 화면 | 하는 일 | 뒤에서 |
| --- | --- | --- |
| 네이버에 로그인해 주세요 | **네이버 로그인 열기** | 로그인돼 있으면 건너뜁니다 |
| 이 브라우저를 연결할게요 | **연결하기** | `BlogUserInfo.naver` 로 아이디를 찾고 `POST /start` → 세션 저장, 확장 토큰, 6자리 코드 |
| 에이전트에게 코드를 알려 주세요 | **코드 복사** → 에이전트에게 전달 | 팝업이 열려 있으면 5분마다 새 코드로 저절로 바뀝니다. `/poll` 의 `claimed` 를 2초마다 보고, 에이전트가 코드를 쓰면 저절로 넘어갑니다 |
| 에이전트가 연결됐어요 | **확인** | 그 뒤로는 상태 화면만 보입니다 |

- **에이전트 연결하기** — 상태 화면에서 새 6자리 코드를 만들어 에이전트를 더 붙입니다. 이미 붙은 에이전트는 그대로입니다.
- **설정(톱니바퀴) → 연결 해제** — 서버에 보관된 세션을 지우고 이 계정의 토큰을 모두 폐기합니다(`POST /stop`). 서버에 닿지 못하면 해제하지 않고 알립니다.
- **설정 → 토큰 직접 입력** — 관리자가 `role:"extension"` 으로 만든 토큰만 됩니다. 6자리 코드나 에이전트 토큰을 넣는 곳이 아닙니다.
- 네이버 계정을 바꿔 로그인하면 아이디를 다시 찾아 새 블로그 이름으로 보냅니다.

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

- `manifest.json` — MV3 v0.5.0, 최소 권한(`cookies`, `storage`, `alarms`), `https://ink.bloub.app/*` · `https://*.naver.com/*`
- `background.js` — 서비스 워커: 연결(`POST /start`), 네이버 아이디 자동 감지, 새 코드(`POST /code`), 자동 전달(`PUT /session`),
  폴링(`GET /poll` → `want:true` 면 즉시 전달), 연결 해제(`POST /stop`), 쿠키 변경 감지(2.5초 디바운스) + 브라우저 시작 시 전달
- `popup.html/.js/.css` — 온보딩(로그인 → 연결 → 코드 → 완료)과 상태 화면
- `connect.js` — 설정: 토큰 직접 입력(접힘) · 연결 해제
- `press.js` — 버튼 누름 효과
- `avatar.js` — 움직이는 아바타(WebGL2). BloubAgent/avatar 의 `src/component/element.ts` 를 `defineAvatarElement("agent-avatar")` 로
  등록하는 한 줄짜리 진입 파일을 만들어 `rolldown <진입 파일> --file avatar.js --format iife --minify` 로 묶은 것. 직접 고치지 않습니다.
- `images/` — WebGL2 가 없을 때 대신 보일 아바타 · `fonts/` — Pretendard(OFL, `fonts/LICENSE.txt`)
- `icons/` — 16/48/128 PNG
