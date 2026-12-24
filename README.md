# nbcomponents

네이버 블로그 **스마트에디터 ONE 블럭 컴포넌트 · 템플릿 · 채우기 · 발행**을 위한
**순수 Python 라이브러리**다. CLI 는 없다 — `import` 로 바로 쓴다.

```python
from components import Blog, fill, render, sanitize, templates, blocks, themes, session
```

- 블로그 글을 만드는 일만 한다 — 분석·통계·키워드·검색·서로이웃·MCP 서버는 없다.
- 세션은 PC의 브라우저 확장이 **같은 PC의 loopback 수신기**(`127.0.0.1:8766`)로만 넘긴다.
  쿠키(`NID_AUT`·`NID_SES`) 값은 PC 밖(터널·로그·보고)으로 나가지 않는다.
- 설정은 Python 인자다. 환경변수는 선택적 fallback 두 개뿐이다 — `NB_SESSION_FILE`, `PC_AGENT_TOKEN`.
- 글을 쓰는 순서와 운영 원칙은 [docs/pickle.md](docs/pickle.md) 에 있다.

```
콘텐츠 + 템플릿 + 테마 ──fill──▶ 문서 ──render──▶ HTML 미리보기
                                   │
                                   └─ Blog.publish / Blog.post ─▶ 네이버 발행
                                       (로컬 Playwright 또는 pc=True 집 PC 크롬)
```

## 설치

```bash
python -V                          # 3.12 이상
pip install -e ".[publish]"        # 핵심 + 발행(Playwright)
playwright install chromium        # 로컬 발행용 (한 번만)
```

사진 후처리까지 쓰려면 `pip install -e ".[images]"`.
테스트는 네트워크·브라우저 없이 돈다: `python -m pytest -q`.

## 빠른 시작 — `Blog`

```python
from components import Blog

blog = Blog()                 # 기본 세션 파일을 읽고, id 는 세션에서 자동으로 읽는다

blog.me()                     # {"signed": True, "id": "myblog", "nick": "...", "via": "local"}
blog.categories()             # [{"no": "27", "name": "여행", "path": "여행", "postCount": 12}, ...]

# 템플릿+콘텐츠로 문서를 만들고 한 번에 발행 (fill + publish)
result = blog.post(
    "review",
    {"title": "제목", "texts": ["첫 문단", "둘째 문단"], "hashtags": ["태그"]},
    mode="draft",             # editor | draft | publish | schedule
    category="여행",
    tags=["여행준비", "기내반입"],
    visibility="public",
)
result["ok"], result["url"], result["warnings"]
```

처음에는 `dry=True` → `mode="editor"` → `mode="draft"` → `mode="publish"` 순서로 올리고,
실제 발행·예약은 사용자 확인 뒤에 한다.

### `Blog(...)`

```python
Blog(
    session=None,        # None → NB_SESSION_FILE > 플랫폼 기본 경로
    id=None,             # None 이면 세션에서 자동 감지
    *,
    pc=False,             # True → 편집기·발행을 집 PC 크롬에서 (한국 IP)
    url=None,              # 기본 https://pc.rockp.in
    token=None,            # 기본 PC_AGENT_TOKEN 환경변수
    channel="chrome",
    headless=False,
)
```

| 메서드 | 하는 일 |
| --- | --- |
| `blog.id` | 명시 `id=` > 세션에 묶인 캐시 > 라이브 `BlogUserInfo.naver` 자동 감지 |
| `blog.me()` | 로그인 확인 → `{"signed", "id", "nick", "status", "via", "session"}` |
| `blog.categories()` | 분류 목록 — 번호·이름·부모·경로·글 수 (세션 있으면 비공개 블로그도) |
| `blog.preview(doc, out=None, *, theme=None, title=None)` | 미리보기 HTML 문자열 (주면 `out` 에도 씀) |
| `blog.payload(doc, uploads=None, *, signs=None, font=None, align=None, hero=None)` | 발행 폼 문서 `{"document", "warnings"}` |
| `blog.publish(doc, mode="draft", images=None, category=None, schedule=None, dry=False, ...)` | 문서 발행 / `dry` 계획 확인 |
| `blog.post(template, content, mode="draft", images=None, category=None, schedule=None, dry=False, ...)` | `fill` + `publish` 한 번에 |

