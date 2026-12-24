# ink — Cloudflare Worker + D1 세션 수신기 (`https://ink.bloub.app`)

여러 PC·여러 사용자가 로그인된 네이버 블로그 세션(`NID_AUT`·`NID_SES`)을 한 곳으로 모아 쓰는
Cloudflare **무료 티어**(Worker + D1 + Static Assets) 수신기다. 외부 의존성·R2·Durable Objects 없음.

- 쿠키는 `NID_AUT`·`NID_SES` 만 골라 **AES-GCM** 으로 암호화해 D1 `sessions.blob` 에 저장한다(평문 없음).
- 기기 토큰은 **SHA-256 해시만** 저장하고 상수 시간 비교한다. `role` 로 확장(`extension`)과 에이전트(`agent`)를 나눈다.
- **기기 토큰은 만료가 없다** — 확장에서 **연결 해제**(`POST /stop`)하거나 `DELETE /tokens/:id` 로 폐기하기 전까지 계속 쓴다.
- **`/start` 는 요청의 `blog` 를 계정으로 믿지 않는다.** 블로그 아이디는 공개 정보다. 저장된 세션과 같은 `NID_AUT` 를
  가져온 브라우저만 쓰던 계정에 다시 붙고, 나머지는 새 `acct-…` 계정이 된다. 이 규칙을 풀면 남의 세션을 읽을 수 있다.
- 6자리 페어링 코드만 **5분 TTL · 1회용**이다.
- **관리자 토큰으로 남의 세션을 읽는 경로(`GET /session?user=`)는 없다.** 세션은 그 계정의 기기 토큰으로만 읽는다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `wrangler.toml` | `name = "ink"`, D1 바인딩 `DB`, Static Assets `ASSETS`, 시크릿 `ADMIN`·`KEY` 안내 |
| `schema.sql` | D1 SQLite 스키마 — `users` · `tokens` · `codes` · `sessions` (새 DB용) |
| `migrate-0.4.sql` | 0.3.0 → 0.4.0 운영 D1 마이그레이션 (`ALTER TABLE ADD COLUMN` 만, 기존 행 유지) |
| `index.js` | Worker 라우터·인증·암호화·D1 쿼리 |
| `pack.py` | `extension/` → `public/ink.zip` 패키저 (`--check` 검증) |
| `public/ink.zip` | `GET /download` 가 내려주는 확장 zip (`manifest.json` 이 맨 위, v0.5.0) |
| `test.js` | 단위 테스트 — Node 24 `node:test` + `node:sqlite` (추가 의존성 0) |

## 배포 (한 번만)

```bash
# 0. wrangler (npx 또는 전역)
wrangler login

# 1. D1 만들기 → database_id 를 wrangler.toml [[d1_databases]] 에 붙여 넣기
wrangler d1 create ink

# 2. 둘 중 하나만 — 둘 다 돌리면 "duplicate column" 오류가 난다
wrangler d1 execute ink --remote --file=./schema.sql          # 새 DB
# wrangler d1 execute ink --remote --file=./migrate-0.4.sql   # 0.3 DB 에서 올릴 때만. 0.4 → 0.5 는 할 일 없음

# 3. 시크릿 — 저장소·wrangler.toml 에 적지 않는다
wrangler secret put ADMIN     # 관리자 Bearer 토큰 (충분히 긴 랜덤 문자열)
openssl rand -base64 32 | wrangler secret put KEY   # AES-GCM 32바이트 base64

# 4. 확장 zip 패키징
python worker/pack.py         # worker/public/ink.zip

# 5. 배포
wrangler deploy               # https://ink.bloub.app
```

`KEY` 는 바꾸지 않는다 — 바꾸면 이미 저장된 세션을 복호화할 수 없어 확장이 다시 전달해야 한다.
`ADMIN` 을 잃었으면 `wrangler secret put ADMIN` 으로 새로 넣는다.

## 기본 흐름 — 확장이 6자리 코드를 발급한다 (v0.5.0)

