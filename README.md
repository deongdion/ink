# ink

네이버 블로그 **스마트에디터 ONE** 글쓰기·발행을 위한 **순수 Python 라이브러리**(`components`) +
**브라우저 확장**(`extension/`, MV3) + **세션 수신기**(로컬 loopback 또는 원격 `https://ink.bloub.app`,
Cloudflare Worker + D1).

이 문서 하나가 **에이전트용 실행 설명서**다. 저장소 URL 을 받은 AI 에이전트가 이 파일만 읽고
설치 → 세션 페어링 → 글 구성 → 미리보기 → 초안 → (사용자 확인) → 발행 → 확인까지 수행할 수 있게 썼다.
CLI 는 없다 — 전부 `import` 와 HTTP 로 쓴다.

```python
from components import Blog, fill, render, sanitize, templates, blocks, themes, session
```

## 0. 먼저 지킬 선

1. **발행·예약은 되돌리기 어렵다.** 사용자 계정으로 나가는 일이므로 **사용자 확인 없이 발행하지 않는다.**
   처음 쓰는 계정·글은 `dry=True` → `mode="editor"` → `mode="draft"` → (사용자 확인) → `mode="publish"` 순서.
2. 이 도구는 **본인 블로그의 본인 글**만 다룬다.
3. **세션 파일·쿠키(`NID_AUT`·`NID_SES`)·토큰(로컬 페어링 토큰, 원격 기기 토큰, 관리자 `ADMIN`) 값을
   보고·로그·커밋에 남기지 않는다.** 메타(이름·만료)만 읽는다.
4. 확인되지 않은 선택자·경로를 지어내지 않는다. 화면이 바뀌었으면 `mode="editor"` 로 열어 보고 사용자에게 알린다.
5. 수신기·확장에 자동 로그인·캡차/봇탐지 우회·UA/`navigator.webdriver` 조작·쿠키 쓰기를 넣지 않는다.
   로그인은 사용자가 브라우저에서 평소처럼 직접 한다.

---

## 1. 설치

```bash
python -V                          # 3.12 이상
pip install -e ".[publish]"        # 핵심 + 발행(Playwright)
playwright install chromium        # 로컬 발행용 (한 번만)
pip install -e ".[images]"         # (선택) 사진 후처리 Pillow·piexif·numpy
python -m pytest -q                # 테스트 — 네트워크·브라우저 없이 돈다
```

원격 세션 조회(`session.fetch`)와 확장 패키징(`worker/pack.py`)은 표준 라이브러리만 쓴다. 새 의존성 없음.

---

## 2. 세션 연결 — 한 번만

세션은 **브라우저 확장**이 로그인된 네이버의 `NID_AUT`·`NID_SES` 두 쿠키만 읽어 수신기로 보낸다.
수신기는 두 가지 중 하나다.

| 방식 | 수신기 | 언제 |
| --- | --- | --- |
| **원격 (기본)** | `https://ink.bloub.app` — Cloudflare Worker + D1 | 여러 PC·여러 사용자. 쿠키는 AES-GCM 암호문으로만 저장 |
| 로컬 loopback | `http://127.0.0.1:8766` — `session.serve()` | 같은 PC 한 대에서만 쓸 때(선택) |

### 2-A. 원격 수신기 `https://ink.bloub.app` — 기본 흐름

```
관리자: POST /pair {user, device}  ──▶ 6자리 코드 (5분 TTL · 1회용)
사용자: 확장 팝업에 주소 + 6자리 코드 입력  ──▶ POST /pair/claim
        ──▶ 기기 토큰 발급 · chrome.storage.local 에 영구 저장
확장: 쿠키가 바뀔 때마다/브라우저 시작 때  ──▶ PUT /session (Bearer 기기 토큰)
        ──▶ D1 sessions 에 AES-GCM 암호문 저장 (NID_AUT·NID_SES 필터)
Python: session.fetch(url, token, blog=None) ──▶ GET /session ──▶ state 사전
```

- **기기 토큰은 만료가 없다.** 한 번 받으면 `DELETE /tokens/:id` 로 폐기하기 전까지 계속 쓴다.
  다시 입력·재페어링이 필요 없다. **6자리 페어링 코드만 5분 TTL·1회용**이다.
