# nbcomponents

네이버 블로그 **스마트에디터 ONE 블럭 컴포넌트 · 템플릿 · 채우기 · 발행** 도구와
로그인 세션을 넘기는 **브라우저 확장(MV3)**.

- 블로그 글을 만드는 일만 한다 — 분석·통계·키워드·검색·서로이웃·MCP 서버는 들어 있지 않다.
- CLI `nbblog` 는 호출 1회에 JSON 한 덩어리만 낸다: 성공 `{"ok": true, …}`,
  실패 `{"ok": false, "error": "…", "code": "…", "details": {…}}`.
- 세션은 PC의 브라우저 확장이 **같은 PC의 loopback 수신기**(`127.0.0.1:8766`)로만 넘긴다.
  쿠키(`NID_AUT`·`NID_SES`) 값은 PC 밖(터널·로그·보고)으로 나가지 않는다.

```
콘텐츠 YAML + 템플릿 + 테마 ──fill──▶ 문서 JSON ──preview──▶ HTML
                                         │
                         ┌───────────────┴────────────────┐
                         ▼                                ▼
             nbblog publish (로컬 Playwright)     nbblog pc / post --via-pc
             또는 nbblog post 한 번에            (집 PC 크롬 · 한국 IP, 세션 파일 주입)
```

## 설치

```bash
python -V                          # 3.12 이상
pip install -e ".[publish]"        # 핵심 + 발행(Playwright)
playwright install chromium        # 로컬 발행용 (한 번만)
nbblog --version
nbblog blocks | head -c 300        # JSON 이 나오면 설치 끝
```

사진 후처리(`sanitize`)까지 쓰려면 `pip install -e ".[images]"`.
테스트는 네트워크·브라우저 없이 돈다: `python -m pytest -q`.

블로그 아이디는 기본값이 없다. `--blog-id` 로 주거나 환경변수로 둔다.

```bash
export NB_BLOG_ID=myblog           # blog.naver.com/<아이디>
```

## 빠른 시작

```bash
# 1) 예시 파일 받기
nbblog example --out nbexample

# 2) 문서 만들기 + 미리보기
nbblog fill --template nbexample/template.yaml --content nbexample/content.yaml \
  --theme nbexample/theme.yaml --out doc.json --preview preview.html

# 3) 발행 계획만 확인 (브라우저 안 엶)
nbblog post --template review --content nbexample/content.yaml --mode draft --dry-run

# 4) 편집기까지만 (사람이 탭에서 확인 → 직접 발행)
nbblog post --template review --content nbexample/content.yaml --mode editor

# 5) 세션 확인 (집 PC)
nbblog session status --via pc

# 6) 집 PC 크롬으로 임시저장 / 발행 / 예약
nbblog post --template review --content nbexample/content.yaml --via-pc --mode draft
nbblog pc --document doc.json --mode publish --category 여행 --tags "여행준비,기내반입"
nbblog pc --document doc.json --mode schedule --at "2026-12-30 09:00"
```

발행은 사용자 계정으로 나가는 일이다. 처음에는 `--dry-run` → `--mode editor` → `--mode draft`
→ `--mode publish` 순서로 올리고, 실제 발행은 사용자 확인 뒤에 한다.

## CLI 한눈에

| 명령 | 하는 일 |
| --- | --- |
| `nbblog blocks [--show NAME]` | 블럭·프리셋 목록/하나 보기 |
| `nbblog template list｜show｜validate｜build｜save｜path` | 템플릿 |
| `nbblog fill --template … --content … [--out doc.json] [--preview p.html]` | 템플릿+콘텐츠 → 문서 |
| `nbblog preview --document doc.json --out preview.html` | 미리보기 HTML |
| `nbblog theme list｜show｜export` | 테마 |
| `nbblog payload --document doc.json [--uploads …] [--signs …]` | 발행 폼 문서 |
| `nbblog bridge-js --document doc.json --out DIR` | `browser_evaluate` 보조 파일 묶음 |
| `nbblog session status [--check] [--via pc]` | 세션 유무·만료 메타만(값 없음) |
| `nbblog session pair [--rotate]` | 확장 페어링 토큰 발급(파일에만) |
| `nbblog session serve` | 확장 수신기(127.0.0.1:8766) |
| `nbblog session import --file｜--cookie` | 수동 fallback(복구용) |
| `nbblog session login [--headed]` | [로컬 디버그] 브라우저로 로그인 |
| `nbblog session clear` | 세션 파일 삭제 |
| `nbblog categories --blog-id ID` | 카테고리 목록(번호·부모·글 수) |
| `nbblog publish --document doc.json --mode …` | 로컬 Playwright 발행 |
| `nbblog pc --check｜--login｜--document …` | 집 PC 크롬으로 확인·발행 |
| `nbblog post --template … --content … --mode … [--via-pc]` | 생성+발행 한 번에 |
| `nbblog sanitize --in a.png --out DIR [--kind body｜thumb]` | 사진 후처리 |
| `nbblog example --out DIR` | 예시 파일 |

