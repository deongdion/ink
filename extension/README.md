# nbcomponents 네이버 세션 전달 (브라우저 확장, MV3)

브라우저에 로그인된 네이버 블로그 세션에서 **`NID_AUT`·`NID_SES` 두 쿠키만** 읽어, 이 PC의
`nbcomponents` loopback 수신기(`http://127.0.0.1:8766/v1/session`)로 전달합니다.
쿠키 값은 어디에도 저장·표시·기록하지 않고, 이 PC 밖으로 나가지 않습니다.

## 권한 (최소)

| 항목 | 이유 |
| --- | --- |
| `cookies` | `.naver.com`의 `NID_AUT`·`NID_SES` **읽기만**. 쓰기 API는 쓰지 않습니다. |
| `storage` | 수신기 주소·페어링 토큰·마지막 전달 시각/결과만 `chrome.storage.local`에 저장. 쿠키 값은 저장하지 않습니다. |
| `https://*.naver.com/*` | 쿠키 API가 요구하는 최소 호스트 범위 |
| `http://127.0.0.1:8766/*` | 같은 PC의 loopback 수신기 |

콘텐츠 스크립트 없음(페이지 DOM·입력값·비밀번호를 볼 수 없음), 원격 스크립트 없음, 쿠키 쓰기 없음,
자동 로그인 POST 없음, UA/`navigator.webdriver` 조작 없음. 로그인은 브라우저에서 평소처럼 직접 합니다.

## 1회 설정

1. PC에서 페어링 토큰을 만든다 — **토큰 원문은 파일에만** 있다.
   ```python
   from components import session
   session.pair()          # 토큰 파일: %LOCALAPPDATA%\nbcomponents\receivertoken (Unix ~/.config/nbcomponents/receivertoken)
   ```
2. PC에서 수신기를 띄운다(또는 PC 발행/확인 때 자동 기동).
   ```python
   session.serve()         # 127.0.0.1:8766 에만 바인딩
   ```
3. 브라우저(웨일/크롬) 확장 관리 화면 → 개발자 모드 → **압축해제된 확장 프로그램 로드** →
   이 `extension/` 폴더를 고른다. *(MV3 압축해제 로드가 웨일에서 안 되면 크롬에서 하면 된다.)*
4. 확장 **옵션** 페이지에서 토큰 파일의 내용을 붙여넣고 저장.
5. 브라우저에서 네이버에 로그인돼 있으면 끝. 쿠키가 바뀔 때마다 자동으로 전달되고,
   팝업에 `✓ 전달됨 · 만료 …` 가 표시된다. `지금 전달` 로 수동 전달도 된다.

토큰을 바꾸려면 `session.pair(rotate=True)` 로 새로 만들고 옵션에 다시 붙여넣는다.
세션 파일을 지우려면 `session.clear()`.

## 전달 프로토콜

```
POST http://127.0.0.1:8766/v1/session
Origin: chrome-extension://<확장 id>      (브라우저가 자동 부착)
Authorization: Bearer <페어링 토큰>
Content-Type: application/json
```

```json
{"schema": 1, "capturedAt": "2026-12-24T22:30:00+09:00",
 "cookies": [
   {"name": "NID_AUT", "value": "…", "domain": ".naver.com", "path": "/",
    "secure": true, "httpOnly": true, "session": false, "expirationDate": 1790000000},
   {"name": "NID_SES", "value": "…", "domain": ".naver.com", "path": "/", "session": true}
 ]}
```

확장 UI 는 BloubAgent/client 의 디자인 토큰(색·라운드·그림자·모션, 버튼 누름 `data-pressed` 스케일)을 옮겨
다크/라이트(`prefers-color-scheme`)로 그립니다. `popup.css` 하나를 팝업과 옵션이 함께 씁니다.

수신기는 `Host`(127.0.0.1/localhost)·`Origin`(chrome-extension)··`Bearer` 토큰·8KB 제한·허용 쿠키
(NID_AUT·NID_SES 둘 다, 만료 안 됨)를 확인한 뒤 `state.json`(0600, 원자적)으로 저장하고
값 없이 `{ok, savedAt, hasLogin, names, expiresAt}` 만 돌려준다.

## 파일

- `manifest.json` — MV3, 최소 권한
- `background.js` — 서비스 워커: 쿠키 변경 감지(2.5초 디바운스) + 전달 + 상태 메시지
- `popup.html/.js/.css` — 상태 표시 + `지금 전달` (공용 디자인 토큰·애니메이션은 `popup.css`)
- `options.html/.js` — 수신기 주소(loopback 고정)·페어링 토큰 저장 (`popup.css` 공유)
- `icons/` — 16/48/128 PNG