- 확장 받기: **<https://ink.bloub.app/download>** → `ink.zip` 내려받기 → 압축 해제 →
  크롬/웨일 주소창에서 `chrome://extensions` (웨일은 `whale://extensions`) → **개발자 모드** 켜기 →
  **압축해제된 확장 프로그램 로드** → 압축을 푼 폴더(`manifest.json` 이 있는 폴더)를 고른다.
  zip 이 아직 없으면 `https://github.com/deongdion/ink/archive/refs/heads/main.zip` 에서 `extension/` 폴더를 쓴다.
- 관리자 코드 발급 (`ADMIN` 토큰은 서버 시크릿 — 사용자에게는 6자리 코드만 전달):

```bash
curl -sS -X POST https://ink.bloub.app/pair \
  -H "Authorization: Bearer $ADMIN" -H "Content-Type: application/json" \
  -d '{"user":"<유저id>","device":"chrome"}'
# → {"ok":true,"code":"123456","user":"...","device":"chrome","created":"...","expires":"..."}
```

- 사용자는 확장 팝업의 **연결 설정**에서 수신기 주소 `https://ink.bloub.app` 와 6자리 코드를 넣고 **연결**을 누른다.
  토큰은 자동 발급·저장되고 끝난다. (수동 토큰 붙여넣기는 "고급" 접힘으로 내려 있다.)
- Python 쪽에서 원격 세션 읽기:

```python
from components import session

state = session.fetch("https://ink.bloub.app", token="<기기토큰>")          # 최신 세션
state = session.fetch("https://ink.bloub.app", token="<기기토큰>", blog="myblog")
# → {"cookies": [NID_AUT, NID_SES], "origins": []}  — Store 와 호환
session.Store("state.json").save(state)   # 로컬 파일로 받고 싶으면
```

- 관리자 API(스크립트·회수 관리용, 모두 `Authorization: Bearer $ADMIN`):
  `POST /tokens {user, device}` (원문 1회 반환, D1엔 SHA-256 해시만) · `GET /tokens[?user=]` (해시·원문 미노출) ·
  `DELETE /tokens/:id` (즉시 폐기) · `POST /pair {user, device}` · `POST /pair/claim {code}` (비인증·rate-limit) ·
  `PUT /session` · `GET /session[?blog=][&meta=1]` · `DELETE /session[?blog=]` · `GET /health` · `GET /download`.
  Worker 배포·스키마·시크릿은 [worker/README.md](worker/README.md).

### 2-B. 로컬 loopback 수신기 (같은 PC 전용, 선택)

```python
from components import session

session.pair(reveal=True)   # 토큰 파일 생성(원문은 파일·반환값에만). 기본 %LOCALAPPDATA%\ink\token / ~/.config/ink/token
session.serve()             # 127.0.0.1:8766 에만 바인딩 (Ctrl+C 까지)
```

확장 팝업의 연결 설정에서 주소를 `http://127.0.0.1:8766` 으로 바꾸고 **토큰 직접 입력**에 위 토큰을 붙여 넣는다.
확장은 `PUT /session` (옛 확장은 `POST /v1/session`, 둘 다 받는다)로 보내고,
수신기는 `Host`(127.0.0.1/localhost)·`Origin`(chrome-extension)··`Bearer` 토큰·8KB 제한·`application/json`·
허용 쿠키(NID_AUT·NID_SES 둘 다·만료 안 됨)를 확인해 원자적 0600(`state.json`)으로 저장한다.
`GET /v1/health` 는 토큰 없이 생존만 알린다.

### 2-C. 세션 확인

```python
session.status()            # {"found","valid","names","cookies","expires","path"} — 값 없음
session.status(check=True)  # + 네이버 HTTP 로그인 확인 → "checked" (MISSING/EXPIRED 면 raise)
session.check()             # {"signed","id","nick","status", ...}
session.save("NID_AUT=...; NID_SES=...")   # 수동 복구 fallback (파일로 저장)
session.clear()             # 세션 파일 + id 캐시 삭제
```

기본 세션 파일: Windows `%LOCALAPPDATA%\ink\state.json`, 그 밖 `~/.config/ink/state.json`.
`NB_SESSION_FILE` 또는 `session=` 인자로 바꾼다. `MISSING`/`EXPIRED` 면: 브라우저에서 다시 로그인 →
확장이 전달 → `blog.me()` 확인.

---