### 종료 코드와 오류 코드

| 종료 코드 | 뜻 |
| --- | --- |
| `0` | 성공 |
| `1` | 실행 오류 (세션·네트워크·환경) |
| `2` | 입력·사용법 오류 (인자·파일·템플릿·예약 시각) |
| `3` | 발행 차단 — 발행 단추를 누르지 않았으니 다시 걸어도 안전 |

고정 코드: `BLOG_ID_MISSING`, `TEMPLATE_INVALID`, `CONTENT_INVALID`, `SESSION_MISSING`,
`SESSION_EXPIRED`, `IMAGE_MISSING`, `IMAGE_UPLOAD_FAILED`, `CATEGORY_NOT_FOUND`,
`VISIBILITY_NOT_FOUND`, `SCHEDULE_INVALID`, `PUBLISH_BLOCKED`, `PLAYWRIGHT_MISSING`,
`PC_AGENT_UNREACHABLE`, `PC_JOB_FAILED`, `RECEIVER_AUTH_FAILED`, `RECEIVER_BAD_PAYLOAD`
(그 밖의 일반 오류는 `USAGE_ERROR`/`ERROR`).

## 콘텐츠 · 템플릿 · 테마

`fill` 의 콘텐츠 사전(JSON/YAML):

```yaml
title: "글 제목"
texts: ["첫 칸 본문", "둘째 칸 본문"]        # text / text(head) / text(section) 순서대로
quotes: [{text: "인용", style: "default_center"}]
tables: [[["항목", "값"], ["무게", "1kg"]]]
links: [{url: "https://..."}]                 # 링크 카드
inlineLinks: [{text: "예약하기", url: "https://...", at: "tail"}]   # first|head|middle|tail
hashtags: ["여행", "준비물"]
images: [[{url: "./photo.jpg", width: 1200, height: 800}]]         # 사진 칸 순서대로 후보
hiddenImages: [{src: "https://blogfiles.pstatic.net/...", width: 800, height: 600}]
places: {"12345": {placeId: "12345", name: "…", address: "…", latlng: {latitude: 37.5, longitude: 127.0}}}
textStyle: {fontSize: fs16}                   # 테마보다 우선하는 문서별 값
hook: "썸네일 문구"                           # 대표 이미지에 얹을 문구
cover: 0                                      # 문구를 얹을 사진 칸(0부터)
```

- 문자열 안의 마크다운 표(`| a | b |`)는 자동으로 떼어 그 칸 바로 뒤에 표 블럭으로 넣는다.
- 템플릿은 내장 `review`·`info`·`place`·`simple`, 또는 YAML/JSON(`nbblog template save`).
- 테마는 내장 `default`·`classic` 또는 YAML/JSON. `--theme-override key=value` 로 한 값만 바꾼다.
- 커스텀 블럭은 YAML/JSON 정의를 `--registry file.yaml` 로 넘긴다. `nbblog blocks --show NAME`.

## 세션 — 브라우저 확장 → loopback 수신기

```
[PC 브라우저] 확장(MV3) ── NID_AUT·NID_SES 두 쿠키만 ──▶ POST http://127.0.0.1:8766/v1/session
                                                        (Origin: chrome-extension://…, Bearer 페어링 토큰)
      ──▶ storage_state.json (0600, 원자적)  ← 쿠키 값은 PC 밖으로 나가지 않는다
[피클] nbblog session status --via pc → {hasLogin, expiresAt, names} 메타만
[발행] pc_runner: 세션 파일 로드 → Chrome context.add_cookies → postwrite → 발행
```

