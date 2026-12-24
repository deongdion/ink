# AGENTS.md

네이버 블로그 글을 만들고 올리는 Python 라이브러리(`components`). 이 파일만 읽고 시작해도 된다.
소스를 읽을 필요는 거의 없다 — 쓸 수 있는 것은 `guide()` 가 답하고, 자세한 설명은 [README.md](README.md) 에 있다.

## 바로 시작

```bash
pip install -e ".[publish]" && playwright install chromium     # Python 3.12+
```

```python
from components import Blog, guide, session

session.connect("482913")   # 처음 한 번. 사용자에게 Bloub Ink 팝업의 6자리 코드를 받는다
session.connect()           # 그다음부터는 코드 없이. 최신 로그인을 받아 저장한다 → {"id", "nick", "source", ...}

blog = Blog()
result = blog.post(
    ["text", "image", "text(head)", "table", "quote(defaultcenter)", "link", "hashtags"],   # 블럭 순서. 템플릿 이름("review")도 된다
    {
        "title": "제목",
        "texts": ["첫 문단\n다음 문단", "소제목\n본문"],
        "images": [[{"url": "photo.jpg"}]],
        "tables": [[["구분", "값"], ["무게", "1kg"]]],
        "quotes": ["한 줄 인용"],
        "links": [{"url": "https://example.com"}],
        "hashtags": ["여행"],
    },
    mode="draft",
)
result["ok"], result["unfilled"], result["notes"], result["warnings"]
```

사용자에게 확장이 없으면 <https://ink.bloub.app/download> 를 설치하고 팝업의 안내를 따르게 한다.

## 무엇을 쓸 수 있나

```python
guide()             # 전부
guide("blocks")     # 블럭 이름 → 설명
guide("styles")     # 인용구·구분선·링크 카드·글자 크기·서체 이름
guide("content")    # 콘텐츠 사전의 열쇠와 모양
guide("publish")    # mode · visibility · 옵션
```

콘텐츠에 모르는 열쇠를 넣으면 `notes` 에, 채우지 못한 칸은 `unfilled` 에 나온다. 둘 다 비면 다 들어간 것이다.

## 알아서 정해도 되는 것

블럭 구성, 순서, 문체, 테마, 태그, 카테고리 제안, 어떤 확인을 몇 번 할지. 아래 `mode` 는 필요한 것만 골라 쓴다. 차례대로 다 거칠 필요는 없다.

| 하고 싶은 것 | 호출 |
| --- | --- |
| 네트워크 없이 문서만 보기 | `fill(...)` → `render.write(doc, "preview.html")` |
| 계획만 확인 | `blog.post(..., dry=True)` |
| 임시저장 | `mode="draft"` |
| 나만 보이게 실제 발행 | `mode="publish", visibility="private"` |
| 예약 | `mode="schedule", schedule="2027-01-02 09:00"` |

## 지킬 선

- 사용자가 맡기지 않은 **공개 발행·예약**은 하지 않는다. 이미 맡겼으면 다시 묻지 않는다.
- 쿠키·토큰 값을 출력·로그·커밋에 남기지 않는다. `connect()` 는 값을 돌려주지 않는다.
- 로그인은 사용자가 브라우저에서 직접 한다. 비밀번호나 쿠키를 채팅으로 달라고 하지 않는다.

## 막혔을 때

`error.code` 는 소문자다.

| `code` | 할 일 |
| --- | --- |
| `missing` · `denied` | 사용자에게 6자리 코드를 받아 `session.connect("코드")` |
| `expired` | 사용자가 브라우저에서 네이버에 다시 로그인 → `session.connect()` |
| `limit` · `unreachable` | 잠시 뒤 한 번 더 |
| `category` | `blog.categories()` 에서 `no` 를 골라 `number="27"` |
| `absent` · `failed` | 사진 경로 확인. 아무것도 발행되지 않았다 |
| `blocked` | 발행 전에 멈췄다. 고쳐서 다시 해도 중복되지 않는다 |

`ok` 인데 `verified` 가 `False` 면 올라갔는지 모르는 상태다. 다시 발행하지 말고 블로그를 먼저 확인한다.

## 이 저장소를 고칠 때

```bash
python -m pytest -q                       # 네트워크·브라우저 없이 돈다
node --test worker/test.js
python -m components.editor.build         # components/editor/src/*.js 를 고친 뒤
python worker/pack.py                     # extension/ 을 고친 뒤
```

- 우리 이름은 짧은 한 단어로 쓴다. **네이버가 정한 값**(`quotation_line`, `large_image`, `@ctype` …)은 바꾸지 않는다. 변환은 `content/publishform.py` 에만 있다.
- `components/editor/src/*.js` 는 한 함수로 합쳐진다. 파일이 달라도 함수 이름이 겹치면 뒤엣것이 덮어쓴다.