## 3. 글 구성 — 콘텐츠와 동적 판단 원칙

### 3.1 한눈에 보는 루프

```
세션·blog.me() 확인 → 테마 → 콘텐츠 작성 → fill + preview → dry → draft → (사용자 확인) → publish
```

| 단계 | 코드 | 통과 기준 |
| --- | --- | --- |
| 1 세션 | `blog.me()` | `signed: True`, `id` 채워짐 |
| 2 브랜딩 | `themes.load("theme.yaml")` | `render.page(...)` 로 눈으로 확인 |
| 3 작성 | `content` 사전 (3.4) | `fill(...).complete is True` |
| 4 확인 | `blog.post(..., dry=True)` | `dialog`·`blocks` 확인 |
| 5 초안 | `blog.post(..., mode="draft")` 또는 `mode="editor"` | `ok: True` |
| 6 발행 | **사용자 확인 뒤** `mode="publish"` / `mode="schedule"` | `url`·`verified` |

### 3.2 블로그 아이디·테마

```python
from components import Blog, themes

blog = Blog()               # 기본 세션 파일 · id 는 세션에서 자동 감지
blog.me()                   # {"signed": True, "id": "myblog", "nick": "...", ...}
blog.categories()           # [{"no": "27", "name": "여행", "path": "여행", "postCount": 12}, ...]

theme = themes.load("theme.yaml")   # themes.Theme.default() · "classic" · YAML/JSON 경로
```

`id` 우선순위: 명시 `Blog(id="myblog")` > 세션에 묶인 캐시(`state.meta.json` — `id`·`nick`·단방향 지문만,
쿠키 값 없음) > 라이브 확인(`BlogUserInfo.naver`). 세션이 바뀌면 캐시는 자동 무효.
테마 키(`fontfamily`·`bodysize`·`textcolor`·`highlightbg`·`tableheaderbg`·`quotelayout`·`linelayout` 등)는
사용자 블로그의 기존 글 톤에 맞춘다. 문서 하나만 바꾸려면 `theme.patch(body="fs16")`.

### 3.3 콘텐츠 사전

템플릿(`review`·`info`·`place`·`simple` 또는 커스텀, `templates.names()`)은 블럭 순서만 정한다. 글은 사전에 쓴다.

```python
content = {
    "title": "난바 환전소 수수료 비교, 공항보다 얼마나 쌀까",
    "texts": [
        "첫 문단은 결론부터. 두 문장 안에 끝낸다.\n다음 두 문장은 줄바꿈으로 끊는다.",
        "다음 문단. 모바일 화면에서 한 덩어리로 보이지 않게 호흡을 나눈다.",
    ],
    "quotes": [{"text": "공항이 싸다? 절반만 맞는 말이에요", "style": "defaultcenter"}],
    "tables": [[["구분", "공항", "시내"], ["수수료", "3%", "1.5%"]]],
    "links": [{"url": "https://..."}],                 # 링크 카드
    "anchors": [{"text": "예약하기", "url": "https://...", "at": "tail"}],
    "images": [[{"url": "./p1.jpg"}], [{"url": "./p2.jpg"}]],
    "hook": "난바 환전, 여기만 알면 끝",     # 대표 사진 위 문구
    "cover": 0,
    "hashtags": ["난바환전", "오사카여행"],
}

from components import fill, render

result = fill("review", content, theme=theme)
assert result.complete, result.unfilled
render.write(result.document, "preview.html", theme=theme)
```

빈 칸이 남으면 `result.unfilled` 에 이유가 나온다. `preview.html` 을 열어 제목·문단·표·사진·링크 순서를 직접 확인한다.
문자열 안의 마크다운 표(`| a | b |`)는 자동으로 떼어 그 자리 뒤에 네이버 네이티브 표 블럭으로 넣는다.

### 3.4 동적 원칙 — 고정 숫자·공식 대신 매번 계산

글자 수·문단 수·이미지 수·태그 개수·검색량·발행 건수의 고정 목표는 두지 않는다. 아래 기준을 **그때그때 실측**해 정한다.

**제목** — 독자가 실제로 검색창에 칠 말과 모바일 목록에서 잘리는 위치를 기준으로 정한다.
핵심 주제를 앞쪽에 자연스럽게 두고, 숫자·기간·개수는 훑어보는 데 도움이 될 때만 쓴다.
같은 키워드 반복·특수문자 구분 도배로 제목을 채우지 않는다.

