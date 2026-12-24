# PICKLE.md — 피클(AI 에이전트)이 이 저장소로 글을 쓰는 순서

처음 받은 피클이 추가 질문 없이 **초안까지** 만들고, 사용자 확인 뒤 발행하도록 쓴 실전 대본이다.
명령은 모두 `nbblog`(설치 전에는 `python -m components`), 출력은 JSON 한 덩어리다.
`ok: false` 면 `code` 를 읽고 멈춘다 — 같은 실패를 반복하지 않는다.

전제:

* **발행은 사용자 계정으로 나가는 일이다.** 처음에는 `--dry-run` → `--mode editor` → `--mode draft` →
  `--mode publish` 순서로 올리고, 실제 발행(`publish`·`schedule`)은 사용자 확인 뒤에 한다.
* 이 도구는 **본인 블로그의 본인 글**만 다룬다.
* 세션 파일·쿠키·페어링 토큰 값은 보고·로그·커밋에 남기지 않는다. `session status` 의 메타만 읽는다.
* 확인되지 않은 선택자·경로는 지어내지 않는다. 화면이 바뀌었으면 `--mode editor` 로 열어 보고 사용자에게 알린다.

## 0. 한눈에 보는 루프

```
세션 상태 → 브랜딩(theme.yaml) → 콘텐츠 작성 → fill+preview → post --dry-run → draft → (확인) → publish
```

| 단계 | 명령 | 통과 기준 |
| --- | --- | --- |
| 1 세션 | `nbblog session status --via pc` | `hasLogin: true` · `checked.loggedIn: true` |
| 2 브랜딩 | `nbblog theme export` → `theme.yaml` 수정 | `--preview` 로 눈으로 확인 |
| 3 작성 | `content.yaml` (아래 3단계) | `fill` 의 `complete: true` |
| 4 확인 | `nbblog post … --dry-run` | `dialog`·`blocks` 확인 |
| 5 초안 | `nbblog post … --via-pc --mode draft` (또는 `--mode editor`) | `ok: true` |
| 6 발행 | 사용자 확인 뒤 `--mode publish` / `--mode schedule` | `url`·`verified` |

## 1단계 — 설치와 세션

```bash
nbblog --version
nbblog blocks | head -c 300            # JSON 이 나오면 설치 끝
```

**세션은 PC의 브라우저 확장이 loopback 수신기로 넘긴다.** 한 번만 설정하면 된다(사용자 일):

```bash
nbblog session pair                    # 토큰 파일 생성(원문은 파일에만)
nbblog session serve                   # 127.0.0.1:8766 수신기
```

브라우저 확장 관리 → 개발자 모드 → `extension/` 폴더 압축해제 로드 → 옵션에 토큰 파일 내용 붙여넣기.
브라우저에서 네이버에 평소처럼 로그인하면 쿠키가 바뀔 때 자동 전달된다.

```bash
nbblog session status --via pc         # {found, hasLogin, names, expiresAt, checked:{loggedIn, blogId}}
nbblog session status --check          # 로컬 파일이 있을 때 HTTP 로 확인
```

로그인은 사람이 브라우저에서 직접 한다. 자동 로그인·캡차 우회·쿠키 쓰기는 없다.

## 2단계 — 블로그 아이디와 브랜딩

```bash
export NB_BLOG_ID=myblog               # blog.naver.com/<아이디> — 기본값은 없다
nbblog theme list
nbblog theme export default --out theme.yaml
```

`theme.yaml` 에서 `font_family`·`body_size`·`text_color`·`highlight_bg`·`table_header_bg`·
`quote_layout`·`line_layout` 등을 사용자 블로그 톤에 맞춘다. CLI 한두 값만 바꿀 때는
`--theme-override body_size=fs16`. 확인은 `--preview` 로 한다.

## 3단계 — 콘텐츠 작성

템플릿은 블럭 순서만 정한다(`review`·`info`·`place`·`simple` 또는 커스텀). 글은 `content.yaml` 에 쓴다.

