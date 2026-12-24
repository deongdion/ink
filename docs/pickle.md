# pickle.md — 피클(AI 에이전트)이 이 라이브러리로 글을 쓰는 순서

순수 Python 라이브러리다(CLI 없음). 처음 받은 피클이 추가 질문 없이 **초안까지** 만들고,
사용자 확인 뒤 발행하도록 쓴 짧은 실전 대본이다. API 는 [README.md](../README.md).

전제:

* **발행은 사용자 계정으로 나가는 일이다.** `dryrun=True` → `mode="editor"` → `mode="draft"` →
  `mode="publish"` 순서로 올리고, 실제 발행·예약은 사용자 확인 뒤에 한다.
* 이 도구는 **본인 블로그의 본인 글**만 다룬다.
* 세션 파일·쿠키·페어링 토큰 값은 보고·로그·커밋에 남기지 않는다. 메타만 읽는다.
* 확인되지 않은 선택자·경로는 지어내지 않는다. 화면이 바뀌었으면 `mode="editor"` 로 열어 보고 사용자에게 알린다.

## 0. 한눈에 보는 루프

```
session/me 확인 → 테마 고르기 → 콘텐츠 작성 → fill + preview → dryrun → draft → (확인) → publish
```

| 단계 | 코드 | 통과 기준 |
| --- | --- | --- |
| 1 세션 | `blog.me()` | `loggedin: True`, `blogid` 채워짐 |
| 2 브랜딩 | `themes.loadtheme("theme.yaml")` | `blog.preview(...)` 로 눈으로 확인 |
| 3 작성 | `content` 사전 (아래 3단계) | `fill(...).complete is True` |
| 4 확인 | `blog.post(..., dryrun=True)` | `dialog`·`blocks` 확인 |
| 5 초안 | `blog.post(..., mode="draft")` (또는 `mode="editor"`) | `ok: True` |
| 6 발행 | 사용자 확인 뒤 `mode="publish"` / `mode="schedule"` | `url`·`verified` |

## 1단계 — 세션

```python
from components import Blog, session

blog = Blog()              # 기본 세션 파일 · blogid 는 세션에서 자동 감지
blog.me()                  # {"loggedin": True, "blogid": "myblog", "nickname": "...", "via": "local"}
session.status()           # {"found", "haslogin", "names", "cookies", "expiresat", "path"}
```

세션은 PC의 브라우저 확장이 loopback 수신기(`127.0.0.1:8766`)로 넘긴다(사용자 1회 설정은
[extension/README.md](../extension/README.md)). `SESSIONMISSING`/`SESSIONEXPIRED` 면 브라우저에서
다시 로그인 → 확장 전달 → `blog.me()` 확인. `session.save("NID_AUT=...; NID_SES=...")` 는 복구용 fallback.

## 2단계 — 블로그 아이디와 브랜딩

`blogid` 는 `Blog(blogid="myblog")` 로 명시하거나 세션에서 자동 감지된다(캐시된 아이디는 세션이
바뀌면 무효). 테마는 `themes.Theme.default()`, `themes.loadtheme("classic")`, 또는 YAML:

```python
from components import themes

theme = themes.loadtheme("theme.yaml")   # 없으면 theme.save("theme.yaml") 로 기본값 내보내기
```

`fontfamily`·`bodysize`·`textcolor`·`highlightbg`·`tableheaderbg`·`quotelayout`·`linelayout`
등을 사용자 블로그의 기존 글 톤에 맞춘다. 문서별로 한 값만 바꾸려면 `theme.withvalues(bodysize="fs16")`.

## 3단계 — 콘텐츠 작성

템플릿은 블럭 순서만 정한다(`review`·`info`·`place`·`simple` 또는 커스텀). 글은 사전에 쓴다.
길이·문단 수·이미지 수·태그 수는 **독자와 주제가 요구하는 만큼** 정하고, 아래 원칙에 따라 매 글 조정한다.

