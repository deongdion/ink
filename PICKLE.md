# PICKLE.md — 피클(AI 에이전트)이 이 라이브러리로 글을 쓰는 순서

순수 Python 라이브러리다(CLI 없음). 처음 받은 피클이 추가 질문 없이 **초안까지** 만들고,
사용자 확인 뒤 발행하도록 쓴 짧은 실전 대본이다. API 는 [README.md](README.md).

전제:

* **발행은 사용자 계정으로 나가는 일이다.** `dry_run=True` → `mode="editor"` → `mode="draft"` →
  `mode="publish"` 순서로 올리고, 실제 발행·예약은 사용자 확인 뒤에 한다.
* 이 도구는 **본인 블로그의 본인 글**만 다룬다.
* 세션 파일·쿠키·페어링 토큰 값은 보고·로그·커밋에 남기지 않는다. 메타만 읽는다.
* 확인되지 않은 선택자·경로는 지어내지 않는다. 화면이 바뀌었으면 `mode="editor"` 로 열어 보고 사용자에게 알린다.

## 0. 한눈에 보는 루프

```
session/me 확인 → 테마 고르기 → 콘텐츠 작성 → fill + preview → dry_run → draft → (확인) → publish
```

| 단계 | 코드 | 통과 기준 |
| --- | --- | --- |
| 1 세션 | `blog.me()` | `logged_in: True`, `blog_id` 채워짐 |
| 2 브랜딩 | `themes.load_theme("theme.yaml")` | `blog.preview(...)` 로 눈으로 확인 |
| 3 작성 | `content` 사전 (아래 3단계) | `fill(...).complete is True` |
| 4 확인 | `blog.post(..., dry_run=True)` | `dialog`·`blocks` 확인 |
| 5 초안 | `blog.post(..., mode="draft")` (또는 `mode="editor"`) | `ok: True` |
| 6 발행 | 사용자 확인 뒤 `mode="publish"` / `mode="schedule"` | `url`·`verified` |

## 1단계 — 세션

```python
from components import Blog, session

blog = Blog()              # 기본 세션 파일 · blog_id 세션에서 자동 감지
blog.me()                  # {"logged_in": True, "blog_id": "myblog", "nick_name": "...", "via": "local"}
session.status()           # {"found", "has_login", "names", "cookies", "expires_at", "path"}
```

세션은 PC의 브라우저 확장이 loopback 수신기(`127.0.0.1:8766`)로 넘긴다(사용자 1회 설정은
[extension/README.md](extension/README.md)). `SESSION_MISSING`/`SESSION_EXPIRED` 면 브라우저에서
다시 로그인 → 확장 전달 → `blog.me()` 확인. `session.save("NID_AUT=...; NID_SES=...")` 는 복구용 fallback.

## 2단계 — 블로그 아이디와 브랜딩

`blog_id` 는 `Blog(blog_id="myblog")` 로 명시하거나 세션에서 자동 감지된다(캐시된 아이디는 세션이
바뀌면 무효). 테마는 `themes.Theme.default()`, `themes.load_theme("classic")`, 또는 YAML:

```python
from components import themes

theme = themes.load_theme("theme.yaml")   # 없으면 theme.save("theme.yaml") 로 기본값 내보내기
```

`font_family`·`body_size`·`text_color`·`highlight_bg`·`table_header_bg`·`quote_layout`·`line_layout`
등을 사용자 블로그 톤에 맞춘다. 문서별로 한 값만 바꾸려면 `theme.with_values(body_size="fs16")`.

## 3단계 — 콘텐츠 작성

템플릿은 블럭 순서만 정한다(`review`·`info`·`place`·`simple` 또는 커스텀). 글은 사전에 쓴다.

