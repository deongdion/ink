# ink — Cloudflare Worker + D1 세션 수신기 (`https://ink.bloub.app`)

여러 PC·여러 사용자가 로그인된 네이버 블로그 세션(`NID_AUT`·`NID_SES`)을 한 곳으로 모아 쓰는
Cloudflare **무료 티어**(Worker + D1 + Static Assets) 수신기다. 외부 의존성·R2 없음.

- 쿠키는 `NID_AUT`·`NID_SES` 만 골라 **AES-GCM** 으로 암호화해 D1 `sessions.blob` 에 저장한다(평문 없음).
- 기기 토큰은 **SHA-256 해시만** 저장하고 상수 시간 비교한다.
- **기기 토큰은 만료가 없다** — 최초 1회 페어링 후 `DELETE /tokens/:id` 로 폐기하기 전까지 계속 쓴다.
- 6자리 페어링 코드만 **5분 TTL · 1회용**이다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `wrangler.toml` | `name = "ink"`, D1 바인딩 `DB`, Static Assets `ASSETS`, 시크릿 `ADMIN`·`KEY` 안내 |
| `schema.sql` | D1 SQLite 스키마 — `users` · `tokens` · `codes` · `sessions` |
| `index.js` | Worker 라우터·인증·암호화·D1 쿼리 |
| `pack.py` | `extension/` → `public/ink.zip` 패키저 (`--check` 검증) |
| `public/ink.zip` | `GET /download` 가 내려주는 확장 zip (`manifest.json` 이 맨 위) |
| `test.js` | 단위 테스트 — Node 24 `node:test` + `node:sqlite` (추가 의존성 0) |

## 배포 (한 번만)

```bash
# 0. wrangler (npx 또는 전역)
wrangler login

# 1. D1 만들기 → database_id 를 wrangler.toml [[d1_databases]] 에 붙여 넣기
wrangler d1 create ink

# 2. 스키마 적용
wrangler d1 execute ink --remote --file=./schema.sql

# 3. 시크릿 — 저장소·wrangler.toml 에 적지 않는다
wrangler secret put ADMIN     # 관리자 Bearer 토큰 (충분히 긴 랜덤 문자열)
openssl rand -base64 32 | wrangler secret put KEY   # AES-GCM 32바이트 base64

# 4. 확장 zip 패키징
python worker/pack.py         # worker/public/ink.zip

# 5. 배포
wrangler deploy               # https://ink.bloub.app

# 6. 커스텀 도메인: Cloudflare 대시보드 → Workers & Pages → ink → Settings → Domains & Routes
#    → Add → Custom domain → ink.bloub.app
```

`KEY` 는 바꾸지 않는다 — 바꾸면 이미 저장된 세션을 복호화할 수 없어 확장이 다시 전달해야 한다.
`ADMIN` 을 잃었으면 `wrangler secret put ADMIN` 으로 새로 넣는다.

## 기본 흐름 — 6자리 페어링 코드 (최초 1회)

```
1) 관리자:  POST /pair {user, device}          → 6자리 코드 (5분 TTL · 1회용)
2) 사용자:  확장 옵션에 주소 https://ink.bloub.app + 6자리 코드 → 연결
            (확장이 POST /pair/claim 호출)      → 기기 토큰 발급·chrome.storage.local 에 영구 저장
3) 확장:    쿠키가 바뀔 때/브라우저 시작 때 PUT /session (Bearer 기기 토큰)
4) Python:  session.fetch("https://ink.bloub.app", token="<기기토큰>", blog=None) → GET /session
```

기기 토큰은 **최초 1회 페어링 후 영구(수동 폐기 전까지)** — 브라우저를 껐다 켜거나 쿠키가 바뀌어도
다시 입력하지 않는다. 코드는 5분 안에 한 번만 쓸 수 있다.

### 확장 내려받기

**<https://ink.bloub.app/download>** → `ink.zip` → 압축 해제 → `chrome://extensions` (웨일은 `whale://extensions`)
→ **개발자 모드** → **압축해제된 확장 프로그램 로드** → 압축을 푼 폴더(`manifest.json` 이 있는 곳)를 고른다.
zip 이 아직 패키징되지 않았으면 404 JSON 안내가 나오고, 그때는
`https://github.com/deongdion/ink/archive/refs/heads/main.zip` 에서 `extension/` 폴더를 쓰면 된다.

## API

관리자 경로는 `Authorization: Bearer $ADMIN`, 세션 경로는 `Authorization: Bearer <기기 토큰>`.

| 메서드 · 경로 | 인증 | body / query | 응답 |
| --- | --- | --- | --- |
| `GET /health` | — | — | `{"ok":true}` |
| `POST /tokens` | ADMIN | `{user, device?, label?}` | `{ok, id, user, device, created, token}` — **원문 1회**, D1 엔 해시만 |
| `GET /tokens` | ADMIN | `?user=` (선택) | `{ok, tokens:[{id,user,device,created,used,revoked}]}` — 해시·원문 없음 |
| `DELETE /tokens/:id` | ADMIN | — | `{ok, id, revoked}` — 즉시 폐기(이미 폐기면 `already:true`) |
| `POST /pair` | ADMIN | `{user, device?, label?}` | `{ok, code, user, device, created, expires}` — 6자리, 5분 |
| `POST /pair/claim` | 없음 | `{code}` | `{ok, id, user, device, created, token}` — 만료·사용·오류 코드 400, 실패 누적 시 429 |
| `PUT /session` | 토큰 | `{schema:1, cookies:[...], blog?}` (`?blog=` 도 가능) | `{ok, saved, blog, valid, names, expires}` |
| `GET /session` | 토큰 | `?blog=` · `?meta=1` | `{ok, user, blog, device, valid, names, expires, updated, state:{cookies, origins}}` — `meta=1` 이면 `state` 없이 메타만 |
| `DELETE /session` | 토큰 | `?blog=` (없으면 유저 전체) | `{ok, deleted}` |
| `GET /download` | — | — | `ink.zip` (`Content-Type: application/zip`, `Content-Disposition: attachment; filename="ink.zip"`) — zip 이 없으면 404 JSON 안내 |