```python
content = {
    "title": "난바 환전소 수수료 비교, 공항보다 얼마나 쌀까",
    "texts": [
        "첫 문단은 결론부터. 두 문장 안에 끝낸다.\n다음 두 문장은 줄바꿈으로 끊는다.",
        "다음 문단. 모바일 화면에서 한 덩어리로 보이지 않게 호흡을 나눈다.",
    ],
    "quotes": [{"text": "공항이 싸다? 절반만 맞는 말이에요", "style": "defaultcenter"}],
    "tables": [[["구분", "공항", "시내"], ["수수료", "3%", "1.5%"]]],
    "images": [[{"url": "./p1.jpg"}], [{"url": "./p2.jpg"}]],
    "hook": "난바 환전, 여기만 알면 끝",     # 대표 사진 위 문구
    "cover": 0,
    "hashtags": ["난바환전", "오사카여행"],
}
```

**제목** — 독자가 실제로 검색창에 칠 말과 모바일 목록에서 잘리는 위치를 기준으로 정한다.
핵심 주제를 앞쪽에 자연스럽게 두고, 숫자·기간·개수는 훑어보는 데 도움이 될 때만 쓴다.
같은 키워드 반복·특수문자 구분 도배로 제목을 채우지 않는다.

**문단 — 모바일 가독성**

* 문장 수나 글자 수 목표를 맞추지 말고, 한 문단에 한 가지 생각만 담아 눈이 쉴 곳을 만든다.
* 문단 묶음 사이에는 빈 문단으로 호흡을 주고, 소제목·사진·표 앞뒤는 앞뒤 흐름을 보고 띄운다.
* 소제목은 굵은 텍스트 한 줄보다 `quote(defaultcenter)` + `line(line5)` 같은 조합으로 세운다.
* 도입 구조·소제목 문구·문단 길이는 글마다 바꾼다. 연속 글이 같은 뼈대로 보이지 않게 Q&A형·절차형·비교표형·실수 사례형·체크리스트형을 돌려 쓴다.

**분량** — 주제의 궁금증을 풀고 독자가 직접 확인·판단하는 데 필요한 만큼 쓴다.
짧게 해결되면 짧게, 비교·조건·예외가 많으면 깊게. 분량을 채우려는 반복·군더더기는 넣지 않는다.

**표·사진**

* 수치 비교는 이미지 카드가 아니라 **네이버 네이티브 표**(`table`)로 넣는다. 본문에 마크다운 표(`| a | b |`)를 쓰면 그 자리 뒤에 표 블럭이 자동으로 생긴다.
* 사진은 독자가 이해·확인하는 데 필요한 경우에만 넣는다. 이전 글 사진을 재사용하지 않고 매 글 새로 만든다.
* 썸네일은 실사 배경 + 반투명 딤 + 가운데 흰 굵은 문구 1~2줄. 배지·워터마크·벡터 일러스트는 넣지 않는다.
* 만든 사진은 발행 전에 `sanitize.sanitizepost([...], "out/")` 로 한 번 굽는다 — 생성 이미지의 지문을 지우고 자연 파일명·비율 혼합·카메라 EXIF(GPS 없음)로 바꾼다. 한 글의 사진은 같은 기기·같은 촬영 세션으로 묶는다(첫 장만 1:1 썸네일).

**서식은 글마다 바꾼다**

* `components.content.variation.StyleProfile.random()` 으로 서체·본문 크기·글자색·구분선·링크카드 배치를 글마다 뽑는다. 매 글 같은 조합이면 내용과 무관하게 "같은 틀"이 된다.
* 문서의 모든 id 는 네이버 기본 형식 `SE-<uuid4>` 다(`components.ids.seid`). 순차 번호(`p-d10cp11`)는 쓰지 않는다.