입수 경로는 **확장 수신기 하나**다(수동 fallback: `session import`, 로컬 디버그: `session login`).
환경변수 쿠키(`NAVER_COOKIE` 등) 경로는 없다.

1회 설정:

```bash
nbblog session pair          # 토큰 파일 생성: %LOCALAPPDATA%\nbcomponents\receiver-token
nbblog session serve         # 127.0.0.1:8766 수신기 (PC 발행 시 자동 기동도 시도)
```

브라우저 확장 관리 화면 → 개발자 모드 → `extension/` 폴더를 **압축해제된 확장으로 로드** →
옵션 페이지에 토큰 파일 내용을 붙여넣는다. 자세한 내용은 [extension/README.md](extension/README.md).

- 수신기는 `Host`(127.0.0.1/localhost), `Origin`(chrome-extension), `Bearer` 토큰,
  8KB 제한, `application/json`, 허용 쿠키(NID_AUT·NID_SES 둘 다·만료 안 됨)를 확인하고
  `storage_state.json` 을 원자적으로 0600 저장한 뒤 **값 없이** `{ok, savedAt, hasLogin, names, expiresAt}` 를 돌려준다.
- 세션 파일 기본 위치: `NB_SESSION_FILE` > Windows `%LOCALAPPDATA%\nbcomponents\storage_state.json`
  > 그 밖 `~/.config/nbcomponents/storage_state.json`. 옛 `NB_STORAGE_STATE`·`~/.components/naverstoragestate.json` 은
  한 릴리스 동안 읽기 fallback 으로만 본다.
- `session status --check` 는 브라우저 없이 HTTP(`BlogUserInfo.naver`)로 로그인 여부를 확인한다.
- 확장에는 자동 로그인 POST, 캡차/봇탐지 우회, UA/`navigator.webdriver` 조작, 쿠키 쓰기가 없다.

## 발행

### 로컬 Playwright — `nbblog publish`

```bash
nbblog publish --document doc.json --blog-id myblog --mode draft --images images.json
nbblog publish --document doc.json --blog-id myblog --mode schedule --at "2026-12-30 09:00" --category 여행
nbblog publish --document doc.json --blog-id myblog --dry-run
```

- `--mode`: `editor`(편집기에 넣기만) / `draft`(임시저장) / `publish`(즉시) / `schedule`(예약, 5분 뒤 이후·10분 단위).
- `--images`: `{문서 사진 src: 경로·URL·bytes등}` 또는 문서 사진 순서대로 놓은 목록 JSON/YAML.
- `--category`·`--category-no`·`--category-parent`·`--tags`·`--visibility`(public|neighbor|mutual|private)·
  `--at`·`--dwell`·`--allow-missing-images`.
- 발행된 태그는 팝업 칩이 아니라 **글에 붙은 값(RSS)** 으로 다시 확인한다.
- 사진이 빠지면 발행 모드에서는 차단(exit 3, `IMAGE_MISSING`), `editor` 모드에서는 경고만.

### 집 PC 크롬 — `nbblog pc`

```bash
nbblog pc --check --blog-id myblog                    # PC 크롬·로그인 상태 확인
nbblog pc --login --blog-id myblog                    # 로그인 창 열어 두기(사람이 직접 로그인)
nbblog pc --document doc.json --blog-id myblog --mode editor
nbblog pc --document doc.json --blog-id myblog --mode draft --images a.jpg --images b.jpg
nbblog session status --via pc                        # PC 세션 메타만
```

환경변수: `PC_AGENT_TOKEN`(필수), `PC_AGENT_BASE`(기본 `https://pc.rockp.in`),
`NB_PC_REMOTE_ROOT`(기본 `blogauto`), `NB_PC_PYTHON`, `NB_PC_CHANNEL`(기본 `chrome`),
`NB_PC_HOME`(비우면 에이전트 `/health` 의 `root` 사용).

