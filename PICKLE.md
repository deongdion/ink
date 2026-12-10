# PICKLE.md — 피클(AI 에이전트)이 이 저장소로 글을 쓰는 순서

이 문서는 **처음 받은 피클이 추가 질문 없이** 첫 글을 발행하고 성과까지 확인하도록 쓴
실전 대본이다. 사람이 읽어도 된다. 명령은 모두 `nbblog`(설치 전에는 `python -m components`),
출력은 JSON 한 덩어리다 — `ok: false` 면 `error` 를 읽고 **멈춘다**.

전제 세 가지:

* 발행은 **사용자 계정으로 나가는 일**이다. 처음에는 `--dry-run` → `--mode draft` →
  `--mode publish` 순서로 올리고, 발행은 사용자에게 확인을 받은 뒤에 한다(권한 설정이
  `ask_hard_to_undo` 면 매번 묻는다).
* 이 도구는 **본인 블로그의 본인 글**만 다룬다. 남의 계정·남의 글을 긁거나 대량 수집하지 않는다.
* 확인되지 않은 선택자·경로는 지어내지 않는다. 화면이 바뀌었으면 `--mode editor --headed`
  로 열어 보거나 사용자에게 알린다.

---

## 0. 한눈에 보는 루프

```
설치 → 세션 → 브랜딩(theme.yaml) → 키워드 검증 → 작성 → 검수(audit ≥90) → 발행 → 성과·이웃
                                                                        ↑______________|
```

| 단계 | 명령 | 통과 기준 |
| --- | --- | --- |
| 1 설치 | `pip install -e ".[publish]"` · `playwright install chromium` | `nbblog --version` |
| 2 세션 | `nbblog session import` / `login` / `session check` | `loggedIn: true` |
| 3 브랜딩 | `nbblog theme export` → `theme.yaml` 수정 | `--preview` 로 눈으로 확인 |
| 4 키워드 | `nbblog keyword "<씨앗>" --verify` | 문서 수·상위 글 품질 확인 |
| 5 작성 | `content.yaml` (PDF 기준, 아래 5단계) | 문제 해결 분량 자율 · 이해 돕는 사진만 · 표 1개 |
| 6 검수 | `nbblog audit --content … --keyword …` | **fail 0 · 90점 이상** |
| 7 발행 | `nbblog publish --mode draft` → `publish` | 발행 URL |
| 8 성과 | `nbblog stats` · `nbblog adpost` · `nbblog neighbors` | 24시간 뒤 비교 |

---

## 1단계 — 설치와 확인

```bash
python -V                        # 3.12 이상
pip install -e ".[publish]"      # 핵심 + 발행(Playwright)
playwright install chromium      # 발행용 브라우저 (한 번만)
nbblog --version
nbblog blocks | head -c 400      # JSON 이 나오면 설치 끝
```

* MCP 클라이언트에서 쓰려면 `pip install -e ".[mcp]"` 후 `nbblog mcp`.
* 더미 사진 합성까지 쓰려면 `pip install -e ".[images]"`.
* 테스트로 설치를 검증하려면 `python -m pytest -q` (네트워크·브라우저 없이 돈다).

## 2단계 — 내 블로그 아이디와 로그인 세션

**블로그 아이디를 한 번 정한다.** 모든 명령이 같은 값을 쓰게 환경변수로 두면 편하다.

```bash
export NB_BLOG_ID=myblog            # ← 사용자의 네이버 블로그 아이디 (blog.naver.com/<아이디>)
```

로그인은 세 가지 길 중 환경에 맞는 하나를 쓴다. 결과는 모두 `storage_state.json`.