```
1) 사용자:  네이버 로그인된 브라우저에서 확장 팝업의 "연결하기"
            확장이 NID_AUT·NID_SES 를 읽고 MyBlog.naver(내 블로그 링크)로 블로그 아이디를 자동 감지
            ──▶ POST /start {cookies, blog, nick, device}   (비인증 · IP rate-limit)
            ◀── {ok, token(확장 영구), code(6자리 · 5분 · 1회용), blog, nick, ...}
            세션은 그 자리에서 D1 sessions 에 AES-GCM 암호문으로 저장된다.
2) 사용자:  팝업에 보이는 6자리 코드를 에이전트에게 전달 (다른 에이전트를 붙일 때는 "에이전트 연결하기" → POST /code)
3) 에이전트: POST /pair/claim {code} ──▶ {ok, token(에이전트 영구), blog, user, nick}
            또는 Python `session.claim(code)`
4) 확장:    쿠키가 바뀔 때/브라우저 시작 때/서버의 want 를 볼 때 ──▶ PUT /session (Bearer 확장 토큰)
5) 에이전트: GET /session (Bearer 에이전트 토큰) → 복호화한 세션
            GET /session?refresh=1 → want 를 세우고 최대 약 8초 기다림
```

### 계정과 블로그는 다르다

- `user` 는 무작위 계정 키(`acct-<12 hex>`)이고 `blog` 가 네이버 블로그 아이디다. `user` 를 블로그 아이디로 쓰지 않는다.
  (0.4 에서 연결한 계정은 `user` 가 블로그 아이디와 같을 수 있다.)
- 확장이 `MyBlog.naver` 로 아이디를 못 찾으면 `blog` 는 `default` 로 저장된다. "모름"이라는 뜻이다.
  다음 전달 때 다시 찾아 그 이름으로 새로 저장한다.
- `?blog=` 없이 읽으면 가장 최근에 올라온 세션이 온다. 사용자가 네이버 계정을 바꿨으면 다른 블로그일 수 있다.

### 확장 내려받기

**<https://ink.bloub.app/download>** → `ink.zip` → 압축 해제 → `chrome://extensions` (웨일은 `whale://extensions`)
→ **개발자 모드** → **압축해제된 확장 프로그램 로드** → 압축을 푼 폴더(`manifest.json` 이 있는 곳)를 고른다.

## 강제 동기화 (`refresh=1` · `want` · `/poll`) — 지연 범위

| 상태 | 확장 `/poll` 주기 | `GET /session?refresh=1` 결과 |
| --- | --- | --- |
| 서비스 워커가 깨어 있음 | 약 **4초** (`setInterval`) | 보통 1~4초 안에 확장이 올려 **`source: "live"`** |
| 서비스 워커가 잠듦 | `chrome.alarms` 30초 백업 | 최대 8초 안에 안 오면 마지막 캐시 **`source: "cache"`** (에러 아님) |
| 브라우저가 꺼져 있음 | — | 항상 **`source: "cache"`** |

- `GET /session?refresh=1` 은 `users.want` 에 현재 시각을 적고 1초 간격으로 D1 을 확인한다(최대 8초).
  `want` 가 비워졌거나 세션 `updated` 가 그 시각보다 새로우면 `live`, 아니면 `cache`.
- 확장은 `GET /poll` (확장 토큰 Bearer) 로 `{ok, want}` 를 보고 `want:true` 면 즉시 `PUT /session` 을 올린다.
  Worker 는 `PUT /session` 을 저장한 뒤 `want` 를 `NULL` 로 비운다.
- 확장이 응답을 못 한 채 경과해도 `want` 는 남아 있다가, 확장이 나중에 깨어나 `/poll` 을 보면 그때 올린다.
- `refresh` 없이 부르는 `GET /session` 은 기다리지 않고 즉시 캐시를 `source: "cache"` 로 돌려준다.

## API

관리자 경로는 `Authorization: Bearer $ADMIN`, 확장·에이전트 경로는 `Authorization: Bearer <기기 토큰>`.