- `pc_runner` 는 PC의 세션 파일(확장이 저장한 것)을 읽어 크롬 컨텍스트에 주입한다.
  세션이 없거나 만료면 **편집기를 열기 전에** `SESSION_MISSING`/`SESSION_EXPIRED` 로 멈춘다.
- 발행 코드(`components` 패키지)는 tar.gz 로 PC에 올려 그 PC의 venv 파이썬으로 돌린다.
- `jobs/` 는 최근 20개만 남기고 정리한다(`check`/`login`/`session` 제외).

### 한 번에 — `nbblog post`

```bash
nbblog post --template review --content content.yaml --mode draft --via-pc \
  --category "여행" --tags "여행준비,기내반입" --visibility public --out doc.json --preview preview.html
```

생성(`fill`) → (원하면 저장·미리보기) → 발행을 한 호출로 한다. 기본 `--mode editor`.

### 사진 후처리 — `nbblog sanitize`

```bash
nbblog sanitize --in a.png --out out/ --kind body            # 한 장
nbblog sanitize --in a.jpg --in b.jpg --in c.jpg --out out/  # 한 글 묶음(같은 기기·촬영 세션, 첫 장 1:1 썸네일)
```

미세 회전·가장자리 크롭·리사이즈·색 변조·노이즈·JPEG 2단 재인코딩·카메라 EXIF(GPS 없음)를 적용한다.
지문 분석(`--report`·`read_exif` 등)은 없다.

### 브릿지 — `nbblog bridge-js`

`browser_evaluate` 로 이미 열린 편집기 탭에서 움직여야 할 때 쓰는 보조 수단이다.

```bash
nbblog bridge-js --document doc.json --out bridge   # bridge.js · payload.json · scripts.json · RUN.md
```

`bridge.js` 를 한 번 실행해 `window.__NB` 를 심고, `__NB.probe()` → `__NB.uploadBatch([...])` →
`__NB.replaceDocument(...)` → `__NB.runDialog(...)` 순서로 부른다.
`bridge.js` 는 `components/editor/src/*.js` 를 `python -m components.editor.build` 로 이어붙인 산출물이다
(직접 고치지 말고 src 를 고친다).

## Python 모듈로 쓰기

```python
from components import Theme, fill, to_publish_document, publish_document, PublishPlan

theme = Theme.default()
result = fill("review", {"title": "제목", "texts": ["본문"]}, theme=theme)
document = result.document
payload = to_publish_document(document, font=theme.font_family, align=theme.body_align)
```

패키지 구조:

```
components/
  config.py   errors.py   ids.py   net.py   categories.py
  session/    store.py · check.py · receiver.py · login.py
  content/    blocks.py · tables.py · registry.py · templates.py · theme.py · fill.py · publishform.py · variation.py
  render/     preview.py
  editor/     jsbridge.py · src/*.js · build.py · bridge.js · version.py
  publish/    plan.py · publisher.py · images.py · editor.py · verify.py
  images/     sanitize.py
  pc/         rpc.py · runner.py · publish.py
  cli/        main.py · common.py · commands/{content,session,publish,categories,pc,images}.py
extension/    manifest.json · background.js · popup.* · options.* · icons/ · README.md
```

## 보안과 주의

- 세션 파일과 수신기 토큰은 로그·커밋·보고에 남기지 않는다(`.gitignore` 에 있다).
- 쿠키는 `NID_AUT`·`NID_SES` 두 개만 저장한다(E2E 에서 다른 쿠키가 꼭 필요하면 한 이름씩 실측 후 추가).
- 수신기는 `127.0.0.1` 에만 바인딩한다. 터널이나 외부 주소로 노출하지 않는다.
- 이 도구는 **본인 블로그의 본인 글**만 다룬다.
- 확장은 로그인을 대신하지 않는다. 로그인·2차 인증은 사용자가 브라우저에서 직접 한다.

## 개발

```bash
python -m pytest -q                     # 전체 테스트(네트워크·브라우저 없이)
python -m components.editor.build       # src/*.js → bridge.js
python -m components.editor.build --check
node --check components/editor/bridge.js
python -m components --help
```

커밋 전 확인: `bridge.js` 와 `src` 가 같은지(`--check`), 테스트 통과, `nbblog --help` 에 남은 명령만 있는지.