`doc` 는 문서 사전, `fill()` 결과(`Result`), `{"document": {...}}` 껍데기, JSON/YAML 경로 모두 받는다.

#### `publish` / `post` 추가 인자

| 인자 | 뜻 |
| --- | --- |
| `mode` | `editor`(편집기에 넣기만) · `draft`(임시저장) · `publish`(즉시) · `schedule`(예약) |
| `images` | 발행할 사진 — `{문서 사진 src: 경로·URL}` 또는 사진 순서 목록 |
| `category`, `number`, `parent` | 분류 이름(정확히 일치) 또는 번호 |
| `tags` | `["태그1", "태그2"]` 또는 `"태그1,태그2"` (최대 30개) |
| `visibility` | `public` · `neighbor` · `mutual` · `private` |
| `schedule` | 예약 시각 `"YYYY-MM-DD HH:MM"` (또는 `datetime`) — 5분 뒤 이후, 편집기는 10분 단위 |
| `dry` | 브라우저를 열지 않고 계획·대화상자 값·블럭 요약만 돌려준다 |
| `title` | 문서 제목 블럭과 다른 제목을 넘길 때 |
| `theme` | 발행 전 문서에 입힐 테마 (이름·경로·`Theme`) — 주면 `font`/`align` 기본값도 따라간다 |
| `font`, `align` | 서체(`nanumgothic`, `nanumsquare`, …) · 정렬(`left`, `center`, `right`) |
| `dwell` | 발행 전 머무는 초 (연달아 올릴 때 `30` 이상) |
| `partial` | 사진을 못 올려도 발행 모드에서 계속 (기본은 차단 `ABSENT`) |
| `headless` | 로컬 Playwright 창 숨김 (기본 `True`) |

반환은 사전이다: `ok`, `via` (`local`/`pc`), `id`, `mode`, `url`, `uploaded`,
`failed`, `skipped`, `missed`, `detail`, `tags`, `warnings`, `verified`,
`screenshot`. `post()` 는 여기에 `document`, `complete`, `unfilled`, `notes`, `components` 를 더한다.
`dry=True` 면 `{"ok": True, "dry": True, "via", "id", "mode", "plan", "dialog", "images", "blocks", "theme"}`.

## 순수 함수 API

```python
from components import fill, render, sanitize, templates, blocks, themes

theme = themes.load("classic")            # themes.Theme.default() · YAML/JSON 경로 · 이름
result = fill("review", content, theme=theme)   # Result(document, unfilled, warnings, ...)
result.complete, result.unfilled, result.warnings

html = render.page(result.document, theme=theme)
render.write(result.document, "preview.html", theme=theme)

templates.names()                      # 내장 review · info · place · simple + 사용자 템플릿
templates.Template.load("review").slots
blocks.SLOTS, blocks.make("text", "SE-...")
```

| 이름 | 내용 |
| --- | --- |
| `fill(template, content, *, images=None, hook=None, cover=0, theme=None, registry=None, slots=0, strip=False, hero=None, styled=True)` | 템플릿+콘텐츠 → `Result` |
| `render.page(document, *, theme=None, title=None, limit=760)` | 미리보기 HTML |
| `render.article`, `render.summary`, `render.write` | 본문 HTML · 블럭 요약 · 파일 쓰기 |
| `sanitize.clean(src, out, *, kind="body", seed=None, ...)` | 사진 한 장 후처리 → `Result` |
| `sanitize.batch(items, out, *, thumb=0, seed=None)` | 한 글 묶음(같은 기기·촬영 세션, 첫 장 1:1 썸네일) |
| `templates.Template`, `names`, `save`, `home` | 템플릿 |
| `blocks.*` (내장 정의·슬롯 문법), `default()`, `Registry` | 블럭·커스텀 블럭 |
| `themes.Theme`, `load`, `PRESETS` | 테마 (`default`, `classic`) |
| `build(document, *, font, align, uploads, signs, ...)` | 발행 폼 문서로 변환 |
| `run(document, id, plan, ...)` · `Publisher` · `Plan` | 저수준 발행기 |