| 메서드 · 경로 | 인증 | body / query | 응답 |
| --- | --- | --- | --- |
| `GET /health` | — | — | `{"ok":true}` |
| `POST /start` | 없음 (IP 1분 10회) | `{schema?, cookies, blog?, nick?, device?}` | `{ok, token, code, blog, nick, user, device, created, expires, saved, valid, names, loginExpires}` — 쿠키가 유효하면 세션 즉시 저장. 확장 토큰은 `role: extension` |
| `POST /code` | 확장 토큰 | — | `{ok, code, blog, nick, user, device, created, expires}` — 새 6자리 코드(5분·1회용). 에이전트 토큰은 403 |
| `GET /poll` | 확장 토큰 | — | `{ok, want, claimed}` — `want`: 에이전트가 `refresh=1` 로 세운 동기화 요청이 있음. `claimed`: 마지막 6자리 코드를 에이전트가 씀. 에이전트 토큰 403 |
| `POST /stop` | 확장 토큰 | — | `{ok}` — 연결 해제. 그 계정의 세션·코드를 지우고 확장·에이전트 토큰을 모두 폐기한다. 에이전트 토큰 403 |
| `POST /pair/claim` | 없음 (IP 실패 10회/분) | `{code, device?}` | `{ok, id, token, user, device, role:"agent", blog, nick, created}` — 만료·사용·오류 코드 400, 실패 누적 시 429 |
| `POST /tokens` | ADMIN | `{user, device?, role?, blog?, nick?, label?}` | `{ok, id, user, device, role, blog, nick, created, token}` — **원문 1회**, D1 엔 해시만. `role` 기본값은 `agent` — 확장의 "토큰 직접 입력"에 넣을 것은 `role:"extension"` 으로 만든다 |
| `GET /tokens` | ADMIN | `?user=` (선택) | `{ok, tokens:[{id,user,device,role,blog,nick,created,used,revoked}]}` — 해시·원문 없음 |
| `DELETE /tokens/:id` | ADMIN | — | `{ok, id, revoked}` — 즉시 폐기(이미 폐기면 `already:true`) |
| `POST /pair` | ADMIN | `{user?, device?, blog?, nick?, label?}` | `{ok, code, user, device, blog, nick, created, expires}` — 6자리, 5분. `user` 는 선택(없으면 `acct-…`) |
| `PUT /session` | 기기 토큰 | `{schema:1, cookies:[...], blog?, nick?}` (`?blog=` 도 가능) | `{ok, saved, blog, nick, valid, names, expires}` — `want` 를 비운다 |
| `GET /session` | 기기 토큰 | `?blog=` · `?meta=1` · `?refresh=1` | `{ok, source:"cache"\|"live", user, blog, nick, device, valid, names, expires, updated, state:{cookies, origins}}` — `meta=1` 이면 `state` 없이 메타만 |
| `DELETE /session` | 기기 토큰 | `?blog=` (없으면 유저 전체) | `{ok, deleted}` |
| `GET /download` | — | — | `ink.zip` (`Content-Type: application/zip`, `Content-Disposition: attachment; filename="ink.zip"`) |

- 옛 확장 호환 별칭: `POST /v1/session` = `PUT /session`, `GET /v1/health` = `GET /health`.
- `sessions` PK 는 `(user, blog)` — 같은 유저·블로그에 새 전달이 오면 덮어쓴다. `blog` 기본값 `default`.
- `users` 는 `POST /start`·`POST /tokens`·`POST /pair` 때 없으면 만든다.

### 예시

```bash
# 확장이 하는 일 — 연결 (비인증, IP rate-limit)
curl -sS -X POST https://ink.bloub.app/start -H "Content-Type: application/json" \
  -d '{"schema":1,"cookies":[
        {"name":"NID_AUT","value":"...","domain":".naver.com","path":"/","session":false,"expirationDate":1790000000},
        {"name":"NID_SES","value":"...","domain":".naver.com","path":"/","session":true}],
      "blog":"deongdion","nick":"지원","device":"chrome"}'
# → {"ok":true,"token":"<확장 토큰>","code":"482913","blog":"deongdion","nick":"지원","user":"acct-3f9a1c0b7e52",...}

# 에이전트가 하는 일 — 코드 클레임 (비인증)
curl -sS -X POST https://ink.bloub.app/pair/claim -H "Content-Type: application/json" \
  -d '{"code":"482913","device":"agent"}'
# → {"ok":true,"token":"<에이전트 토큰>","user":"acct-3f9a1c0b7e52","blog":"deongdion","nick":"지원",...}

# 에이전트 — 최신 요청(브라우저가 켜져 있으면 live, 아니면 cache)
curl -sS "https://ink.bloub.app/session?refresh=1" -H "Authorization: Bearer <에이전트 토큰>"

# 확장 — 강제 동기화 요청 확인 · 새 코드 발급
curl -sS https://ink.bloub.app/poll -H "Authorization: Bearer <확장 토큰>"
curl -sS -X POST https://ink.bloub.app/code -H "Authorization: Bearer <확장 토큰>"

# 즉시 폐기
curl -sS -X DELETE https://ink.bloub.app/tokens/<id> -H "Authorization: Bearer $ADMIN"
```