**해시태그** — 실제 사용자가 검색할 법한 표현(자주 쓰는 변형·오타 포함)에서 고른다. 개수를 채우기 위해 넣지 않고 본문 내용과 맞는 것만 남긴다.

**태도** — 가보지 않은 곳을 다녀온 척 쓰지 않는다. 공식 규정·실제 계산 예시·예외 케이스를 넣는다.

```python
from components import Blog, fill, render

result = fill("review", content, theme=theme)
assert result.complete, result.unfilled
render.writepreview(result.document, "preview.html", theme=theme)
```

빈 칸이 남으면 `result.unfilled` 에 이유가 나온다. `preview.html` 을 열어 제목·문단·표·사진·링크 순서를 직접 확인한다.

## 4단계 — 검색 노출·색인과 운영 원칙 (동적 점검)

**색인부터 확인하고 규모를 키운다** — 발행을 늘리기 전에 최근 글이 실제로 검색 색인에 올라오는지 확인한다.
연속으로 빠지는 흐름이 보이면 발행량을 늘리지 말고 원인을 먼저 본다. 이미 검색에서 빠진 옛 글은 본문을 여러 번
수정해도 잘 돌아오지 않는다 — 새 규칙을 적용한 **앞으로의 새 글**로 회복하고, 옛 글 반복 수정에 매달리지 않는다.

**기계적 흔적을 남기지 않는다** — 글마다 구조·문구·서식·문단 배치를 조금씩 다르게 하고, 발행 시각도
정해진 간격으로 찍어내지 않는다. 짧은 기간에 몰아 올리기보다, 검색 신뢰가 쌓이는 속도에 맞춰 간격을 둔다.

**초기·미승인 블로그의 금기** — 검색 신뢰나 수익 프로그램 승인이 자리 잡기 전에는
외부 링크·전화번호·외부 이미지 URL·제목 배경의 숨은 이미지(히든 요소)를 본문에 두지 않는다.
외부 안내는 링크·번호 대신 텍스트로 설명하고, 이미지는 직접 업로드한 것만 쓴다. 공지·홍보 글은 최소한으로 둔다.

**키워드는 '실제 경쟁'으로 고른다** — 고정된 검색량 기준값을 쓰지 말고 키워드마다
최근 공급(최신 글이 상위를 얼마나 차지하는지, 블로그 문서 수가 포화인지)과 수요(사람들이 실제로 찾는지)를
함께 본다. 큰 대표 키워드는 초기에는 포화이기 쉬우므로, 질문형·조건형 세부 키워드부터 공략한다.
다만 1위여도 찾는 사람이 거의 없는 키워드는 피한다 — 최근 실제 유입(검색어·조회)을 보고 조정한다.
순위는 블로그 탭이 아니라 **통합검색 첫 페이지 노출**을 기준으로 확인한다.

**카테고리·소통** — 글이 쌓이는 속도에 맞춰 카테고리를 굵게 묶고, 글 0~1개짜리 빈 분류를 먼저 쪼개지 않는다.
댓글·서로이웃 같은 소통 신호는 꾸준히 챙기되, 조회수 전환점은 결국 검색 노출과 홈판 유입이다.

## 5단계 — 계획 확인과 초안

```python
blog = Blog(viapc=True)        # 집 PC 크롬(한국 IP)으로 발행. 로컬이면 Blog()

# ① 계획만 (브라우저를 열지 않는다)
blog.post("review", content, theme=theme, mode="schedule", schedule="2099-01-02 09:00",
          category="환전·결제", tags=["난바환전", "오사카여행"], visibility="public", dryrun=True)

# ② 편집기까지만 / 임시저장
blog.post("review", content, theme=theme, mode="editor", images=images)
blog.post("review", content, theme=theme, mode="draft", category="환전·결제",
          tags=["난바환전", "오사카여행"], visibility="public", images=images)
```

이미 문서가 있으면 `blog.publish(doc, mode="draft", ...)`. `images` 는 `{문서 사진 src: 실제 경로·URL}`
또는 사진 순서 목록이다.