**문단** — 문장 수·글자 수 목표를 맞추지 말고, 한 문단에 한 가지 생각만 담아 모바일에서 눈이 쉴 곳을 만든다.
문단 묶음 사이에는 빈 문단으로 호흡을 주고, 소제목·사진·표 앞뒤는 앞뒤 흐름을 보고 띄운다.
소제목은 굵은 텍스트 한 줄보다 `quote(defaultcenter)` + `line(line5)` 같은 조합으로 세운다.
도입 구조·소제목 문구·문단 길이는 글마다 바꾼다 — Q&A형·절차형·비교표형·실수 사례형·체크리스트형을 돌려 쓴다.

**분량** — 주제의 궁금증을 풀고 독자가 직접 확인·판단하는 데 **실제로 필요한 만큼** 쓴다.
상위 노출 문서들의 평균 분량·구성을 보고 "더 얇지도, 물타기도 아닌" 차별점을 낼 만큼.
짧게 해결되면 짧게, 비교·조건·예외가 많으면 깊게. 분량을 채우려는 반복·군더더기는 넣지 않는다.

**표·사진** — 수치 비교는 이미지 카드가 아니라 **네이버 네이티브 표**(`table`)로 넣는다.
사진은 독자가 이해·확인하는 데 필요한 경우에만, 매 글 새로 만든다(이전 글 사진 재사용 금지).
썸네일은 실사 배경 + 반투명 딤 + 가운데 흰 굵은 문구 1~2줄. 배지·워터마크·벡터 일러스트는 넣지 않는다.
만든 사진은 발행 전에 `sanitize.batch([...], "out/")` 로 한 번 굽는다 — 생성 이미지 지문을 지우고
자연 파일명·비율 혼합·카메라 EXIF(GPS 없음)로 바꾼다. 한 글의 사진은 같은 기기·같은 촬영 세션으로 묶는다(첫 장만 1:1 썸네일).

**서식 변주** — `components.content.variation.Profile.random()` 으로 서체·본문 크기·글자색·구분선·링크카드 배치를
글마다 뽑는다. 매 글 같은 조합이면 내용과 무관하게 "같은 틀"이 된다.
문서의 모든 id 는 네이버 기본 형식 `SE-<uuid4>` 다(`components.ids.make`). 순차 번호(`p-d10cp11`)는 쓰지 않는다.

**해시태그** — 실제 사용자가 검색할 법한 표현(변형·오타 포함)에서 고른다. 개수를 채우려 하지 말고 본문과 맞는 것만 남긴다.

**태도** — 가보지 않은 곳을 다녀온 척 쓰지 않는다. 공식 규정·실제 계산 예시·예외 케이스를 넣는다.

### 3.5 동적 운영 원칙 — 검색 노출·색인 피드백 루프

**키워드는 '실제 경쟁'으로 고른다** — 고정 검색량 임계치를 쓰지 말고 키워드마다
최근 공급(상위를 차지한 최신 글 비율, 문서 수 포화도, 상위 결과의 최신성·충족도)과
수요(사람들이 실제로 찾는지 — 최근 유입 검색어·조회)를 함께 본다.
큰 대표 키워드는 초기엔 포화이기 쉬우므로 질문형·조건형 세부 키워드부터 공략한다.
찾는 사람이 거의 없는 키워드는 1위여도 피한다. 순위는 블로그 탭이 아니라 **통합검색 첫 페이지 노출** 기준으로 확인한다.

**색인부터 확인하고 규모를 키운다** — 발행을 늘리기 전에 최근 글이 실제로 검색 색인에 올라오는지 본다.
연속으로 빠지는 흐름이면 발행량을 늘리지 말고 원인(키워드·주제 편중, 구조 반복, 외부 요소 등)을 먼저 본다.
이미 검색에서 빠진 옛 글은 본문을 여러 번 고쳐도 잘 돌아오지 않는다 — 새 규칙을 적용한 **앞으로의 새 글**로 회복한다.

**발행 빈도·간격은 계정의 색인 반응에 맞춰 가변** — 고정 간격·고정 건수로 찍어내지 않는다.
계정 상태(신규·회복·안정)와 최근 글의 색인·유입 반응을 보고 다음 발행 시점과 간격을 늘리거나 줄인다.
초기·회복 구간에서는 간격을 넓게, 반응이 안정되면 그 반응에 맞춰 조정한다.
연달아 올리다 플랫폼이 튕기면(`dwell`) 간격을 늘린다.