```bash
# ① 이미 있는 브라우저 쿠키를 붙여넣기 (가장 빠르다)
nbblog session import --cookie "NID_AUT=…; NID_SES=…" --out storage_state.json

# ② 화면이 있는 환경에서 직접 로그인 (2단계 인증 포함)
nbblog login --headed --out storage_state.json

# ③ 환경변수로 넘기기
export NAVER_COOKIE="NID_AUT=…; NID_SES=…"      # 또는 NAVER_NID_AUT / NAVER_NID_SES

# 확인 — 값은 보여주지 않고 이름·만료만 낸다
nbblog session info  --storage-state storage_state.json
nbblog session check --storage-state storage_state.json   # loggedIn: true 면 끝
```

**피클 브라우저 브릿지를 쓰는 경우** — 이미 열려 있는 편집기 탭에서 Playwright 없이
움직여야 할 때(브라우저 도구만 있는 환경)는 `jsbridge` 쪽을 쓴다.

```bash
nbblog bridge-js --document doc.json --out bridge    # bridge/bridge.js · payload.json · scripts.json · RUN.md
```

`bridge.js` 를 `browser_evaluate` 로 한 번 실행하면 `window.__NB` 가 생기고,
`__NB.probe()` → `__NB.uploadBatch([...])` → `__NB.replaceDocument(...)` → `__NB.runDialog(...)`
순서로 부른다. 자세한 인자는 `RUN.md` 와 9장에 있다. **1급 길은 Playwright 발행**이고
브릿지는 보조 수단이다.

`storage_state.json` 은 로그인 쿠키 그 자체다. `0600` 으로 두고, 저장소에 커밋하지 않고
(`.gitignore` 에 있다), 보고·로그에 값을 남기지 않는다.

## 3단계 — 내 브랜딩 맞추기 (발행 전에 반드시)

이 저장소의 `Theme.default()` 는 **특정 블로그가 아니라** 스마트에디터 ONE 의 무난한
기본값이다. 사용자 블로그의 모양은 아래 순서로 **그 사람 글에서 읽어** 맞춘다.

1. **이미 쓰는 글 하나를 분석한다** — 폰트·크기·색이 숫자로 나온다.
   ```bash
   nbblog analyze https://blog.naver.com/myblog/123456789012 --out mypost.json
   ```
   * `design.dominantFont` → `font_family` (`se-ff-nanumsquare` → `nanumsquare`)
   * `design.dominantSize` → `body_size`
   * `stats` 의 사진·표·소제목 수 → 템플릿(5장) 고르는 기준
   * `design` 색 빈도 → `text_color` · `highlight_bg` · `table_*`

2. **기본값을 파일로 내려 고칠 값만 바꾼다.** `name`·`description` 도 그 사람의 브랜딩
   이름으로 바꿔 두면 나중에 `theme list` 에서 구분된다.
   ```bash
   nbblog theme export default --out theme.yaml
   ```
   ```yaml
   # theme.yaml — 사용자 브랜딩
   font_family: nanumsquare      # nanumgothic | nanummyeongjo …
   title_size: fs24              # 본문 속 섹션 제목
   head_size: fs19               # 소제목
   body_size: fs15
   text_color: '#000000'
   muted_color: '#666666'
   highlight_bg: '#fff3c4'       # ==형광펜==
   strong_color: '#2563eb'       # **강조**
   table_border_color: '#e5e5e5' # 미리보기 전용
   table_header_bg: '#f2f2f2'
   table_header_color: '#000000'
   table_cell_color: '#333333'
   quote_layout: default_center  # 소제목 인용구 모양
   line_layout: line5
   ```

3. **썸네일 무드**는 테마가 아니라 콘텐츠가 정한다 — `content.yaml` 의 `hook`(대표 사진에
   얹을 문구)과 `cover`(문구를 얹을 사진 칸)로 잡고, 표지 사진 자체를 사용자 블로그 톤에
   맞춰 고른다(5단계). 글자 크기·색이 브랜드와 다르면 사진을 만들 때 굽는 쪽이 낫다.

4. `--preview` 로 확인한 뒤 그 테마 파일을 **모든 fill/publish 에 `--theme theme.yaml` 로**
   넘긴다. CLI 한두 값만 바꿀 때는 `--theme-override body_size=fs16`.