* `category` 는 **이름이 정확히** 같아야 한다. 헷갈리면 `blog.categories()` 로 `path`·`no` 를 확인하고 `categoryno="27"` 로 준다.
* `visibility`: `public|neighbor|mutual|private`. 못 찾으면 발행하지 않고 멈춘다(`VISIBILITYNOTFOUND`).
* 예약은 지금보다 충분히 뒤(플랫폼이 허용하는 최소 간격 이상)로 잡고, 편집기가 받는 분 단위에 맞춘다(`SCHEDULEINVALID`).
* 사진을 하나라도 못 올리면 발행하지 않는다(`IMAGEMISSING`; `allowmissingimages=True` 로만 푼다).
* 연달아 발행하면 플랫폼이 튕길 수 있으니 `dwellseconds` 로 간격을 둔다 — 실제로 막히면 간격을 늘린다.

## 6단계 — 발행 (사용자 확인 뒤)

```python
result = blog.post("review", content, theme=theme, mode="publish", category="환전·결제",
                   tags=["난바환전", "오사카여행"], visibility="public", images=images)
result["ok"], result["url"], result["verified"], result["publishedTags"], result["tagsMissed"], result["warnings"]
```

- 태그는 팝업 칩이 아니라 글에 붙은 값(RSS)으로 다시 확인한다.
- 발행 단추를 누르기 전에 멈추면 `PUBLISHBLOCKED` — 아무것도 발행되지 않았으니 원인을 고쳐 다시 걸어도 안전하다.

## 자주 막히는 곳

| 예외 `code` | 원인 / 대처 |
| --- | --- |
| `SESSIONMISSING` / `SESSIONEXPIRED` | 브라우저에서 다시 로그인 → 확장이 전달 → `blog.me()` 확인 |
| `BLOGIDMISSING` | `Blog(blogid="myblog")` 로 직접 주거나 세션을 다시 전달 |
| `PLAYWRIGHTMISSING` | `pip install -e ".[publish]"` · `playwright install chromium` |
| `CATEGORYNOTFOUND` | `blog.categories()` 의 `path` 와 철자 비교, 또는 `categoryno=` |
| `VISIBILITYNOTFOUND` | `public|neighbor|mutual|private` 중 하나 |
| `SCHEDULEINVALID` | 지금보다 충분히 뒤, `YYYY-MM-DD HH:MM` |
| `IMAGEMISSING` / `IMAGEUPLOADFAILED` | 경로 확인 후 `mode="editor"` 로 화면을 보며 재시도 |
| `PCAGENTUNREACHABLE` / `PCJOBFAILED` | `PC_AGENT_TOKEN`·`pcurl`·PC 에이전트 상태 확인 |
| `RECEIVERAUTHFAILED` / `RECEIVERBADPAYLOAD` | 확장 토큰이 수신기 토큰 파일과 같은지, `session.pair(rotate=True)` 후 옵션에 다시 붙여넣기 |
| 선택자가 안 맞음 | 네이버가 화면을 바꿈 — 발행은 누르기 전에 멈춘다. 화면을 보고 사용자에게 알린다 |

## 안전 수칙 (에이전트가 지킬 선)

1. **발행·예약은 되돌리기 어렵다.** 사용자 확인 없이 하지 않는다.
2. 처음 쓰는 계정은 `dryrun` → `editor` → `draft` → `publish` 순서. 한 번에 여러 편을 몰아 올리지 않는다.
3. 세션 파일·쿠키·페어링 토큰 값을 보고·로그·커밋에 남기지 않는다.
4. 수신기는 `127.0.0.1` 에만 바인딩한다. 터널·외부 주소로 노출하지 않는다.
5. 확장에 자동 로그인·캡차/봇탐지 우회·UA/`navigator.webdriver` 조작·쿠키 쓰기를 넣지 않는다.