- 옛 확장 호환 별칭: `POST /v1/session` = `PUT /session`, `GET /v1/health` = `GET /health`.
- `sessions` PK 는 `(user, blog)` — 같은 유저·블로그에 새 전달이 오면 덮어쓴다. `blog` 기본값 `default`.
- `users` 는 `POST /tokens`·`POST /pair` 때 없으면 만든다.

### 예시

```bash
# 6자리 코드 발급 (관리자)
curl -sS -X POST https://ink.bloub.app/pair \
  -H "Authorization: Bearer $ADMIN" -H "Content-Type: application/json" \
  -d '{"user":"deongdion","device":"chrome"}'
# → {"ok":true,"code":"482913","user":"deongdion","device":"chrome","created":"...","expires":"..."}

# 코드 사용 (확장 옵션의 "연결" 버튼이 하는 일 — 비인증)
curl -sS -X POST https://ink.bloub.app/pair/claim \
  -H "Content-Type: application/json" -d '{"code":"482913"}'
# → {"ok":true,"id":"9f2c...","user":"deongdion","device":"chrome","created":"...","token":"<기기토큰>"}

# 세션 저장 (확장이 하는 일 — 기기 토큰)
curl -sS -X PUT https://ink.bloub.app/session \
  -H "Authorization: Bearer <기기토큰>" -H "Content-Type: application/json" \
  -d '{"schema":1,"cookies":[
        {"name":"NID_AUT","value":"...","domain":".naver.com","path":"/","session":false,"expirationDate":1790000000},
        {"name":"NID_SES","value":"...","domain":".naver.com","path":"/","session":true}]}'
# → {"ok":true,"saved":"...","blog":"default","valid":true,"names":["NID_AUT","NID_SES"],"expires":"..."}

# 메타만 보기 (쿠키 값 없음)
curl -sS "https://ink.bloub.app/session?meta=1" -H "Authorization: Bearer <기기토큰>"

# 즉시 폐기
curl -sS -X DELETE https://ink.bloub.app/tokens/<id> -H "Authorization: Bearer $ADMIN"
```

Python 에서는 `components.session.fetch("https://ink.bloub.app", token="<기기토큰>", blog=None)` 가
`GET /session` 을 불러 `Store` 포맷(`{"cookies": [...], "origins": []}`)으로 돌려준다.

## 스키마

| 테이블 | 컬럼 | 비고 |
| --- | --- | --- |
| `users` | `id`, `label`, `created` | `id` = 유저 식별자(영문·숫자·`._@-`, 1~64자) |
| `tokens` | `id`, `user`, `device`, `hash`, `created`, `used`, `revoked` | `hash` = SHA-256 hex. **만료 컬럼 없음(영구)**. `used` = 마지막 사용 시각 |
| `codes` | `code`, `user`, `device`, `expires`, `used` | 6자리 문자열, `expires` = +5분, `used` 채우면 1회 소진 |
| `sessions` | `user`, `blog`, `device`, `blob`, `iv`, `valid`, `names`, `expires`, `updated` | PK `(user, blog)`. `blob` = AES-GCM 암호문(base64), `iv` = 12바이트 base64 |

## 보안 규칙

- `NID_AUT`·`NID_SES` 만 필터링한다 — 다른 쿠키·만료 쿠키·다른 도메인은 버린다. 둘 다 없으면 400.
- 쿠키 값은 응답·로그·오류 문구에 넣지 않는다. `console.log` 없음.
- 토큰 비교는 상수 시간(`same`), 토큰 조회는 해시로만. 관리자 인증도 상수 시간.
- `POST /pair/claim` 은 IP 별 1분 창에 실패 10회를 넘으면 429 (성공하면 초기화).
- 요청 본문 8KB 제한(413). CORS 는 확장(`chrome-extension://…`)·로컬 테스트용으로 열려 있지만
  인증은 쿠키가 아니라 `Authorization: Bearer` 뿐이라 자격 증명이 자동 전송되지 않는다.
- 배포 후에는 `workers.dev` 가 아닌 커스텀 도메인 `ink.bloub.app` 만 쓰고, `ADMIN`·`KEY` 는 시크릿으로만 둔다.

## 테스트

```bash
node --test worker/test.js     # Node 24 (node:sqlite 메모리 DB 에 schema.sql 적용) — 의존성 0
python worker/pack.py --check  # public/ink.zip 이 extension/ 과 같은지
```

`test.js` 는 암호화/복호화, 토큰 해시·폐기, 코드 TTL·1회 소진·rate-limit, 쿠키 필터,
`/session` PUT/GET/DELETE, `/download` 헤더·본문을 실제 핸들러로 검증한다.