```python
content = {
    "title": "난바 환전소 수수료 비교, 공항보다 얼마나 쌀까",   # 12~50자, 키워드 포함, 낚시성 금지
    "texts": [
        "첫 문단은 결론부터. 두 문장 안에 끝낸다.\n다음 두 문장은 줄바꿈으로 끊는다.",
        "다음 문단. 1~2문장마다 줄바꿈(\\n)으로 끊는다.",
    ],
    "quotes": [{"text": "공항이 싸다? 절반만 맞는 말이에요", "style": "default_center"}],
    "tables": [[["구분", "공항", "시내"], ["수수료", "3%", "1.5%"]]],
    "images": [[{"url": "./p1.jpg"}], [{"url": "./p2.jpg"}]],
    "hook": "난바 환전, 여기만 알면 끝",     # 대표 사진 위 문구
    "cover": 0,
    "hashtags": ["난바환전", "오사카여행", "엔화환전"],
}
```

**가독성 (모바일에서 한 덩어리로 보이지 않게)**

* 모든 본문 문단은 **1~2문장(80~120자)마다 `\n` 으로 끊는다.** 한 문단에 3문장 이상 붙이지 않는다.
* 문단 묶음 사이에 **빈 문단 1개**, 소제목·사진·표 앞뒤에는 **빈 문단 2개**.
* 소제목은 굵은 텍스트 한 줄이 아니라 **`quote(default_center)` + `line(line5)`** 조합으로 만든다.
* 첫 소제목 문구를 글마다 복붙하지 않는다. 도입 구조도 Q&A형·절차형·비교표형·실수 사례형·체크리스트형으로 돌려 쓴다.

**표·사진**

* 수치 비교는 이미지 카드가 아니라 **네이버 네이티브 표**(`table`)로 넣는다. 본문에 마크다운 표(`| a | b |`)를 쓰면 그 자리 뒤에 표 블럭이 자동으로 생긴다.
* 사진은 대표 썸네일 1장 외에 **독자 이해를 돕는 경우에만 필요한 만큼**(0장도 가능) 넣는다. 글마다 새로 만들고, 글 사이에 같은 사진을 재사용하지 않는다.
* 썸네일은 **실사 배경 + 반투명 딤 + 가운데 흰 굵은 문구 1~2줄**. 배지·워터마크·벡터 일러스트는 넣지 않는다.
* 만든 사진은 발행 전에 `sanitize.sanitize_post([...], "out/")` 로 한 번 굽는다 — 생성 이미지의 지문을 지우고 자연 파일명·비율 혼합·카메라 EXIF(GPS 없음)로 바꾼다. 한 글의 사진은 같은 기기·같은 촬영 세션으로 묶는다(첫 장만 1:1 썸네일).

**서식은 글마다 바꾼다**

* `components.content.variation.StyleProfile.random()` 으로 서체·본문 크기·글자색·구분선·링크카드 배치를 글마다 뽑는다. 매 글 같은 조합이면 내용과 무관하게 "같은 틀"이 된다.
* 문서의 모든 id 는 네이버 기본 형식 `SE-<uuid4>` 다(`components.ids.se_id`). 순차 번호(`p-d10cp11`)는 쓰지 않는다.

**분량·태도**

* 분량은 **주제의 궁금증을 해결하는 데 필요한 만큼 자율**(500자로 해결되면 500자, 깊이가 필요하면 길게).
* 가보지 않은 곳을 다녀온 척 쓰지 않는다. 공식 규정·실제 계산 예시·예외 케이스를 넣는다.
* 해시태그는 실제 쓰일 롱테일 6~8개. 조어를 만들지 않는다.

```python
from components import Blog, fill, render

result = fill("review", content, theme=theme)
assert result.complete, result.unfilled
render.write_preview(result.document, "preview.html", theme=theme)
```

빈 칸이 남으면 `result.unfilled` 에 이유가 나온다. `preview.html` 을 열어 제목·문단·표·사진·링크 순서를 직접 확인한다.

## 4단계 — 계획 확인과 초안

```python
blog = Blog(via_pc=True)        # 집 PC 크롬(한국 IP)으로 발행. 로컬이면 Blog()

# ① 계획만 (브라우저를 열지 않는다)
blog.post("review", content, theme=theme, mode="schedule", schedule="2099-01-02 09:00",
          category="환전·결제", tags=["난바환전", "오사카여행"], visibility="public", dry_run=True)

# ② 편집기까지만 / 임시저장
blog.post("review", content, theme=theme, mode="editor", images=images)
blog.post("review", content, theme=theme, mode="draft", category="환전·결제",
          tags=["난바환전", "오사카여행"], visibility="public", images=images)
```