Python 에서는 `session.claim(code)` 가 `POST /pair/claim` 을 부르고,
`session.peek(token=...)` 이 `GET /session?meta=1`, `session.fetch(token=...)` 이 `GET /session` 을 부른다.
`fetch` 의 결과(`{"cookies": [...], "origins": []}`)를 `session.save()` 에 넘기면 `Blog()` 가 읽는다.

## 스키마

| 테이블 | 컬럼 | 비고 |
| --- | --- | --- |
| `users` | `id`, `label`, `created`, `want` | `id` = 계정 키(`acct-…` 또는 관리자가 정한 이름, 영문·숫자·`._@-`, 1~64자). `want` = 강제 동기화 요청 시각(없으면 NULL) |
| `tokens` | `id`, `user`, `device`, `hash`, `role`, `blog`, `nick`, `created`, `used`, `revoked` | `hash` = SHA-256 hex. **만료 컬럼 없음(영구)**. `role` = `extension` \| `agent`. `blog`·`nick` = 감지된 값 |
| `codes` | `code`, `user`, `device`, `blog`, `nick`, `expires`, `used` | 6자리 문자열, `expires` = +5분, `used` 채우면 1회 소진 |
| `sessions` | `user`, `blog`, `device`, `nick`, `blob`, `iv`, `valid`, `names`, `expires`, `updated` | PK `(user, blog)`. `blob` = AES-GCM 암호문(base64), `iv` = 12바이트 base64 |

0.3.0 DB 에서 올릴 때는 `migrate-0.4.sql`(ADD COLUMN 7개)을 한 번 돌린다. 기존 토큰은 `role='agent'`, 기존 세션 `nick=''`.

## 보안 규칙

- `NID_AUT`·`NID_SES` 만 필터링한다 — 다른 쿠키·만료 쿠키·다른 도메인은 버린다. 둘 다 없으면 400.
- 쿠키 값은 응답·로그·오류 문구에 넣지 않는다. `console.log` 없음.
- 토큰 비교는 상수 시간(`same`), 토큰 조회는 해시로만. 관리자 인증도 상수 시간.
- `POST /pair/claim` 은 IP 별 1분 창에 실패 10회를 넘으면 429 (성공하면 초기화). `POST /start` 는 IP 별 1분 10회 제한.
- 요청 본문 8KB 제한(413). CORS 는 확장(`chrome-extension://…`)용으로 열려 있지만
  인증은 쿠키가 아니라 `Authorization: Bearer` 뿐이라 자격 증명이 자동 전송되지 않는다.
- 배포 후에는 `workers.dev` 가 아닌 커스텀 도메인 `ink.bloub.app` 만 쓰고, `ADMIN`·`KEY` 는 시크릿으로만 둔다.

## 테스트

```bash
node --test worker/test.js     # Node 24 (node:sqlite 메모리 DB 에 schema.sql 적용) — 의존성 0
python worker/pack.py --check  # public/ink.zip 이 extension/ 과 같은지
```

`test.js` 는 암호화/복호화, 토큰 해시·폐기, `/start`(남의 아이디로 계정 탈취 불가 포함)·`/code`·`/poll`·`/stop`, 코드 TTL·1회 소진·rate-limit,
`/session` PUT/GET/DELETE, `refresh=1` 의 `source: live` / `source: cache`, `/download` 헤더·본문을 실제 핸들러로 검증한다.