### 콘텐츠 사전

```python
content = {
    "title": "글 제목",
    "texts": ["첫 칸 본문", "둘째 칸 본문"],            # text / text(head) / text(section) 순서
    "quotes": [{"text": "인용", "style": "defaultcenter"}],
    "tables": [[["항목", "값"], ["무게", "1kg"]]],
    "links": [{"url": "https://..."}],                 # 링크 카드
    "anchors": [{"text": "예약하기", "url": "https://...", "at": "tail"}],
    "hashtags": ["여행", "준비물"],
    "images": [[{"url": "./photo.jpg", "width": 1200, "height": 800}]],
    "hook": "썸네일 문구", "cover": 0,
}
```

문자열 안의 마크다운 표(`| a | b |`)는 자동으로 떼어 그 칸 바로 뒤에 표 블럭으로 넣는다.
`unfilled` 가 비면 `complete` — 빈 자리가 있으면 이유가 `warnings` 에 나온다.

## 세션 — 브라우저 확장 → loopback 수신기

```
[PC 브라우저] 확장(MV3) ── NID_AUT·NID_SES 두 쿠키만 ──▶ POST http://127.0.0.1:8766/v1/session
                                                        (Origin: chrome-extension://…, Bearer 페어링 토큰)
      ──▶ state.json (0600, 원자적)  ← 쿠키 값은 PC 밖으로 나가지 않는다
[Python] session.status() · Blog.me() → 메타만 (값 없음)
[발행] 세션 파일 로드 → 크롬 add_cookies → postwrite → 발행
```

```python
from components import session

session.pair()                            # 확장 페어링 토큰 파일 생성 (원문은 파일에만)
session.serve()                           # 127.0.0.1:8766 수신기 (Ctrl+C 까지)
session.status()                          # {"found", "valid", "names", "cookies", "expires", "path"}
session.status(check=True)                # + 네이버 HTTP 로그인 확인 → "checked"
session.check()                           # {"signed", "id", "nick", "status", ...}
session.save("NID_AUT=...; NID_SES=...")  # 쿠키 문자열 · 목록 · state 사전 (수동 fallback)
session.clear()                           # 세션 파일 + id 캐시 삭제
```

기본 세션 파일: Windows `%LOCALAPPDATA%\nbcomponents\state.json`,
그 밖 `~/.config/nbcomponents/state.json`. `NB_SESSION_FILE` 또는 `session=` 로 바꾼다.
수신기 포트·토큰 파일은 `session.serve(port=..., session=..., token=...)`,
`session.pair(token=...)` 인자로 바꾼다.

1회 설정: `session.pair()` → `session.serve()` → 브라우저 확장 관리에서 `extension/` 폴더를
**압축해제된 확장으로 로드** → 옵션 페이지에 토큰 파일 내용을 붙여넣기.
자세한 절차는 [extension/README.md](extension/README.md).

- 수신기는 `Host`(127.0.0.1/localhost), `Origin`(chrome-extension), `Bearer` 토큰, 8KB 제한,
  `application/json`, 허용 쿠키(NID_AUT·NID_SES 둘 다·만료 안 됨)를 확인하고 원자적으로 0600 저장한 뒤
  **값 없이** `{ok, saved, valid, names, expires}` 를 돌려준다.
- 확장에는 자동 로그인 POST, 캡차/봇탐지 우회, UA/`navigator.webdriver` 조작, 쿠키 쓰기가 없다.
  로그인은 브라우저에서 평소처럼 직접 한다.

### `id` 자동 감지와 캐시

우선순위: **명시 `Blog(id=...)` > 세션에 묶인 캐시 > 라이브 확인(`BlogUserInfo.naver` → `result.domainIdOrUserId`)**.

- 캐시는 세션 파일 옆 `state.meta.json` 한 줄짜리 메타다 — `id`, `nick`,
  `checked`, 그리고 쿠키들의 **단방향 SHA-256 지문**만 저장한다(쿠키 값은 절대 저장하지 않는다).
- 세션을 저장·전달·삭제하면(`session.save`, 수신기 POST, `session.clear`) 캐시는 즉시 지워지고,
  쿠키가 외부에서 바뀌어도 지문이 달라 자동으로 무효가 된다.