이미 문서가 있으면 `blog.publish(doc, mode="draft", ...)`. `images` 는 `{문서 사진 src: 실제 경로·URL}`
또는 사진 순서 목록이다.

* `category` 는 **이름이 정확히** 같아야 한다. 헷갈리면 `blog.categories()` 로 `path`·`no` 를 확인하고 `category_no="27"` 로 준다.
* `visibility`: `public|neighbor|mutual|private`. 못 찾으면 발행하지 않고 멈춘다(`VISIBILITY_NOT_FOUND`).
* 예약은 **5분 뒤 이후**만, 편집기는 분을 10분 단위로만 고른다(`SCHEDULE_INVALID`).
* 사진을 하나라도 못 올리면 발행하지 않는다(`IMAGE_MISSING`; `allow_missing_images=True` 로만 푼다).
* 연달아 발행하면 네이버가 튕긴다 — `dwell_seconds=30` 이상으로 간격을 둔다.

## 5단계 — 발행 (사용자 확인 뒤)

```python
result = blog.post("review", content, theme=theme, mode="publish", category="환전·결제",
                   tags=["난바환전", "오사카여행"], visibility="public", images=images)
result["ok"], result["url"], result["verified"], result["publishedTags"], result["tagsMissed"], result["warnings"]
```

- 태그는 팝업 칩이 아니라 글에 붙은 값(RSS)으로 다시 확인한다.
- 발행 단추를 누르기 전에 멈추면 `PUBLISH_BLOCKED` — 아무것도 발행되지 않았으니 원인을 고쳐 다시 걸어도 안전하다.

## 자주 막히는 곳

| 예외 `code` | 원인 / 대처 |
| --- | --- |
| `SESSION_MISSING` / `SESSION_EXPIRED` | 브라우저에서 다시 로그인 → 확장이 전달 → `blog.me()` 확인 |
| `BLOG_ID_MISSING` | `Blog(blog_id="myblog")` 로 직접 주거나 세션을 다시 전달 |
| `PLAYWRIGHT_MISSING` | `pip install -e ".[publish]"` · `playwright install chromium` |
| `CATEGORY_NOT_FOUND` | `blog.categories()` 의 `path` 와 철자 비교, 또는 `category_no=` |
| `VISIBILITY_NOT_FOUND` | `public|neighbor|mutual|private` 중 하나 |
| `SCHEDULE_INVALID` | 5분 뒤 이후, `YYYY-MM-DD HH:MM` |
| `IMAGE_MISSING` / `IMAGE_UPLOAD_FAILED` | 경로 확인 후 `mode="editor"` 로 화면을 보며 재시도 |
| `PC_AGENT_UNREACHABLE` / `PC_JOB_FAILED` | `PC_AGENT_TOKEN`·`pc_url`·PC 에이전트 상태 확인 |
| `RECEIVER_AUTH_FAILED` / `RECEIVER_BAD_PAYLOAD` | 확장 토큰이 수신기 토큰 파일과 같은지, `session.pair(rotate=True)` 후 옵션에 다시 붙여넣기 |
| 선택자가 안 맞음 | 네이버가 화면을 바꿈 — 발행은 누르기 전에 멈춘다. 화면을 보고 사용자에게 알린다 |

## 안전 수칙 (에이전트가 지킬 선)

1. **발행·예약은 되돌리기 어렵다.** 사용자 확인 없이 하지 않는다.
2. 처음 쓰는 계정은 `dry_run` → `editor` → `draft` → `publish` 순서. 한 번에 여러 편을 몰아 올리지 않는다.
3. 세션 파일·쿠키·페어링 토큰 값을 보고·로그·커밋에 남기지 않는다.
4. 수신기는 `127.0.0.1` 에만 바인딩한다. 터널·외부 주소로 노출하지 않는다.
5. 확장에 자동 로그인·캡차/봇탐지 우회·UA/`navigator.webdriver` 조작·쿠키 쓰기를 넣지 않는다.
