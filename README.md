# nbcomponents

네이버 블로그 **스마트에디터 ONE** 글을 코드로 만든다 — 블럭 컴포넌트 → 템플릿 → 채우기 → 미리보기 → 발행 → 성과 조회까지.

> **사용자 PC도, 크롬 확장도 필요 없다.**
> 이 도구는 피클의 리눅스 샌드박스/서버에서 **단독으로** 돈다. 발행은 Playwright 가
> 네이버 글쓰기 화면을 직접 열어 조작하고, 로그인은 `storage_state.json`(쿠키)만 있으면
> 된다. `chrome.*` API 나 사용자 컴퓨터의 로컬 데몬에 기대는 코드는 한 줄도 없다.

## 피클(AI 에이전트)에 바로 넣어 쓰는 법

이 저장소는 **다른 사람의 피클이 받자마자** 쓰도록 만들었다. 개인 아이디·블로그
스타일은 코드에 박혀 있지 않으니, 아래 다섯 단계만 채우면 첫 글까지 간다.
**에이전트용 전문 대본은 [`PICKLE.md`](PICKLE.md)** 에 있고(브랜딩 맞추기·발행 전
검수 기준·실패했을 때의 대처 포함), 이 절은 그 요약이다.

```bash
# 1) 설치 — 핵심 + 발행(Playwright)
pip install -e ".[publish]"
playwright install chromium

# 2) 내 블로그 아이디를 한 번만 정한다 — 아래 명령들이 이 값을 쓴다 (또는 --blog-id)
export NB_BLOG_ID=myblog            # ← 본인 아이디로

# 3) 로그인 세션 — 브라우저 쿠키를 storage_state.json 으로
nbblog session import --cookie "NID_AUT=…; NID_SES=…" --out storage_state.json
nbblog session check --storage-state storage_state.json

# 4) 내 브랜딩 — 이미 쓰는 내 글의 폰트·색을 theme.yaml 로 옮긴다 (PICKLE.md 3단계)
nbblog theme export default --out theme.yaml     # 값만 바꾸면 그 사람의 모양

# 5) 키워드 → 작성 → 검수 → 발행 → 성과
nbblog keyword "겨울 일본 여행 준비물" --verify
nbblog fill --template review --content content.yaml --theme theme.yaml \
             --out doc.json --preview preview.html
nbblog audit --content content.yaml --keyword "겨울 일본 여행 준비물"   # 90점 넘어야 발행
nbblog publish --document doc.json --mode draft --storage-state storage_state.json
nbblog stats --days 7 --storage-state storage_state.json
```

* 처음 발행은 `--dry-run`(계획만) → `--mode draft`(임시저장) → `--mode publish` 순서로.
* 모든 명령은 JSON 한 덩어리를 낸다 — `ok: false` 면 `error` 를 읽고 멈춘다.
* `audit` 이 90점 아래면 발행하지 않는다(exit 3). 점수 기준은 `components/audit.py`.
* 브랜딩은 **각자 알아서** — `Theme.default()` 는 특정 블로그가 아니라 스마트에디터 ONE 의
  무난한 기본값이고, 폰트·제목/소제목/본문 크기·색·형광펜·강조·표 색·인용구/구분선 모양을
  `theme.yaml` 한 장으로 바꾼다(6장).

## 목차