## 4단계 — 키워드 검증 (`keyword --verify`)

감으로 주제를 잡지 않는다. 자동완성으로 넓히고, 실제 경쟁을 재고 고른다.

```bash
nbblog keyword "겨울 일본 여행 준비물" --with-word "체크리스트,추천,비용"
nbblog keyword "오타루 겨울 여행" --verify --verify-limit 5
```

읽는 법:

* `documents.total` — 블로그 문서 수. **1,000건에서 잘리므로** `capped: true` 면 그 이상이다.
* `top.avgChars` · `avgImages` · `titleKeywordRatio` · `types` — 상위 글의 평균 품질과 유형
  (정보형·사진 후기형·짧은 일상형). 내 글을 어떤 모양으로 쓸지 여기서 정한다.
* `grade` — `황금키워드` > `도전 가능` > `경쟁 보통` > `경쟁 치열`.
* 월간 검색량은 `NAVER_AD_API_KEY`·`NAVER_AD_SECRET_KEY`·`NAVER_AD_CUSTOMER_ID` 가 있을 때만
  붙는다. 없어도 오류 없이 문서 수·상위 글 품질로 점수를 낸다.

고르는 기준: `도전 가능` 이상 + 상위 글이 정보형/사진 후기형 + 내가 실제로 쓸 수 있는
경험·자료가 있는 주제. 같은 키워드로 이미 쓴 글이 있으면 각도를 바꾼다.

## 5단계 — 콘텐츠 작성 (v4 규칙)

템플릿은 블럭 순서만 정한다(`review`·`info`·`place`·`simple` 또는 `template build`).
글은 `content.yaml` 에 쓴다.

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
* 소제목은 굵은 텍스트 한 줄이 아니라 **`quote(default_center)` + `line(line5)`** 조합
  (인용구 + 구분선)으로 만든다 — 이 저장소의 `audit` 이 이 모양을 소제목으로 센다.
* 첫 소제목 문구를 글마다 같은 문장으로 복붙하지 않는다. 도입 구조도 Q&A형·절차형·
  비교표형·실수 사례형·체크리스트형으로 돌려 쓴다.

**표·사진**

* 수치 비교는 **이미지 카드가 아니라 네이버 네이티브 표**(`table`)로 넣는다. 본문에
  마크다운 표(`| a | b |`)를 쓰면 그 자리 뒤에 표 블럭이 자동으로 생긴다.
* 사진은 **대표 썸네일 1장** 외에 본문 이미지는 **장식용으로 개수를 강제하지 않고, 독자 이해를 돕는 경우에만 필요한 만큼**(0장도 가능) 넣는다. 글마다 새로 만들고, 글 사이에
  같은 사진을 재사용하지 않는다(유사문서·저품질 방지).
* 썸네일은 **실사 배경 + 반투명 딤 + 가운데 흰 굵은 문구 1~2줄**. 배지·워터마크·벡터
  일러스트는 넣지 않는다(사용자 브랜드 지침이 있으면 그쪽을 따른다).
* 만든 사진은 **발행 전에 `nbblog sanitize` 로 한 번 굽는다** — 생성 이미지의 지문
  (워터마크·픽셀 주기)을 지우고, 고정 규격(`1000×1000`)·`d10cp1_1.jpg` 같은 이름·
  빈 메타를 사람 사진 모양(자연 파일명·비율 혼합·카메라 EXIF·GPS 없음)으로 바꾼다.
  한 글의 사진은 같은 기기·같은 촬영 세션으로 묶는다(첫 장만 1:1 썸네일).

**서식은 글마다 바꾼다**

* `components.variation.StyleProfile.random()` 으로 **서체·본문 크기·글자색·구분선·
  링크카드 배치**를 글마다 뽑는다. 매 글 `nanumsquare + #333d4b + fs16 + line5 +
  large_image` 로 같으면 내용과 무관하게 "같은 틀"이 된다.