```yaml
title: "난바 환전소 수수료 비교, 공항보다 얼마나 쌀까"   # 12~50자, 키워드 포함, 낚시성 금지
texts:
  - "첫 문단은 결론부터. 두 문장 안에 끝낸다."
  - "다음 문단. 1~2문장마다 줄바꿈(\\n)으로 끊는다."
quotes: [{text: "공항이 싸다? 절반만 맞는 말이에요", style: default_center}]
tables: [[["구분", "공항", "시내"], ["수수료", "3%", "1.5%"]]]
images: [[{url: "./p1.jpg"}], [{url: "./p2.jpg"}], [{url: "./p3.jpg"}]]
hook: "난바 환전, 여기만 알면 끝"     # 대표 사진 위 문구
cover: 0
hashtags: ["난바환전", "오사카여행", "엔화환전"]
```

**가독성 (모바일에서 한 덩어리로 보이지 않게)**

* 모든 본문 문단은 **1~2문장(80~120자)마다 `\n` 으로 끊는다.** 한 문단에 3문장 이상 붙이지 않는다.
* 문단 묶음 사이에 **빈 문단 1개**, 소제목·사진·표 앞뒤에는 **빈 문단 2개**.
* 소제목은 굵은 텍스트 한 줄이 아니라 **`quote(default_center)` + `line(line5)`** 조합으로 만든다.
* 첫 소제목 문구를 글마다 같은 문장으로 복붙하지 않는다. 도입 구조도 Q&A형·절차형·비교표형·실수 사례형·체크리스트형으로 돌려 쓴다.

**표·사진**

* 수치 비교는 이미지 카드가 아니라 **네이버 네이티브 표**(`table`)로 넣는다. 본문에 마크다운 표(`| a | b |`)를 쓰면 그 자리 뒤에 표 블럭이 자동으로 생긴다.
* 사진은 대표 썸네일 1장 외에 **독자 이해를 돕는 경우에만 필요한 만큼**(0장도 가능) 넣는다. 글마다 새로 만들고, 글 사이에 같은 사진을 재사용하지 않는다.
* 썸네일은 **실사 배경 + 반투명 딤 + 가운데 흰 굵은 문구 1~2줄**. 배지·워터마크·벡터 일러스트는 넣지 않는다.
* 만든 사진은 발행 전에 `nbblog sanitize` 로 한 번 굽는다 — 생성 이미지의 지문을 지우고 자연 파일명·비율 혼합·카메라 EXIF(GPS 없음)로 바꾼다. 한 글의 사진은 같은 기기·같은 촬영 세션으로 묶는다(첫 장만 1:1 썸네일).

**서식은 글마다 바꾼다**

* `components.content.variation.StyleProfile.random()` 으로 서체·본문 크기·글자색·구분선·링크카드 배치를 글마다 뽑는다. 매 글 같은 조합이면 내용과 무관하게 "같은 틀"이 된다.
* 문서의 모든 id 는 네이버 기본 형식 `SE-<uuid4>` 다(`components.ids.se_id`). 순차 번호(`p-d10cp11`)는 쓰지 않는다.

**분량·태도**

* 분량은 **주제의 궁금증을 해결하는 데 필요한 만큼 자율**(500자로 해결되면 500자, 깊이가 필요하면 길게).
* 가보지 않은 곳을 다녀온 척 쓰지 않는다. 공식 규정·실제 계산 예시·예외 케이스를 넣는다.
* 해시태그는 실제 쓰일 롱테일 6~8개. 조어를 만들지 않는다.

```bash
nbblog fill --template review --content content.yaml --theme theme.yaml \
  --out doc.json --preview preview.html
```

빈 칸이 남으면 `unfilled` 에 이유가 나온다(`--strict` 면 exit 2, `CONTENT_INVALID`).
`--preview` HTML 을 열어 제목·문단·표·사진·링크 순서를 직접 확인한다.

## 4단계 — 계획 확인과 초안

`nbblog post` 는 생성+발행을 한 번에 한다. 발행 대상이 집 PC 크롬이면 `--via-pc`.

```bash
# ① 계획만 (브라우저를 열지 않는다)
nbblog post --template review --content content.yaml --theme theme.yaml \
  --mode schedule --at "2099-01-02 09:00" \
  --category "환전·결제" --tags "난바환전,오사카여행" --visibility public --dry-run

# ② 편집기까지만 / 임시저장 (집 PC 크롬)
nbblog post --template review --content content.yaml --theme theme.yaml \
  --via-pc --mode editor --images images.json
nbblog post --template review --content content.yaml --theme theme.yaml \
  --via-pc --mode draft --category "환전·결제" --tags "난바환전,오사카여행" --visibility public --images images.json
```