**기계적 흔적을 남기지 않는다** — 글마다 구조·문구·서식·문단 배치·발행 시각을 조금씩 다르게 한다.

**초기·미승인 블로그의 금기** — 검색 신뢰나 수익 프로그램 승인이 자리 잡기 전에는
외부 링크·전화번호·외부 이미지 URL·제목 배경의 숨은 이미지(히든 요소)를 본문에 두지 않는다.
외부 안내는 링크·번호 대신 텍스트로 설명하고, 이미지는 직접 업로드한 것만 쓴다. 공지·홍보 글은 최소한으로.

**카테고리·소통** — 글이 쌓이는 속도에 맞춰 카테고리를 굵게 묶는다. 글 0~1개짜리 빈 분류를 먼저 쪼개지 않는다.
댓글·서로이웃 같은 소통 신호는 꾸준히 챙기되, 조회수 전환점은 결국 검색 노출과 홈판 유입이다.

### 3.6 계획 확인과 초안

```python
blog = Blog(pc=True)        # 집 PC 크롬(한국 IP)으로 발행. 로컬이면 Blog()

# ① 계획만 (브라우저를 열지 않는다)
blog.post("review", content, theme=theme, mode="schedule", schedule="2099-01-02 09:00",
          category="환전·결제", tags=["난바환전", "오사카여행"], visibility="public", dry=True)

# ② 편집기까지만 / 임시저장
blog.post("review", content, theme=theme, mode="editor", images=images)
blog.post("review", content, theme=theme, mode="draft", category="환전·결제",
          tags=["난바환전", "오사카여행"], visibility="public", images=images)
```

이미 문서가 있으면 `blog.publish(doc, mode="draft", ...)`. `images` 는 `{문서 사진 src: 실제 경로·URL}`
또는 사진 순서 목록이다.

* `category` 는 **이름이 정확히** 같아야 한다. 헷갈리면 `blog.categories()` 로 `path`·`no` 를 확인하고 `number="27"` 로 준다.
* `visibility`: `public|neighbor|mutual|private`. 못 찾으면 발행하지 않고 멈춘다(`HIDDEN`).
* 예약은 지금보다 충분히 뒤(플랫폼이 허용하는 최소 간격 이상)로 잡고, 편집기가 받는 분 단위에 맞춘다(`SCHEDULE`).
* 사진을 하나라도 못 올리면 발행하지 않는다(`ABSENT`; `partial=True` 로만 푼다).
* 연달아 발행하면 플랫폼이 튕길 수 있으니 `dwell` 로 간격을 둔다 — 실제로 막히면 간격을 늘린다.

### 3.7 발행 (사용자 확인 뒤)

```python
result = blog.post("review", content, theme=theme, mode="publish", category="환전·결제",
                   tags=["난바환전", "오사카여행"], visibility="public", images=images)
result["ok"], result["url"], result["verified"], result["tags"], result["missed"], result["warnings"]
```

- 태그는 팝업 칩이 아니라 글에 붙은 값(RSS)으로 다시 확인한다.
- 발행 단추를 누르기 전에 멈추면 `BLOCKED` — 아무것도 발행되지 않았으니 원인을 고쳐 다시 걸어도 안전하다.

---

## 4. API 빠른 참조

### `Blog(...)`

```python
Blog(
    session=None,        # None → NB_SESSION_FILE > 플랫폼 기본 경로
    id=None,             # None 이면 세션에서 자동 감지
    *,
    pc=False,            # True → 편집기·발행을 집 PC 크롬에서 (한국 IP)
    url=None,            # 기본 https://pc.rockp.in
    token=None,          # 기본 PC_AGENT_TOKEN 환경변수
    channel="chrome",
    headless=False,
)
```