* 소제목(인용구) 크기는 `fs19` 로 고정 — `audit` 이 그것을 소제목으로 센다.
* 문서의 모든 id 는 네이버 기본 형식 `SE-<uuid4>` 다(`components.ids.se_id`).
  `p-d10cp11` 같은 순차 번호는 쓰지 않는다 — 사람이 만든 문서에는 없다.

**분량·태도**

* 분량은 **주제의 궁금증을 해결하는 데 필요한 만큼 자율**(500자로 해결되면 500자, 깊이가 필요하면 길게). 불필요하게 분량을 늘리지 않는다.
* 가보지 않은 곳을 다녀온 척 쓰지 않는다. 공식 규정·실제 계산 예시·예외 케이스를 넣는다.
* 해시태그는 `keyword` 로 실제 제안되는 롱테일 6~8개. 조어를 만들지 않는다.

```bash
nbblog fill --template review --content content.yaml --theme theme.yaml \
             --out doc.json --preview preview.html
```

빈 칸이 남으면 `unfilled` 에 이유가 나온다(`--strict` 면 exit 2).

## 6단계 — 검수 (`audit`, 발행 게이트)

```bash
nbblog audit --content content.yaml --keyword "난바 환전소 수수료 비교"
nbblog audit --document doc.json --keyword "난바 환전소 수수료 비교" --json
```

* **fail 0 · 90점 이상**만 발행한다. 실패면 exit 3 — 스크립트가 그대로 멈추게 두는 것이 맞다.
* 검사 항목: 제목 길이·키워드 배치·스터핑·본문 길이(700자 이상)·문단 길이(320자)·
  줄바꿈·이미지 1장 이상·소제목 2개 이상·링크 3개 이하·해시태그 10개 이하·낚시성 표현.
* `doc.json` 으로 검사할 때는 소제목을 **인용구+구분선**으로 만든 글이 정상으로 잡힌다
  (`components/audit.py` 가 두 모양을 모두 소제목으로 센다).

## 7단계 — 발행

```bash
# ① 계획만 (브라우저를 열지 않는다)
nbblog publish --document doc.json --mode schedule --at "2099-01-02 09:00" \
  --category "환전·결제" --tags "난바환전,오사카여행" --visibility public --dry-run

# ② 임시저장 (사람이 열어 확인)
nbblog publish --document doc.json --mode draft \
  --images images.json --storage-state storage_state.json

# ③ 즉시 발행 / 예약 발행
nbblog publish --document doc.json --mode publish \
  --category "환전·결제" --tags "난바환전,오사카여행" --visibility public \
  --images images.json --storage-state storage_state.json
nbblog publish --document doc.json --mode schedule --at "2099-01-02 09:00" \
  --category "환전·결제" --images images.json --storage-state storage_state.json
```

* `--category` 는 **이름이 정확히** 같아야 한다. 헷갈리면 `nbblog categories` 로
  `no`·`path` 를 확인하고 `--category-no 27` 처럼 번호로 준다.
* `--visibility`: `public|neighbor|mutual|private`. 못 찾으면 발행하지 않고 멈춘다.
* 예약은 **5분 뒤 이후**만, 편집기는 분을 10분 단위로만 고른다.
* 사진을 하나라도 못 올리면 발행하지 않는다(`--allow-missing-images` 로만 풀 수 있다).
* 연달아 발행하면 네이버가 튕긴다 — `--dwell 30` 이상으로 간격을 둔다.
* `images.json`: `{문서 사진 src: 실제 파일 경로 또는 URL}` 또는 사진 순서 목록.

### 발행 경로 고르기 — IP

이 도구를 돌리는 서버가 해외 데이터센터에서 나가면, 네이버는 그 대역에서 반복 발행하는
계정을 걸러 왔다. **집 PC(한국 가정집 IP)의 진짜 크롬**으로 편집기·발행만 넘기는 길이
`nbblog pc` 다.