이미 `doc.json` 이 있으면 `nbblog pc --document doc.json --mode draft …` 또는 `nbblog publish …`.
`images.json` 은 `{문서 사진 src: 실제 파일 경로 또는 URL}` 또는 사진 순서 목록이다.

* `--category` 는 **이름이 정확히** 같아야 한다. 헷갈리면 `nbblog categories --blog-id myblog` 로
  `path`·`no` 를 확인하고 `--category-no 27` 처럼 번호로 준다.
* `--visibility`: `public|neighbor|mutual|private`. 못 찾으면 발행하지 않고 멈춘다(`VISIBILITY_NOT_FOUND`).
* 예약은 **5분 뒤 이후**만, 편집기는 분을 10분 단위로만 고른다(`SCHEDULE_INVALID`).
* 사진을 하나라도 못 올리면 발행하지 않는다(`IMAGE_MISSING`; `--allow-missing-images` 로만 푼다).
* 연달아 발행하면 네이버가 튕긴다 — `--dwell 30` 이상으로 간격을 둔다.

## 5단계 — 발행 (사용자 확인 뒤)

```bash
nbblog post … --via-pc --mode publish --category "환전·결제" --tags "…" --visibility public --images images.json
nbblog post … --via-pc --mode schedule --at "2099-01-02 09:00" …
```

- 결과의 `url`·`verified`·`publishedTags`·`tagsMissed`·`warnings` 를 읽는다. 태그는 팝업 칩이 아니라 글에 붙은 값(RSS)으로 다시 확인한다.
- 발행 단추를 누르기 전에 멈추면 exit 3(`PUBLISH_BLOCKED`) — 아무것도 발행되지 않았으니 원인을 고쳐 다시 걸어도 안전하다.

## 자주 막히는 곳

| 증상 | 원인 / 대처 |
| --- | --- |
| `BLOG_ID_MISSING` (exit 2) | `export NB_BLOG_ID=myblog` 또는 `--blog-id` |
| `SESSION_MISSING` / `SESSION_EXPIRED` | 브라우저에서 다시 로그인 → 확장이 전달 → `session status --via pc` 확인 |
| `PLAYWRIGHT_MISSING` | `pip install -e ".[publish]"` · `playwright install chromium` |
| `CATEGORY_NOT_FOUND` | `nbblog categories` 의 `path` 와 철자 비교, 또는 `--category-no` |
| `VISIBILITY_NOT_FOUND` | `public|neighbor|mutual|private` 중 하나 |
| `SCHEDULE_INVALID` | 5분 뒤 이후, `YYYY-MM-DD HH:MM` |
| `IMAGE_MISSING` / `IMAGE_UPLOAD_FAILED` | 경로 확인 후 `--mode editor` 로 화면을 보며 재시도 |
| `PC_AGENT_UNREACHABLE` / `PC_JOB_FAILED` | `PC_AGENT_TOKEN`·PC 에이전트 상태 확인 |
| `RECEIVER_AUTH_FAILED` / `RECEIVER_BAD_PAYLOAD` | 확장 토큰이 수신기 토큰 파일과 같은지, `session pair --rotate` 후 옵션에 다시 붙여넣기 |
| 선택자가 안 맞음 | 네이버가 화면을 바꿈 — 발행은 누르기 전에 멈춘다. 화면을 보고 사용자에게 알린다 |

## 안전 수칙 (에이전트가 지킬 선)

1. **발행·예약은 되돌리기 어렵다.** 사용자 확인 없이 하지 않는다.
2. 처음 쓰는 계정은 `--dry-run` → `editor` → `draft` → `publish` 순서. 한 번에 여러 편을 몰아 올리지 않는다.
3. 세션 파일·쿠키·페어링 토큰 값을 보고·로그·커밋에 남기지 않는다.
4. 수신기는 `127.0.0.1` 에만 바인딩한다. 터널·외부 주소로 노출하지 않는다.
5. 확장에 자동 로그인·캡차/봇탐지 우회·UA/`navigator.webdriver` 조작·쿠키 쓰기를 넣지 않는다.