- 명시 `id` 도 없고 세션도 없으면 `MISSING`, 쿠키가 만료됐으면 `EXPIRED`,
  로그인은 됐는데 아이디를 못 읽었으면 `UNSET` 이다.
- `pc=True` 면 캐시·확인 모두 PC 세션 파일 옆에서 같게 동작한다.

## 집 PC 크롬으로 발행 — `pc=True`

```python
blog = Blog(pc=True, token="…")     # url 기본 https://pc.rockp.in, 토큰 기본 PC_AGENT_TOKEN
blog.me()                                  # PC 세션 메타 + checked{loggedIn, blogId, nickName}
blog.post("review", content, mode="draft")
```

- 발행 코드(`components` 패키지)는 PC 에 tar.gz 로 올라가 그 PC 의 파이썬(venv)으로 돈다.
  편집기·발행만 진짜 크롬(한국 집 IP)에서 — 접속 IP 가 가정집 대역이 된다.
- PC 의 세션 파일(확장이 저장한 것)을 읽어 크롬 컨텍스트에 주입한다. 세션이 없거나 만료면
  **편집기를 열기 전에** `MISSING`/`EXPIRED` 로 멈춘다.
- `jobs/` 는 최근 20개만 남기고 정리한다(`check`/`login`/`session` 제외).
- 저수준: `components.pc` — `Agent(token=..., url=...)`, `Remote(...)`,
  `check`, `login`, `status`, `send`.

## 오류

모든 오류는 `components.Fault` 하위이고 `.code` 와 `.exitcode` 를 들고 다닌다.
`exitcode`: `1` 실행 오류 · `2` 입력·사용법 오류 · `3` 발행 차단(아무것도 발행되지 않음).

`UNSET` · `TEMPLATE` · `CONTENT` · `MISSING` · `EXPIRED` ·
`ABSENT` · `FAILED` · `CATEGORY` · `HIDDEN` ·
`SCHEDULE` · `BLOCKED` · `UNINSTALLED` · `UNREACHABLE` ·
`CRASHED` · `DENIED` · `CORRUPT`

## 패키지 구조

```
components/
  __init__.py   공개 API (Blog · fill · render · sanitize · templates · blocks · themes · session)
  blog.py       Blog 클라이언트
  config.py     기본 경로 · 선택적 환경변수 두 개
  errors.py     Fault 와 코드
  categories.py 블로그 카테고리
  session/      store · meta · check · receiver · login
  content/      blocks · tables · registry · templates · theme · fill · publishform · variation
  render/       preview
  editor/       jsbridge.py · src/*.js · build.py · bridge.js · version.py
  publish/      plan · publisher · images · editor · verify
  images/       sanitize
  presets/      내장 템플릿 (review · info · place · simple)
  pc/           rpc · runner · publish
extension/      MV3 확장 (manifest · background · popup · options · icons · README)
docs/           pickle.md — 피클이 글을 쓰는 순서와 운영 원칙
examples/       콘텐츠·테마·템플릿·발행 예시
```

## 보안과 주의

- 세션 파일·수신기 토큰·`PC_AGENT_TOKEN` 은 로그·커밋·보고에 남기지 않는다(`.gitignore` 에 있다).
- 쿠키는 `NID_AUT`·`NID_SES` 두 개만 저장한다. `id` 캐시에는 쿠키 값이 들어가지 않는다.
- 수신기는 `127.0.0.1` 에만 바인딩한다. 터널이나 외부 주소로 노출하지 않는다.
- 이 도구는 **본인 블로그의 본인 글**만 다룬다. 발행·예약은 되돌리기 어렵다.

## 개발

```python
python -m pytest -q                     # 전체 테스트 (네트워크·브라우저 없이)
python -m components.editor.build       # src/*.js → bridge.js
python -m components.editor.build --check
```

`node --check components/editor/bridge.js` 로 브릿지 문법도 확인한다.
`bridge.js` 는 `components/editor/src/*.js` 의 산출물이다 — 고칠 때는 src 를 고치고 빌드를 돌린다.