| 메서드 | 하는 일 |
| --- | --- |
| `blog.id` | 명시 `id=` > 세션에 묶인 캐시 > 라이브 `BlogUserInfo.naver` 자동 감지 |
| `blog.me()` | 로그인 확인 → `{"signed", "id", "nick", "status", "via", "session"}` |
| `blog.categories()` | 분류 목록 — 번호·이름·부모·경로·글 수 |
| `blog.preview(doc, out=None, *, theme=None, title=None)` | 미리보기 HTML 문자열 (주면 `out` 에도 씀) |
| `blog.payload(doc, uploads=None, *, signs=None, font=None, align=None, hero=None)` | 발행 폼 문서 `{"document", "warnings"}` |
| `blog.publish(doc, mode="draft", images=None, category=None, schedule=None, dry=False, ...)` | 문서 발행 / `dry` 계획 확인 |
| `blog.post(template, content, mode="draft", images=None, category=None, schedule=None, dry=False, ...)` | `fill` + `publish` 한 번에 |

`doc` 는 문서 사전, `fill()` 결과(`Result`), `{"document": {...}}` 껍데기, JSON/YAML 경로 모두 받는다.

`publish` / `post` 추가 인자: `mode`(`editor|draft|publish|schedule`) · `images` · `category`·`number`·`parent` ·
`tags`(목록 또는 `"a,b"`, 최대 30개) · `visibility` · `schedule`(`"YYYY-MM-DD HH:MM"` 또는 `datetime`) ·
`dry` · `title` · `theme` · `font`·`align` · `dwell` · `partial` · `headless`.

반환은 사전이다: `ok`, `via`(`local`/`pc`), `id`, `mode`, `url`, `uploaded`, `failed`, `skipped`, `missed`,
`detail`, `tags`, `warnings`, `verified`, `screenshot`. `post()` 는 `document`, `complete`, `unfilled`,
`notes`, `components` 를 더한다. `dry=True` 면 `{"ok": True, "dry": True, "via", "id", "mode", "plan", "dialog", "images", "blocks", "theme"}`.

### 순수 함수 API

| 이름 | 내용 |
| --- | --- |
| `fill(template, content, *, images=None, hook=None, cover=0, theme=None, registry=None, slots=0, strip=False, hero=None, styled=True)` | 템플릿+콘텐츠 → `Result` |
| `render.page(document, *, theme=None, title=None, limit=760)` · `render.article` · `render.summary` · `render.write` | 미리보기 HTML · 본문 HTML · 블럭 요약 · 파일 쓰기 |
| `sanitize.clean(src, out, *, kind="body", seed=None, ...)` · `sanitize.batch(items, out, *, thumb=0, seed=None)` | 사진 후처리(한 장 / 한 글 묶음) |
| `templates.Template` · `templates.names()` · `templates.save` · `templates.home` | 템플릿 |
| `blocks.SLOTS` · `blocks.make` · `blocks.default()` · `blocks.Registry` | 블럭·커스텀 블럭 |
| `themes.Theme` · `themes.load` · `themes.PRESETS` | 테마 (`default`, `classic`) |
| `build(document, *, font, align, uploads, signs, ...)` · `run(document, id, plan, ...)` · `Publisher` · `Plan` | 저수준 발행기 |

### 세션 API

```python
session.save(src, session=None)            # 쿠키 문자열·목록·state 사전 → state.json (NID_AUT·NID_SES만)
session.status(session=None, *, check=False, fetcher=None, timeout=15.0)
session.check(session=None, *, state=None, fetcher=None, timeout=15.0, strict=False)
session.pair(token=None, *, rotate=False, reveal=False)   # 로컬 loopback 페어링 토큰 파일
session.serve(port=None, *, session=None, token=None)     # 로컬 loopback 수신기 (127.0.0.1:8766)
session.fetch(url="https://ink.bloub.app", token=None, blog=None, *, timeout=15.0)  # 원격 세션(GET /session)
session.clear(session=None)                # 세션 파일 + id 캐시 삭제
```

기본 세션 파일: Windows `%LOCALAPPDATA%\ink\state.json`, 그 밖 `~/.config/ink/state.json`.
환경변수 fallback 은 두 개뿐 — `NB_SESSION_FILE`, `PC_AGENT_TOKEN`.
`pc=True` 면 발행 코드가 PC 로 올라가 그 PC 의 파이썬(venv)으로 돌고, 편집기·발행만 진짜 크롬(한국 집 IP)에서 한다.

### 오류

모든 오류는 `components.Fault` 하위이고 `.code` 와 `.exitcode` 를 들고 다닌다(`1` 실행 · `2` 입력 · `3` 발행 차단).