```bash
nbblog pc --check                     # PC 크롬·네이버 로그인 상태
nbblog pc --login --wait 240 --shot browser/pc_login.png   # 로그인 창 열어 두기(QR 은 폰으로 승인)
nbblog pc --document doc.json --title "제목" --mode editor  # 편집기까지만
nbblog pc --document doc.json --title "제목" --mode publish
```

* 토큰은 `PC_AGENT_TOKEN` 환경변수로만 받는다(저장소·로그에 남기지 않는다).
* 로그인은 사람만 할 수 있다. `--login` 은 창을 열고 기다릴 뿐이며, 세션이 PC 프로필에
  남으면 이후 발행은 로그인 없이 된다.
* 문서를 얹을 때는 **사람처럼 나눠 넣는다**(`stageDocument`): 제목 클릭·앞 몇 글자 실제
  입력·본문 4~9덩이 점진 삽입·마우스/스크롤/키 이벤트·머무름.

## 8단계 — 성과·서로이웃 루프

```bash
nbblog stats --interval day --days 7 --storage-state storage_state.json   # 조회수·유입 검색어
nbblog adpost --start 2026-12-01 --end 2026-12-05                         # 애드포스트 수익·CTR
nbblog neighbors list --all                                               # 내 이웃
nbblog neighbors posts --rss                                              # 이웃 새 글(로그인 없이도)
nbblog neighbors requests                                                  # 받은 서로이웃 신청
nbblog neighbors add someone --dry-run                                    # 신청 계획만(기본)
```

* 발행 24시간 뒤 `stats` 의 `popular`·`keywords` 로 어떤 제목·주제가 먹혔는지 보고
  다음 글의 각도를 바꾼다. 기록은 `posts_log.jsonl` 같은 파일에 남겨 A/B 로 비교한다.
* 서로이웃 신청은 **하루 15건·건사이 3초·중복 건너뛰기**가 기본 가드다
  (`--limit`, `--delay`, `NB_NEIGHBORS_DAILY_LIMIT`). 처음엔 `--dry-run` 으로 계획만 본다.
* 거절은 관리 화면을 열어 누르므로 Playwright·`--headed` 가 필요하다.

## 자주 막히는 곳

| 증상 | 원인 / 대처 |
| --- | --- |
| `401` (stats·adpost) | 세션 만료 — `nbblog login` 또는 `session import` 로 다시 |
| `406` (stats) | 채널 미선택 — `nbblog stats --channels` 로 채널 확인 |
| `--blog-id 가 필요합니다` | `export NB_BLOG_ID=myblog` 또는 `--blog-id` |
| `--category` 를 못 찾음 | `nbblog categories` 의 `path` 와 철자 비교, 또는 `--category-no` |
| 사진을 못 올림 | 경로 확인 후 `--mode editor --headed` 로 화면을 보며 재시도 |
| `audit` exit 3 | `issues` 의 항목을 고친다(대개 문단 길이·소제목·본문 700자) |
| 선택자가 안 맞음 | 네이버가 화면을 바꿈 — 발행은 누르기 전에 멈춘다. `--headed` 로 보고 사용자에게 알린다 |
| 유입 검색어가 안 나옴 | 아직 집계 전(`400`) — 하루 뒤 다시 |

## 안전 수칙 (에이전트가 지킬 선)

1. **발행·예약·서로이웃 신청은 되돌리기 어렵다.** 사용자 확인 없이 하지 않는다.
2. 처음 쓰는 계정은 `--dry-run` → `draft` → `publish` 순서. 한 번에 여러 편을 몰아 올리지 않는다.
3. 세션 파일·쿠키·주민번호 같은 값을 보고·로그·커밋에 남기지 않는다.
4. 남의 블로그 글은 **공개된 글을 한두 건씩** 읽는 데만 쓴다(`--limit`, `delay`). 대량 수집 금지.
5. `pdf/` 폴더의 자료는 개인 학습용 정리본이다. 저장소를 공유해도 원문을 재배포하지 않는다.