| | | |
| --- | --- | --- |
| [1. 설치](#1-설치) | [2. 5분 예제](#2-5분-예제) | [3. CLI](#3-cli) |
| [4. 블럭](#4-블럭) | [5. 템플릿](#5-템플릿) | [6. 테마·브랜딩](#6-테마--내-브랜딩으로-바꾸기) |
| [7. 커스텀 블럭](#7-커스텀-블럭) | [8. 발행](#8-발행--playwright-pc확장-불필요) | [9. 브릿지](#9-브릿지--browser_evaluate-보조-수단) |
| [10. 성과](#10-블로그-성과--크리에이터-어드바이저) | [11. 애드포스트](#11-애드포스트--예상-수익노출클릭) | [12. 카테고리](#12-카테고리--글을-넣을-자리) |
| [13. 검색·글 분석](#13-검색과-글-분석--남의-글에서-뼈대를-뽑는다) | [14. 서로이웃](#14-서로이웃--nbblog-neighbors) | [15. MCP](#15-mcp) |
| [16. Python 모듈](#16-python-모듈로-쓰기) | [17. 보안과 주의](#17-보안과-주의) | [18. 개발](#18-개발) |
| [19. 참고](#19-참고) | [PICKLE.md](PICKLE.md) | |

```
블럭(blocks) → 템플릿(templates) → 채우기(fill) → 문서(SE JSON)
                                                   ├→ 미리보기(preview.html)
                                                   ├→ 발행(payload → Playwright)
                                                   └→ 브릿지(browser_evaluate, 보조)
성과: 크리에이터 어드바이저(stats) · 애드포스트(adpost)
탐색: 카테고리(categories) · 블로그 검색·글 분석(search / analyze)
점검: 발행 전 품질 진단(audit) · 키워드 확장·검증(keyword --verify)
이웃: 서로이웃 목록·신청·이웃 새 글(neighbors)
```

---

## 1. 설치

Python 3.12 이상.

```bash
pip install -e .                 # 핵심(블럭·템플릿·채우기·미리보기)
pip install -e ".[publish]"      # 발행·통계·애드포스트까지 (Playwright)
playwright install chromium      # 발행용 브라우저 한 번 받기
pip install -e ".[mcp]"          # MCP 서버까지
pip install -e ".[images]"       # 더미 사진(5조각 콜라주) 생성
```

설치하면 `nbblog` 명령이 생긴다. PATH 에 없으면 `python -m components` 로 똑같이 쓴다.

```bash
nbblog --version
nbblog blocks
```

---

## 2. 5분 예제

```bash
nbblog example --out my-post           # content.yaml · theme.yaml · template.yaml · blocks.yaml
nbblog fill --template my-post/template.yaml \
             --content my-post/content.yaml \
             --out my-post/doc.json \
             --preview my-post/preview.html
```

`preview.html` 을 열면 발행될 글의 모양이 보인다. 이어서:

```bash
nbblog payload --document my-post/doc.json --out my-post/payload.json
nbblog bridge-js --document my-post/doc.json --out my-post/bridge
```

`payload.json` 은 네이버 편집기가 발행에 실제로 보내는 모양이고, `bridge/` 는
브라우저에서 바로 실행할 JS 묶음이다(7장).

---

## 3. CLI

모든 명령은 표준출력에 JSON 한 덩어리를 낸다 — `ok` 가 `false` 면 `error` 가 있다.
피클의 `shell` 에서 그대로 파싱해 쓰면 된다.

| 명령 | 하는 일 |
| --- | --- |
| `blocks [--show NAME] [--registry FILE]` | 기본 블럭 + 내장/커스텀 프리셋 목록 |
| `template list` / `show NAME` / `validate NAME…` | 템플릿 보기·검사 |
| `template build NAME --out doc.json [--image-slots N]` | 빈 문서(슬롯 지도 포함) 만들기 |
| `template save FILE --out PATH` | 템플릿 저장(사용자 폴더 또는 지정 경로) |
| `template path` | 사용자 템플릿 폴더 경로 |
| `fill --template … --content … --out …` | 템플릿 + 콘텐츠 → 완성 문서 |
| `preview --document doc.json --out preview.html` | 브라우저 미리보기 |
| `payload --document doc.json [--uploads …] [--signs …]` | 발행 폼 문서 만들기 |
| `bridge-js --document doc.json --out DIR` | `browser_evaluate` 용 JS 묶음 |
| `publish --document … --blog-id … --mode …` | Playwright 로 발행 |
| `pc --check` / `pc --login` / `pc --document … --mode …` | 집 PC(진짜 크롬·한국 IP)로 확인·로그인·발행 |
| `sanitize --in 사진… --out DIR [--kind body\|thumb] [--report 파일]` | 사진 지문·규격·메타 후처리 |
| `stats [--interval day/week/month] …` | 크리에이터 어드바이저 성과 |
| `adpost [--start …] [--end …]` | 애드포스트 수익·노출·클릭 |
| `categories --blog-id ID` | 블로그 카테고리(부모·글 수·트리) |
| `search "검색어" [--count N] [--analyze N]` | 블로그 글 검색(필요하면 상위 글 분석까지) |
| `analyze URL…` / `analyze --keyword "검색어" --limit N` | 글 구조·디자인·템플릿 슬롯 분석 |
| `audit --content 글.yaml [--keyword "검색어"]` | 발행 전 품질·SEO 자가진단(로컬, 실패 시 exit 3) |
| `keyword "씨앗" [--with-word "방법,후기"]` | 네이버·구글 자동완성으로 키워드 확장 |
| `keyword "키워드" --verify` | 문서 수·상위 글 품질·(키가 있으면) 검색량 → 황금키워드 점수·등급 |
| `neighbors list --all` | 내 이웃·서로이웃 목록 |
| `neighbors groups` | 이웃 그룹 |
| `neighbors requests --blog-id ID` | 받은 서로이웃 신청(수락 대기) |
| `neighbors posts [--rss] [--blogs a,b]` | 이웃 새 글(섹션 ajax 또는 RSS) |
| `neighbors add/accept/reject ID… [--dry-run]` | 서로이웃 신청·수락·거절(한도·중복·대기 가드) |
| `session import/info/check` | 로그인 세션(쿠키) 관리 |
| `login --headed` | 브라우저로 로그인하고 세션 저장 |
| `theme list/show/export` | 테마 프리셋 보기·내보내기 |
| `example --out DIR` | 예시 파일 묶음 |
| `mcp` | MCP 서버(stdio) |

공통 옵션: `--theme default|classic|파일`, `--theme-override key=value`,
`--registry 커스텀블럭.yaml`(여러 번), `--out`.

환경변수: `NB_BLOG_ID`(내 블로그 아이디 — `--blog-id` 를 매번 안 써도 된다),
`NB_TEMPLATES_DIR`(사용자 템플릿 폴더), `NB_STORAGE_STATE`(세션 파일),
`NB_NEIGHBORS_DAILY_LIMIT`·`NB_NEIGHBORS_STATE`(서로이웃 한도·활동 기록),
`NB_CA_*`(크리에이터 어드바이저 경로 덮어쓰기), `NAVER_AD_API_KEY`·`NAVER_AD_SECRET_KEY`·
`NAVER_AD_CUSTOMER_ID`(키워드 검색량), `PC_AGENT_TOKEN`(집 PC 에이전트 토큰 —
저장소에 적지 않는다), `NAVER_NID_AUT`·`NAVER_NID_SES`(PC 프로필에 심을 세션 쿠키).

---

## 4. 블럭

스마트에디터 ONE 문서는 `@ctype` 을 가진 컴포넌트 목록이다. 이 패키지는 2026-12-06
시점에 네이버 편집기가 실제로 주고받는 모양을 실측해 그대로 만든다.

| 슬롯 | 컴포넌트 | 설명 |
| --- | --- | --- |
| `text` | `text` | 본문. 줄바꿈 하나가 문단 하나 |
| `text(head)` | `text` | 첫 줄을 소제목으로 (`head_size`=fs19 굵게) |
| `text(section)` | `text` | 첫 줄을 큰 섹션 제목으로 (`title_size`=fs24 굵게) |
| `quote(default_center)` | `quotation` | 인용구. 모양 + 정렬 접미사 |
| `image` | `image` | 사진 한 장 |
| `hidden` | `image` | 네이버 사진 주소를 그대로 가리키는 사진(업로드 안 함) |
| `dummy` | `image` ×5 | 사진 한 장을 세로 5조각 콜라주로 |
| `sticker` | `sticker` | 정적/애니메이션 스티커 |
| `line(line5)` | `horizontalLine` | 가로 구분선 |
| `table` | `table` | 표. 마크다운 표를 넣으면 자동 변환 |
| `link` | `oglink` | 링크 카드 |
| `map(12345)` | `placesMap` | 네이버 지도(장소 고정) |
| `hashtags` | `text` | 해시태그 줄 |
| `newline` | `text` | 빈 줄 |

`maps`·`hidden`·`dummy` 처럼 채우기가 필요한 칸은 콘텐츠 사전의 `places` ·
`hiddenImages` · `dummyImages` 로 채운다.

---

## 5. 템플릿

템플릿은 **블럭 순서**만 적는다. 슬롯 문자열 또는 구조화 정의 둘 다 된다.

```yaml
name: review
description: 후기·리뷰
textStyle: {}          # 비우면 테마가 채운다
blocks:
  - text(head)
  - text
  - image
  - quote(default_center)
  - text(section)
  - table
  - line(line5)
  - hashtags
```

```yaml
blocks:
  - type: text
    pinned: head        # text(head) 와 같다
  - type: quote
    pinned: default_center
  - type: link
    url: https://example.com
```

내장 템플릿: `review` · `info` · `place` · `simple`.
사용자 템플릿은 `~/.components/templates/`(또는 `NB_TEMPLATES_DIR`)에 두면 이름으로
불러온다. 저장은 `nbblog template save my.yaml`.

### 콘텐츠 사전

```yaml
title: "글 제목"
texts: ["첫 칸", "둘째 칸", "셋째 칸"]     # text/head/section 칸 순서대로
quotes: [{text: "한 줄", style: default_center}]
tables: [[["항목", "값"], ["무게", "1kg"]]]
links: [{url: "https://example.com"}]      # 링크 카드
inlineLinks: [{text: "예약하기", url: "https://…", at: tail}]   # at: first|head|middle|tail
hashtags: ["여행", "준비물"]
images: [[{url: "./photo.jpg", width: 1200, height: 800}]]       # 사진 칸 순서대로 후보들
hiddenImages: [{src: "https://blogfiles.pstatic.net/…?type=w1", width: 800, height: 600}]
dummyImages: ["./photo.jpg"]
places: {"12345": {placeId: "12345", name: "가게", address: "서울", latlng: {latitude: 37.5, longitude: 127.0}}}
mapPlaces: [{placeId: "12345", …}]
hashtagsAnywhere: false      # true 면 템플릿 칸을 빼고 글 끝에 하나만
textStyle: {headingNumber: "1"}
hook: "썸네일 문구"           # 대표 사진에 얹을 문구
cover: 0                     # 문구를 얹을 사진 칸
```

* 본문에 `| a | b |` 마크다운 표가 있으면 그 칸 **바로 뒤**에 표 블럭이 생긴다.
* 효과를 얹으려면 조각 목록으로 넘긴다:
  `texts: [[{text: "굵게", style: {bold: true, color: "#333333"}}]]`.
* 빈 자리는 `unfilled` 로 돌아온다 — `--strict` 면 exit code 2.

---

## 6. 테마 — 내 브랜딩으로 바꾸기

테마는 **그 사람의 브랜딩**이다. `Theme.default()` 는 특정 블로그가 아니라 스마트에디터
ONE 의 무난한 기본값이고(검은 본문·회색 표 테두리), 쓰는 사람의 블로그에 맞추는 일은
`theme.yaml` 한 장을 고치는 것으로 끝난다.

| 값 | 기본값 | 대응 |
| --- | --- | --- |
| `font_family` | `nanumsquare` | `se-ff-nanumsquare` (nanumgothic·nanummyeongjo 등) |
| `title_size` | `fs24` | 본문 속 섹션 제목 (`text(section)`) |
| `head_size` | `fs19` | 소제목 (`text(head)`) |
| `body_size` | `fs15` | 본문 |
| `note_size` | `fs13` | 각주·캡션 |
| `text_color` | `#000000` | 본문·제목 글자 |
| `muted_color` | `#666666` | 각주·캡션 |
| `highlight_bg` / `highlight_color` | `#fff3c4` / `#000000` | `==형광펜==` |
| `strong_color` | `#2563eb` | `**강조**` |
| `table_border_color` | `#e5e5e5` | 표 테두리(미리보기) |
| `table_header_bg` | `#f2f2f2` | 표 머리글 배경 |
| `table_header_color` | `#000000` | 표 머리글 글자 |
| `table_cell_color` | `#333333` | 표 본문 셀 글자 |
| `table_cell_height` | `40` | 표 행 높이 |
| `quote_layout` / `line_layout` | `default_center` / `line5` | 인용구·구분선 기본 모양 |
| `title_align` / `heading_align` / `body_align` / `image_align` | `left` / `left` / `left` / `center` | 정렬 |
| `heading_bold` / `heading_number` | `true` / `false` | 소제목 굵게·번호 |
| `post_title_size` / `link_size` / `link_color` | `null` | 비우면 편집기 기본 |

**내 브랜딩으로 맞추는 순서** (에이전트는 이 순서대로 하면 된다):

1. 이미 쓰는 내 글 하나를 분석한다 — 폰트·크기·색이 숫자로 나온다.
   ```bash
   nbblog analyze https://blog.naver.com/myblog/123456789012 --out mypost.json
   ```
   `design.dominantFont` · `dominantSize` · 색 빈도가 `theme.yaml` 에 그대로 들어갈 값이다.
2. 기본값을 파일로 내려 고칠 값만 바꾼다.
   ```bash
   nbblog theme export default --out theme.yaml
   # font_family, body_size, text_color, highlight_bg, table_* 를 내 글에 맞게
   ```
3. `--preview` 로 한 번 그려 보고, 실제 발행은 `--mode draft` 로 먼저 확인한다.

바꾸는 길은 셋이고 결과는 같다.

```bash
# 1) 프리셋
nbblog fill --theme classic …
# 2) 파일
nbblog theme export default --out theme.yaml
#     → theme.yaml 을 고친 뒤
nbblog fill --theme theme.yaml …
# 3) CLI 한두 값만
nbblog fill --theme-override body_size=fs15 --theme-override text_color='#222222' …
```

```python
from components import Theme
theme = Theme.default().with_values(body_size="fs15", highlight_bg="#fef3c7")
theme.save("theme.yaml")
```

프리셋: `default`(범용 기본) · `classic`(nanumgothic·연회색 표).

> 표 **테두리 색**은 문서 모델에 싣지 않는다(네이버가 모르는 열쇠는 발행 거부 위험).
> 미리보기에만 반영되고, 실제 표는 네이버 기본 가는선으로 나간다. 머리글 배경·셀
> 글자색은 셀 값이라 그대로 발행된다.

---

## 7. 커스텀 블럭

기본 블럭에 없는 "내 블럭"을 등록해 템플릿에서 이름으로 쓴다.

### Python 데코레이터

```python
from components import BlockRegistry, blocks

registry = BlockRegistry.builtin()

@registry.register("cta", description="가운데 문구 + 링크 카드")
def cta(ctx):
    return [
        blocks.text_block(ctx.id("t"), ctx.get("text"), align="center"),
        blocks.create_block("link", ctx.id("l")),
    ]
```

### YAML/JSON 정의 (코드 없이)

```yaml
blocks:
  cta_box:
    description: 가운데 문구 + 안내 박스
    blocks:
      - type: text
        text: "{text}"          # 콘텐츠 값으로 채워진다
        align: center
        style: {bold: true}
      - type: quote
        layout: default_center
        from: note
```

```bash
nbblog blocks --registry blocks.yaml
nbblog fill --template my.yaml --registry blocks.yaml --content content.yaml
```

지원하는 단계: `text` · `head` · `quote` · `line` · `image` · `hidden` · `dummy` ·
`sticker` · `table` · `link` · `map` · `hashtags` · `blank` · `blocks`(중첩).

---

## 8. 발행 — Playwright (PC·확장 불필요)

### 8.1 로그인 세션

블로그 아이디는 `export NB_BLOG_ID=myblog` 로 한 번 정해 두면 `--blog-id` 를 빼도 된다.

세 가지 길, 모두 같은 `storage_state.json` 을 만든다.

```bash
# ① 쿠키 붙여넣기 (가장 실용적)
nbblog session import --cookie "NID_AUT=…; NID_SES=…" --out storage_state.json

# ② 환경변수
export NAVER_NID_AUT=… NAVER_NID_SES=…
#    또는 NAVER_COOKIE="NID_AUT=…; NID_SES=…"

# ③ 화면이 있는 환경에서 직접 로그인
nbblog login --headed --out storage_state.json

# 확인
nbblog session info --storage-state storage_state.json
nbblog session check --storage-state storage_state.json
```

세션 파일은 `0600` 으로 저장되고 `.gitignore` 에 들어 있다. 쿠키 값은 로그·보고에
남기지 않는다(`session info` 는 이름과 만료만 보여준다).

### 8.2 발행

```bash
# 계획만 확인 (브라우저를 열지 않는다)
nbblog publish --document doc.json --blog-id myblog \
  --mode schedule --at "2026-12-07 09:00" --category 여행 --tags "여행,준비물" \
  --visibility public --dry-run

# 편집기에 넣기만 (사람이 확인하고 발행)
nbblog publish --document doc.json --blog-id myblog --mode editor --headed

# 임시저장
nbblog publish --document doc.json --blog-id myblog --mode draft \
  --images images.json --storage-state storage_state.json

# 즉시 발행 / 예약 발행
nbblog publish --document doc.json --blog-id myblog --mode publish \
  --category 여행 --tags "여행,준비물" --visibility public \
  --images images.json --storage-state storage_state.json
nbblog publish --document doc.json --blog-id myblog --mode schedule \
  --at "2026-12-07 09:00" --category 여행 --images images.json
```

`images.json` 은 문서의 사진 `src` → 파일 경로(또는 URL)다. 목록으로 주면 문서 사진
순서대로 붙는다. 사진은 Playwright 가 편집기 캔버스에 `paste` 이벤트로 넣고,
네이버가 스스로 업로드한다(확장이 하던 것과 같은 길).

```json
{
  "./photo.jpg": "/home/me/photos/photo.jpg",
  "https://example.com/b.png": "https://example.com/b.png"
}
```

발행 절차(내부):

1. `blog.naver.com/{blog_id}/postwrite` 열기 → `mainFrame` → `SmartEditor` 준비 확인
2. 사진 붙여넣기 → 올라온 주소(pstatic)가 될 때까지 폴링
3. `oglink` 서명·지도 그림 채우기
4. 문서를 **사람처럼 나눠서** 얹는다 — 제목 클릭·앞 몇 글자 실제 입력·본문을 4~9덩이로
   점점 늘려가며 삽입·덩이 사이 마우스/스크롤/키 이벤트·머무름(`stageDocument`).
   모든 id 는 네이버 기본 형식 `SE-<uuid4>` 로 새로 발급한다
5. (선택) `--dwell 초` 만큼 머문 뒤 발행 대화상자에서 카테고리·태그·공개설정·예약

**주의**

* `--category` 는 이름이 **정확히** 같아야 한다. 못 찾으면 발행하지 않고 멈춘다
  (엉뚱한 게시판에 공개되는 것보다 낫다).
* `--visibility` 는 `public|neighbor|mutual|private`. 대화상자에서 못 찾으면 발행하지 않는다.
* 예약은 지금부터 **5분 뒤 이후**만 된다. 편집기는 분을 10분 단위로만 고른다.
* 사진을 하나라도 못 올리면 발행/예약하지 않는다(`--allow-missing-images` 로 풀 수 있다).
* 연달아 발행하면 네이버가 튕길 수 있다 — `--dwell 30` 이상을 권한다.
* 발행은 사용자 계정으로 나가는 일이다. 본인 계정·본인 글에만 쓰고, 네이버 정책을 따른다.

### 8.3 집 PC(한국 IP)로 발행 — `nbblog pc`

이 도구를 돌리는 서버는 보통 해외 데이터센터에서 나간다. 네이버는 그 대역에서 반복
발행하는 계정을 걸러 왔다. `nbblog pc` 는 **편집기와 발행만 집 PC의 진짜 크롬**으로
넘겨 접속 IP를 한국 가정집 대역으로 바꾼다(`pc.rockp.in` 에이전트 필요).

```bash
# PC 크롬이 살아 있고 네이버에 로그인돼 있는지
export PC_AGENT_TOKEN=…        # 토큰은 환경변수로만. 저장소에 적지 않는다
nbblog pc --check

# 로그인이 없을 때 — PC 에 크롬 창을 열어 둔다(QR 이면 폰으로 찍어 승인)
nbblog pc --login --wait 240 --shot browser/pc_login.png

# 편집기까지만 / 실제 발행
nbblog pc --document doc.json --title "제목" --mode editor
nbblog pc --document doc.json --title "제목" --mode publish
```

세션이 없으면 쿠키로도 넘길 수 있다 — `NAVER_NID_AUT`·`NAVER_NID_SES` 환경변수를
두면 실행할 때 PC 프로필에 심는다(값은 어디에도 저장하지 않는다).

### 8.4 사진 후처리 — `nbblog sanitize`

생성 이미지의 지문(워터마크·픽셀 주기)과 고정 규격(`1000×1000`·`d10cp1_1.jpg`·메타 0)은
사람이 찍은 사진과 다르다. `sanitize` 는 픽셀을 실제로 건드려 그 흔적을 지우고,
자연스러운 이름·비율·EXIF 를 붙인다.

```bash
# 한 장 (본문 비율·자연 파일명·카메라 EXIF)
nbblog sanitize --in raw.png --out photos/ --kind body

# 한 글 묶음 — 같은 기기·같은 촬영 세션, 첫 장만 1:1 썸네일
nbblog sanitize --in bg.png --in body1.png --in body2.png --out photos/

# 결과 파일의 지문만 보기
nbblog sanitize --report photos/IMG_4821.jpg
```

파이프라인: 미세 회전(±0.2~0.7°) → 가장자리 크롭(0.5~1.2%) → 비율별 리사이즈 →
밝기·대비·채도·선명도 ±2~5% → 가우시안 노이즈(σ1.5~3.0) → JPEG 2단 재인코딩
(quality 86~94) → EXIF(Make·Model·DateTimeOriginal·FNumber·FocalLength·LensModel, **GPS 없음**).

### 8.5 서식 변주 — `components.variation`

매 글 같은 `nanumsquare + #333d4b + fs16 + line5 + large_image` 조합은 그 자체로
"같은 틀"이라는 신호다. `StyleProfile.random()` 이 글마다 서체(나눔고딕·나눔스퀘어·
나눔명조)·본문 크기(fs15/fs16)·글자색·구분선(line1~5)·링크카드 배치(large_image·
image_left·image_right)를 한 벌 뽑는다. 소제목 크기는 `fs19` 로 고정한다 — `audit` 이
소제목을 알아보는 기준이다.

---

## 9. 브릿지 — `browser_evaluate` 보조 수단

1급 길은 8장의 Playwright 발행이다. 이쪽은 이미 열려 있는 편집기 탭이나 브라우저
도구만 있는 환경을 위한 보조 수단이며, 역시 `chrome.*` 를 쓰지 않는 순수 페이지 JS다.

```bash
nbblog bridge-js --document doc.json --out bridge
# bridge/bridge.js · payload.json · scripts.json · RUN.md
```

`bridge.js` 를 한 번 실행하면 `window.__NB` 가 생긴다.

```js
window.__NB.probe()                                     // 편집기 준비?
await window.__NB.uploadBatch([{key, base64, mime}])    // 사진 올리고 기록 받기
window.__NB.replaceDocument(components, "제목", "nanumsquare")
await window.__NB.runDialog({category, tags, visibility, date, hour, minute})
```

`RUN.md` 에 차례와 인자가 적혀 있다. 업로드 기록을 받았으면
`nbblog payload --document doc.json --uploads uploads.json` 으로 발행 폼을 만들고
`replaceDocument` 에 넘기면 된다.

---

## 10. 블로그 성과 — 크리에이터 어드바이저

`https://creator-advisor.naver.com` 이 화면에 그리는 것과 같은 API 를 같은 세션으로
부른다. 서명은 실측 그대로다.

```
X-CA-Sig   = HMAC-SHA256("GET|/api/v6/…|<ts>|<nonce>", key)
key        = 쿠키 __ca_key 값의 "." 앞부분      (Max-Age 1800)
X-CA-Ts    = epoch ms,  X-CA-Nonce = uuid4
```

```bash
nbblog stats --interval day --days 7 --storage-state storage_state.json
nbblog stats --interval week --date 2026-11-30
nbblog stats --channels
nbblog stats --raw-path /integrated-analysis/view-count \
  --param interval=day --param startDate=2026-12-01 --param endDate=2026-12-05
nbblog stats --include views,popular,keywords --out stats.json
```

응답에는 `views`(조회수 시계열·합), `visitors`, `popular`, `keywords`, `referrers`,
`demographics`, `devices`, `hours`, `soaring`, `text`(사람이 읽는 요약)이 담긴다.
한 구역이 실패해도 나머지는 오고 `errors` 에 남는다.

사용하는 경로(2026-12-06 사이트 번들에서 확인):

| 이름 | 경로 |
| --- | --- |
| 채널 | `/api/v6/accounts/channels` |
| 조회수 | `/api/v6/integrated-analysis/view-count` |
| 방문자 | `/api/v6/integrated-analysis/uv-count` |
| 인기 게시물 | `/api/v6/inflow-analysis/popular-contents` |
| 유입 검색어 | `/api/v6/inflow-analysis/referrer-query` |
| 유입 경로 | `/api/v6/inflow-analysis/referrer-domain` |
| 성별·연령 | `/api/v6/integrated-analysis/demo-distribution` |
| 기기 | `/api/v6/integrated-analysis/device-distribution` |
| 시간대 | `/api/v6/integrated-analysis/hour-distribution` |

사이트가 경로를 바꾸면 `NB_CA_VIEW_COUNT=/api/v7/...` 같은 환경변수나
`CAClient.get(path, …)` 로 바로 잡을 수 있다.

오류는 뜻이 분명하게 돌아온다: 401 세션 만료 · 403 키/권한 · 406 채널 미선택 ·
400 아직 집계 전 · 429 너무 잦음.

---

## 11. 애드포스트 — 예상 수익·노출·클릭

같은 네이버 세션으로 `adpost.naver.com` 의 API 를 부른다(2026-12-06 번들에서 확인).

| 이름 | 경로 |
| --- | --- |
| 로그인·게시자 | `/api/logins` |
| 매체(블로그) | `/api/medias/{publisherId}` |
| 매출 보고서 | `/api/report/sales?startDate&endDate&publisherId` |
| 예상 수익 | `/api/report/revenue?startDate&endDate&publisherId&clipRequired=true` |
| 일별 수익 | `/api/report/revenue/daily?requestDate&publisherId` |
| 지급 내역 | `/api/report/payment?startDate&endDate&publisherId` |

```bash
nbblog adpost --start 2026-12-01 --end 2026-12-05 --storage-state storage_state.json
nbblog adpost --report sales --start 2026-12-01 --end 2026-12-05
nbblog adpost --report media
nbblog adpost --report table --table-of revenue     # API 가 막힐 때 화면 표 읽기
```

응답: `sales{impressions, clicks, ctr, sales, rows}` · `revenue{revenue, rows}` ·
`media[]` · `text`. 애드포스트 미가입·심사중·세션 만료면 그 사실을 그대로 알린다
(401/403). 기본 기간은 **어제까지 7일**이다(애드포스트는 전날까지 확정).

---

## 12. 카테고리 — 글을 넣을 자리

```bash
nbblog categories --blog-id myblog
```

`https://m.blog.naver.com/api/blogs/{blogId}/category-list` 를 읽는다. 공개 블로그는
로그인 없이 열리고, 이웃공개·비공개 블로그는 `--storage-state` 또는 `--cookie` 를 준다.
응답에는 `flat`(평면 목록)과 `tree`(부모-자식)가 함께 온다.

이름이 겹치는 하위 분류를 구분할 수 있게 `parentNo`·`parentName`·`depth`·`path` 를
항상 채운다 — 예를 들어 `아시아` 는 `항공권 정보 > 아시아`(14)와
`여행지 소개 > 아시아`(13)로 나뉜다.

```json
{
  "no": "14",
  "name": "아시아",
  "parentNo": "12",
  "parentName": "항공권 정보",
  "depth": 1,
  "path": "항공권 정보 > 아시아",
  "openYn": true,
  "postCount": 8
}
```

발행할 때는 `--category-no 14` 처럼 번호를 주거나,
`--category "아시아" --category-parent "항공권 정보"` 처럼 이름을 준다.

---

## 13. 검색과 글 분석 — 남의 글에서 뼈대를 뽑는다

```bash
nbblog search "겨울 일본 여행 준비물" --count 10
nbblog search "겨울 일본 여행 준비물" --count 5 --analyze 2
nbblog analyze https://blog.naver.com/myblog/123456789012
nbblog analyze --keyword "겨울 일본 여행 준비물" --limit 3

# 발행 전 자가진단 — 얇은 글·문단 길이·키워드 배치·소제목·낚시성 제목을 잡는다
nbblog audit --content posts/02.yaml --keyword "겨울 일본 여행 준비물"

# 키워드 확장 — 실제 검색창이 제안하는 말만 모아 후보를 만든다
nbblog keyword "겨울 일본 여행 준비물" --with-word "체크리스트,리스트,추천" 

# 키워드 검증 — 문서 수·상위 5개 글 품질·(키가 있으면) 검색량으로 점수·등급·이유
nbblog keyword "오타루 겨울 여행" --verify --verify-limit 5
```

**검색**은 `section.blog.naver.com/ajax/SearchList.naver` 를 쓴다(제목·주소·블로그·
작성자·작성일·요약·썸네일). 이 주소가 막히거나 0건이면 `search.naver.com` 통합검색
HTML 에서 블로그 글 링크를 걷어내는 쪽으로 자동으로 넘어간다(`--mode naver` 로 강제).

**글 하나 분석**은 `m.blog.naver.com/{blogId}/{logNo}` 를 읽어 다음을 낸다.

* 메타: 제목·blogId·logNo·작성일·카테고리·태그
* 본문 통계: 공백 포함/제외 글자수, 문단, 블럭, 사진, 표(행·칸), 인용구, 구분선,
  스티커, 링크 카드, 지도, 동영상, 해시태그
* 디자인: 서체(`se-ff-*`)·글자 크기(`se-fs-*`)·색 빈도, 가장 많이 쓴 서체/크기
* 주소: 본문 링크 전체와 지도 링크만 따로
* **`inferredSlots`**: 블럭 순서를 이 패키지의 템플릿 슬롯으로 그대로 옮긴 것
  (`['text(head)', 'text', 'image', 'table', …]`), 그리고 그것을 담은 `template`
  (그대로 `nbblog template save` 에 넘길 수 있다)

```json
{
  "title": "겨울 일본 여행 준비물 체크리스트",
  "stats": {"chars": 883, "paragraphs": 30, "images": 2, "tables": 1, "headings": 3},
  "design": {"dominantFont": "nanumsquare", "dominantSize": "fs15"},
  "inferredSlots": ["text(head)", "text", "image", "text(section)", "table", "hashtags"],
  "template": {"name": "myblog-123456789012", "blocks": ["…"]}
}
```

**검색 묶음 분석**(`--keyword`)은 상위 글 여러 개를 읽어 평균 글자수·문단·사진·표,
가장 흔한 슬롯 순서(`commonPattern`), 공통 앞부분(`commonPrefix`), 많이 쓴 서체·크기·
색·태그를 요약한다. 글 하나가 실패해도 나머지는 계속 읽고 실패한 주소만 `ok: false`
로 남긴다.

`analyze` 는 기본으로 본문 전문을 빼고 300자 미리보기만 준다 — 전문이 필요하면
`--text` 를 붙인다.

### 키워드 검증 — `keyword --verify`

`pdf/023네이버블로그수익화월2000만원완전가이드.md` 14~15장이 말하는 '반드시 검증하라'는 세 가지를 한 번에 낸다.

* **문서 수** — 블로그 탭 검색의 전체 건수. 섹션 검색이 **1,000건에서 잘리므로**
  그 이상은 `1,000개 이상`으로 표시하고, 점수도 '많음'으로 보수적으로 잡는다
  (`documents.capped`).
* **상위 5개 글 품질** — 제목에 키워드가 들어갔는지, 본문 글자 수, 사진 수, 표·소제목,
  최근 30일 글 비율을 모아 평균을 낸다. 글마다 **유형**도 붙는다(정보형·사진 후기형·
  짧은 일상형·보통 글) — 내 글을 어떤 모양으로 쓰면 되는지 바로 보인다.
* **월간 검색량** — `NAVER_AD_API_KEY` · `NAVER_AD_SECRET_KEY` · `NAVER_AD_CUSTOMER_ID`
  가 있으면 네이버 검색광고 API(`/keywordstool`)를 부른다. **키가 없어도 오류 없이**
  문서 수·상위 글 품질만으로 점수를 낸다(이유에 그 사실이 적힌다).

```json
{
  "keyword": "오타루 겨울 여행",
  "documents": {"total": 1000, "capped": true, "source": "section.blog.naver.com"},
  "volume": {"source": "none", "monthly": null},
  "top": {"count": 5, "avgChars": 4200.5, "avgImages": 12.0, "titleKeywordRatio": 0.2, "recent30Ratio": 0.8,
          "types": {"사진 후기형": 3, "정보형": 2}},
  "competition": {"score": 73, "documentPressure": 0.55, "qualityPressure": 1.0, "recentPressure": 0.8},
  "goldenScore": 27,
  "grade": "경쟁 치열",
  "reasons": ["문서 수 1,000개 이상 — …", "상위 5개 평균 4200.5자 …", "…"]
}
```

점수는 **경쟁도**(문서 수 60% · 상위 글 품질 32% · 최신성 8%)와
**황금키워드 점수**(경쟁도 75% + 검색량 25%, 검색량을 모르면 경쟁도만) 두 가지다.
등급은 75↑ `황금키워드` · 60↑ `도전 가능` · 45↑ `경쟁 보통` · 그 아래 `경쟁 치열`.

---

## 14. 서로이웃 — `nbblog neighbors`

`pdf/023네이버블로그수익화월2000만원완전가이드.md` · `pdf/01AI블로그로한달만에월700만원.md` PART 9 가
말하는 '이웃 관리'를 명령으로 만든 것이다. 섹션
화면이 실제로 부르는 ajax 주소를 그대로 쓰므로 Playwright 없이도 읽고 쓴다
(로그인 쿠키만 있으면 된다 — 8.1장).

```bash
nbblog neighbors list --all                 # 내 이웃·서로이웃 목록(전체 페이지)
nbblog neighbors groups                     # 이웃 그룹
nbblog neighbors requests --blog-id myblog   # 받은 서로이웃 신청(수락 대기)
nbblog neighbors posts                      # 이웃 새 글(섹션 ajax · 읽음 표시 포함)
nbblog neighbors posts --rss                # 이웃 블로그 RSS 로 모으기(로그인 없이도 됨)
nbblog neighbors posts --rss --blogs a,b --per-blog 3

# 신청 — 기본은 계획만 보고, 실제로 보내려면 --dry-run 을 뺀다
nbblog neighbors add someone another --dry-run
nbblog neighbors add someone --limit 10 --delay 5
nbblog neighbors accept asker --dry-run       # 받은 신청 수락
nbblog neighbors reject asker --blog-id myblog   # 거절(관리 화면에서 누름)
```

**읽는 주소(2026-12-06 사이트 번들에서 확인)**

| 자리 | 주소 |
| --- | --- |
| 내 이웃 | `GET section.blog.naver.com/ajax/BuddyList.naver?page&countPerPage&type&groupId&searchText` |
| 이웃 그룹 | `GET /ajax/BuddyGroupList.naver` |
| 이웃 새 글 | `GET /ajax/BuddyPostList.naver?page&groupId` |
| 받은 신청 수 | `GET /ajax/BothBuddyInviteCount.naver` |
| 신청·수락 | `POST /ajax/BuddyAddAsync.naver` (`buddyBlogId=…`) |
| 이웃 끊기 | `POST /ajax/BuddyRemoveAsync.naver` |
| 받은 신청 목록 | `admin.blog.naver.com/AdminMain.naver?blogId=…&Redirect=Buddyinfo` (HTML) |
| 이웃 새 글(RSS) | `rss.blog.naver.com/{blogId}.xml` (공개 블로그, 로그인 불필요) |

**안전 가드** — 네이버는 짧은 시간에 이웃 신청을 반복하면 어뷰징으로 본다.

* **하루 한도** 기본 15건(`--limit`, `NB_NEIGHBORS_DAILY_LIMIT`, 최대 50)
* **`--dry-run`** — 아무것도 보내지 않고 누구에게 보낼지·누가 걸러졌는지와 이유만 낸다
* **중복 방지** — 이미 이웃인 블로그, 오늘 이미 신청한 블로그는 건너뛴다
* **건사이 대기** 기본 3초(`--delay`) — 몰아서 보내지 않는다
* **기록** `~/.components/neighboractivity.json` (0600, 30일 보관, `--state` 로 위치 변경)

거절은 섹션 ajax 에 열린 주소가 없어 관리 화면의 '거절' 단추를 누른다(Playwright 필요,
`--headed` 로 화면 확인 가능). 받은 신청 목록도 같은 화면 HTML 을 읽으므로, 네이버가
화면을 바꾸면 `parse_received_requests` 의 선택자만 고치면 된다.

---

## 15. MCP

```bash
nbblog mcp          # 또는 nbblogmcp / python -m components.mcpserver
```

`mcp` 패키지가 없으면 설치 안내를 내고 끝난다(핵심 기능은 설치 없이 CLI/모듈로 동작).

도구: `list_blocks` · `list_templates_tool` · `get_template` · `build_document` ·
`fill_document` · `save_template_tool` · `publish_payload` · `preview_document` ·
`export_browser_bridge` · `publish_document_tool` · `get_blog_stats` ·
`get_blog_channels` · `get_ca_raw` · `get_adpost_stats` · `get_blog_categories` ·
`search_blogs` · `analyze_blog_post` · `analyze_blog_keyword` · `get_session_info` ·
`get_neighbors` · `get_neighbor_posts` · `get_neighbor_requests` · `add_neighbors` ·
`verify_keyword_tool`.

---

## 16. Python 모듈로 쓰기

```python
from components import Theme, fill
from components.publishform import to_publish_document

result = fill(
    "review",
    {"title": "제목", "texts": ["본문"], "hashtags": ["태그"]},
    theme=Theme.default(),
)
document = result.document

payload = to_publish_document(document, uploads={}, signs={})
```

발행:

```python
from components.publish import NaverBlogPublisher, PublishPlan

with NaverBlogPublisher("myblog", storage_state="storage_state.json") as publisher:
    result = publisher.run(
        document,
        PublishPlan(mode="draft", category="여행", tags=["여행"]),
        images={"./photo.jpg": "/home/me/photo.jpg"},
    )
    print(result.to_dict())
```

통계:

```python
from components.analytics import CAClient, blog_stats

with CAClient(storage_state="storage_state.json") as client:
    report = blog_stats(client, interval="week", days=4)
    print(report["views"]["total"], report["popular"][:3])
```

카테고리·검색·글 분석:

```python
from components.categories import fetch_categories
from components.research import analyze_post, analyze_search, search_blogs

categories = fetch_categories("myblog")
print([item["path"] for item in categories["flat"]])

found = search_blogs("겨울 일본 여행 준비물", count=5)
for item in found["items"]:
    print(item["title"], item["url"])

post = analyze_post(found["items"][0]["url"])
print(post["stats"], post["inferredSlots"])

report = analyze_search("겨울 일본 여행 준비물", limit=3)
print(report["summary"]["commonPattern"])
```

키워드 검증·서로이웃:

```python
from components import verify_keyword
from components.neighbors import fetch_buddies, send_requests

checked = verify_keyword("오타루 겨울 여행", limit=5)
print(checked["grade"], checked["goldenScore"], checked["reasons"])

buddies = fetch_buddies(storage_state="storage_state.json", count=100)
print(buddies["count"], buddies["mutual"])

plan = send_requests(["someone"], storage_state="storage_state.json", dry_run=True)
print(plan["planned"], plan["skipped"])
```

---

## 17. 보안과 주의

* **세션 파일에는 로그인 쿠키가 들어 있다.** `storage_state.json` 은 `0600` 으로
  저장되고 `.gitignore` 에 있다. 남에게 보내지 말고, 필요 없으면 지운다.
* 이 도구는 **본인 계정의 본인 데이터**만 다룬다. 남의 블로그·계정을 긁는 데 쓰지 않는다.
  검색·분석은 공개된 글을 한두 건씩 읽는 용도다 — 대량 수집·반복 호출은 하지 않는다
  (`analyze --limit` 으로 개수를 줄이고, 코드에서는 `delay` 로 간격을 둔다).
* 발행은 되돌리기 어렵다. 처음에는 `--mode editor` 또는 `--dry-run` 으로 확인하고,
  `--mode draft` 로 임시저장해 본 뒤 발행하는 편이 안전하다.
* 네이버 화면·API 는 예고 없이 바뀐다. 셀렉터가 안 맞으면 발행은 **누르기 전에**
  멈추고 이유를 말한다. 그때 `nbblog publish --mode editor --headed` 로 화면을 보며
  확인하면 된다.
* 발행 자동화는 네이버 이용약관과 계정 상태의 영향을 받는다. 과도한 연속 발행을
  피하고 `--dwell` 로 간격을 둔다.
* **서로이웃 신청도 같은 선을 지킨다.** 기본 하루 15건·건사이 3초·중복 건너뛰기가
  걸려 있고, 처음에는 `--dry-run` 으로 계획만 본다. 거절은 관리 화면을 열어 단초를
  누르므로 `--headed` 로 화면을 보며 하는 편이 안전하다.

---

## 18. 개발

```bash
pip install -e .
pip install pytest
python -m pytest -q
```

테스트는 네트워크·브라우저 없이 돈다(Playwright 페이지·세션 대역 사용). 브릿지 JS
문법은 Playwright 동봉 node 로 `--check` 한다(없으면 건너뜀).

```
components/
  blocks.py         SE 블럭 골격 (실측 모양)
  tables.py         표 · 마크다운 표 변환
  registry.py       커스텀 블럭 레지스트리
  templates.py      템플릿 문법 · 내장 템플릿 · 보관함
  theme.py          테마(범용 default/classic) · 브랜딩 적용
  fill.py           템플릿 + 콘텐츠 → 문서
  publishform.py    문서 → 발행 폼
  publish.py        Playwright 발행기
  browser.py        Playwright 세션 껍데기
  session.py        로그인 세션(쿠키/storage_state)
  audit.py          발행 전 품질·SEO 자가진단 (로컬, 소제목=굵은글/인용구+구분선)
  keywords.py       키워드 자동완성 확장 · --verify 검증
  neighbors.py      서로이웃 목록·신청·수락·이웃 새 글
  analytics.py      크리에이터 어드바이저
  adpost.py         애드포스트
  categories.py     블로그 카테고리(부모·글 수·트리)
  research.py       블로그 검색 · 글 구조/디자인 분석 · 슬롯 역추출
  net.py            네이버 HTTP 한 곳(가드 JSON·쿠키·타임아웃)
  jsbridge.py       browser_evaluate 용 JS 조각
  bridge/bridge.js  페이지 안에서 도는 순수 JS
  preview.py        HTML 미리보기
  cli.py / mcpserver.py / ids.py
  presets/          내장 템플릿 YAML
examples/           예시 콘텐츠·테마·템플릿·발행 계획 (nbblog example 로도 생성)
pdf/                블로그 운영 자료 정리 노트 (개인 학습용, 재배포 금지)
tests/              pytest (네트워크·브라우저 없이)
PICKLE.md           에이전트용 실전 워크플로우
```

파일·폴더 이름에는 하이픈(`-`)과 언더바(`_`)를 쓰지 않는다. 파이썬이 강제하는
`__init__.py`·`__main__.py` 만 예외다. 테스트 파일도 `tests/testcategories.py` 처럼
`test*.py` 로 두고 `pyproject.toml` 의 `python_files` 로 잡는다.

---

## 19. 참고

* 문서 모델·발행 폼·에디터 삽입 절차는 2026-12-06 시점의 네이버 스마트에디터 ONE
  동작을 실측해 옮긴 것이다. 확장 프로그램 없이, 서버/샌드박스에서 같은 일을 한다는
  것이 이 패키지의 전제다.
* 크리에이터 어드바이저·애드포스트·서로이웃 주소도 같은 날 사이트 번들에서 확인한
  값이다. 네이버가 바꾸면 `NB_CA_*` 환경변수·`parse_received_requests` 처럼 한 자리만
  고치면 되도록 모아 두었다.
* `pdf/` 폴더는 블로그 운영 자료(전자책)를 정리한 개인 학습 노트다. 저장소를 다른
  사람이 받아 쓰더라도 이 폴더의 원문은 재배포하지 않는다(`pdf/README.md` 참고).