| `code` | 원인 / 대처 |
| --- | --- |
| `MISSING` / `EXPIRED` | 세션 없음/만료 — 브라우저에서 다시 로그인 → 확장이 전달 → `blog.me()` 확인 |
| `UNSET` | `Blog(id="myblog")` 로 직접 주거나 세션을 다시 전달 |
| `UNINSTALLED` | `pip install -e ".[publish]"` · `playwright install chromium` |
| `CATEGORY` | `blog.categories()` 의 `path` 와 철자 비교, 또는 `number=` |
| `HIDDEN` | `public|neighbor|mutual|private` 중 하나 |
| `SCHEDULE` | 지금보다 충분히 뒤, `YYYY-MM-DD HH:MM` |
| `ABSENT` / `FAILED` | 경로 확인 후 `mode="editor"` 로 화면을 보며 재시도 |
| `UNREACHABLE` / `CRASHED` | `PC_AGENT_TOKEN`·`url`·PC 에이전트 상태 확인 |
| `DENIED` / `CORRUPT` | 토큰이 맞는지(원격 기기 토큰은 `DELETE /tokens/:id` 로 폐기됐는지), 본문 형식 확인 |
| 선택자가 안 맞음 | 네이버가 화면을 바꿈 — 발행은 누르기 전에 멈춘다. 화면을 보고 사용자에게 알린다 |

---

## 5. 저장소 구조 · 보안

```
components/
  blog.py       Blog 클라이언트
  config.py     기본 경로 · 선택적 환경변수 두 개
  errors.py     Fault 와 코드
  categories.py 블로그 카테고리
  session/      store · meta · check · receiver · remote(fetch) · login
  content/      blocks · tables · registry · templates · theme · fill · publishform · variation
  render/       preview
  editor/       jsbridge.py · src/*.js · build.py · bridge.js · version.py
  publish/      plan · publisher · images · editor · verify
  images/       sanitize
  presets/      내장 템플릿 (review · info · place · simple)
  pc/           rpc · runner · publish
extension/      MV3 확장 (manifest · background · popup · connect · avatar · icons · README)
worker/         Cloudflare Worker + D1 (index.js · schema.sql · wrangler.toml · pack.py · public/ink.zip · README)
examples/       콘텐츠·테마·템플릿·발행 예시
tests/          pytest (test*.py) — 네트워크·브라우저 없이
```

- 원격 수신기(`worker/`)는 쿠키를 `NID_AUT`·`NID_SES` 만 골라 AES-GCM(32바이트 `KEY`)으로 암호화해 D1 에 저장하고,
  기기 토큰은 SHA-256 해시만 저장한다. 토큰 비교는 상수 시간. 페어링 코드는 5분 TTL·1회용, 실패 시도는 rate-limit.
  기기 토큰은 만료 없음 — 폐기는 `DELETE /tokens/:id`.
- 로컬 수신기는 `127.0.0.1` 에만 바인딩한다. 터널·외부 주소로 local loopback 을 열지 않는다.
- 쿠키 값·토큰은 응답·로그·저장소 화면에 남기지 않는다. 확장은 `chrome.storage.local` 에 수신기 주소·기기 토큰·
  마지막 전달 메타만 저장하고, 쿠키 값은 저장하지 않는다. 콘텐츠 스크립트·원격 스크립트·쿠키 쓰기 없음.
- `.gitignore` 에 세션 파일(`state*.json`)·토큰(`token`)·`secrets/`·`.env` 가 있다 — 커밋하지 않는다.

## 6. 개발·검증

```bash
python -m pytest -q                       # Python 테스트 (네트워크·브라우저 없이)
python -m components.editor.build --check # bridge.js 가 src 와 같은지
node --check extension/background.js extension/connect.js extension/popup.js extension/press.js components/editor/bridge.js
node --test worker/test.js                # Worker 단위 테스트 (Node 24 node:test + node:sqlite, 의존성 0)
python worker/pack.py --check             # worker/public/ink.zip 이 최신인지
```

`bridge.js` 는 `components/editor/src/*.js` 의 산출물이다 — 고칠 때는 src 를 고치고 `python -m components.editor.build` 를 돌린다.
확장 zip 은 `python worker/pack.py` 로 다시 만든다(`extension/` 기준, `README.md`·숨김·캐시 제외, `manifest.json` 이 맨 위).
