"""브라우저 브릿지 — 에이전트의 browser_evaluate(또는 Playwright)에서 바로 쓰는 JS 조각.

1급 길은 :mod:`components.publish` 의 Playwright 발행기다. 이 모듈은 그 길이
막혔을 때(로그인 화면을 손으로 거쳐야 하는 환경, 이미 열려 있는 편집기 탭)를
위한 **보조 수단**이다 — 페이지 안에서 도는 순수 JS 와, 그 JS 에 넘길 인자를
만들어 주는 파이썬 코드뿐이다. 로그인 세션은 ``session.save()`` 로 저장한
``state.json`` 을 쓴다(쿠키 값은 이 브릿지로 다루지 않는다).

쓰는 차례::

    install          window.pen 를 심는다 (한 번)
    probe            편집기가 준비됐나
    upload           사진을 붙여넣고 업로드 기록을 받는다 (base64 를 넘긴다)
    payload          업로드 기록으로 발행 폼 문서를 만든다 (``Blog.payload``)
    replace          문서 전체를 편집기에 얹는다
    runDialog        카테고리·태그·예약·공개설정을 정하고 발행한다
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import urllib.request
from importlib import resources
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..content import publishform
from .version import VERSION

PACKAGE = "components.editor"
FILE = "bridge.js"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def source() -> str:
    """브릿지 JS 원문 — 페이지에 한 번 실행해 두면 ``window.pen`` 가 생긴다."""
    return resources.files(PACKAGE).joinpath(FILE).read_text(encoding="utf-8")


def js(value: Any) -> str:
    """파이썬 값 → JS 식. ``</script>`` 가 HTML 에 끼어들지 않게 막는다."""
    text = json.dumps(value, ensure_ascii=False)
    return text.replace("</script", "<\\/script")


# ---------------------------------------------------------------------------
# 한 줄짜리 스크립트
# ---------------------------------------------------------------------------


def install() -> str:
    return source()


def probe() -> str:
    return "window.pen.probe()"


def dismiss() -> str:
    return "window.pen.dismiss()"


def heading() -> str:
    return "window.pen.title()"


def models() -> str:
    return "window.pen.models()"


def place(components: list[dict[str, Any]], title: str = "", font: str = publishform.FONT,
                   options: Mapping[str, Any] | None = None) -> str:
    """문서 전체를 사람처럼 나눠 얹는다(클릭·키 입력·스크롤·머무름 포함).

    ``options``: ``soon``·``late``·``quick``·``slow``·``chunks``·``dwell``·``keys`` (생략하면 브릿지 기본값).
    """
    if options:
        return f"window.pen.fill({js(components)}, {js(title)}, {js(font)}, {js(dict(options))})"
    return f"window.pen.fill({js(components)}, {js(title)}, {js(font)})"


def stage(components: list[dict[str, Any]], title: str = "", font: str = publishform.FONT,
                 options: Mapping[str, Any] | None = None) -> str:
    """``replaceDocument`` 와 같은 일을 이름으로 드러낸 것 — 단계별 편집."""
    if options:
        return f"window.pen.stage({js(components)}, {js(title)}, {js(font)}, {js(dict(options))})"
    return f"window.pen.stage({js(components)}, {js(title)}, {js(font)})"


def step(step: str, plan: Mapping[str, Any], arg: Any = None) -> str:
    return f"window.pen.step({js(step)}, {js(dict(plan))}, {js(arg)})"


def dialog(plan: Mapping[str, Any], timeout: int = 15000) -> str:
    return f"window.pen.dialog({js(dict(plan))}, {js({'timeout': timeout})})"


def draft() -> str:
    return "window.pen.draft()"


# ---------------------------------------------------------------------------
# 편집기 페이지 안에서 도는 fetch — 발행기(editor.py)가 이 문자열만 쓴다
# ---------------------------------------------------------------------------


def blog() -> str:
    """편집기 페이지에서 ``BlogUserInfo.naver`` 를 읽어 로그인 사용자를 돌려준다."""
    return """async () => {
      const r = await fetch('https://section.blog.naver.com/ajax/BlogUserInfo.naver',
        {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
    }"""


def categories() -> str:
    """편집기 페이지에서 블로그 카테고리 목록을 읽는다."""
    return """async (blogId) => {
      const r = await fetch('https://m.blog.naver.com/api/blogs/' + encodeURIComponent(blogId) + '/category-list',
        {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {isSuccess: false, error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {isSuccess: false, error: String(e)}; }
    }"""


def link() -> str:
    """링크 카드 메타 — RabbitTokenGenerate → platform.editor.naver.com oglink."""
    return """async (args) => {
      const mk = () => 'SE-' + crypto.randomUUID();
      const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
        + encodeURIComponent(args.blog) + '&t=' + Date.now(),
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk()}});
      const tt = await tr.text(); const ti = tt.indexOf('{');
      const token = ti >= 0 ? (JSON.parse(tt.slice(ti)).token || '') : '';
      const r = await fetch('https://platform.editor.naver.com/api/blogpc001/v1/oglink?url=' + encodeURIComponent(args.link),
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk(), 'se-authorization': token}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
    }"""


def static() -> str:
    """장소 지도 썸네일 주소 — platform.editor.naver.com staticmap."""
    return """async (args) => {
      const mk = () => 'SE-' + crypto.randomUUID();
      const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
        + encodeURIComponent(args.blog) + '&t=' + Date.now(),
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk()}});
      const tt = await tr.text(); const ti = tt.indexOf('{');
      const token = ti >= 0 ? (JSON.parse(tt.slice(ti)).token || '') : '';
      const q = new URLSearchParams({
        viewSizeRatio: '0.7', width: '700', height: '315',
        markers: args.lat + ',' + args.lng,
        iconUrls: 'https://editor-static.pstatic.net/c/resources/common/img/common-icon-places-marker-x2-20180920.png',
        zoom: '17'
      });
      const r = await fetch('https://platform.editor.naver.com/api/blogpc001/v2/map/naver/staticmap?' + q,
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk(), 'se-authorization': token}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
    }"""


def upload(items: Iterable[Mapping[str, Any]]) -> str:
    prepared = [prep(item) for item in items]
    return f"window.pen.upload({js(prepared)}, {js({'timeout': 90000})})"


def prep(item: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": str(item.get("key") or item.get("src") or ""),
        "name": str(item.get("name") or ""),
        "mime": str(item.get("mime") or ""),
    }
    if item.get("base64"):
        out["base64"] = item["base64"]
    elif item.get("path") or item.get("url"):
        data, name, mime = read(item)
        out["base64"] = base64.b64encode(data).decode("ascii")
        out["mime"] = out["mime"] or mime
        out["name"] = out["name"] or name
    else:
        raise ValueError(f"사진 항목에 base64·path·url 중 하나가 필요합니다: {item!r}")
    out["name"] = named(out["name"], out["mime"])
    return out


SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp"}


def named(name: str, mime: str) -> str:
    """네이버는 확장자로 형식을 가린다 — 사진 확장자가 없는 이름에는 붙여 준다."""
    if re.search(r"\.(jpe?g|gif|png|bmp|hei[cf]|webp)$", name, re.I):
        return name
    return (name or "image") + SUFFIX.get(mime, ".png")


# ---------------------------------------------------------------------------
# 사진 읽기
# ---------------------------------------------------------------------------


def sniff(data: bytes, name: str = "") -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    guessed = mimetypes.guess_type(name)[0] if name else None
    return guessed if guessed and guessed.startswith("image/") else "image/png"


def read(item: Mapping[str, Any]) -> tuple[bytes, str, str]:
    """``path`` 또는 ``url`` 에서 사진 바이트를 읽는다 → ``(바이트, 이름, mime)``."""
    if item.get("path"):
        path = Path(str(item["path"])).expanduser()
        data = path.read_bytes()
        return data, path.name, sniff(data, path.name)
    url = str(item.get("url") or "")
    if url.startswith("data:"):
        header, unused, payload = url.partition(",")
        mime = header[5:].split(";")[0] or "image/png"
        return base64.b64decode(payload), "image", mime
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 — 사용자가 준 주소
        data = response.read()
    name = url.split("?")[0].rsplit("/", 1)[-1] or "image"
    return data, name, sniff(data, name)


def extract(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """문서의 사진 자리 → 붙여넣기 항목(히든 사진은 올리지 않는다)."""
    items = []
    for component in document.get("components") or []:
        if component.get("@ctype") != "image":
            continue
        if component.get("hiddenImage") or publishform.hidden(component):
            continue
        src = str(component.get("src") or "")
        if not src:
            continue
        if src.startswith("data:"):
            header = src[5:].split(";")[0] or "image/png"
            items.append({"key": src, "base64": src.partition(",")[2], "mime": header})
        elif src.startswith("http://") or src.startswith("https://"):
            items.append({"key": src, "url": src})
        elif Path(src).expanduser().exists():
            items.append({"key": src, "path": src})
    return items


# ---------------------------------------------------------------------------
# 묶음
# ---------------------------------------------------------------------------


def bundle(
    document: Mapping[str, Any] | None = None,
    *,
    uploads: Mapping[str, Any] | None = None,
    signs: Mapping[str, Any] | None = None,
    font: str = publishform.FONT,
    align: str = publishform.ALIGN,
    hero: str | None = None,
    title: str = "",
    plan: Mapping[str, Any] | None = None,
    images: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """브라우저에서 차례로 실행할 스크립트 묶음.

    ``uploads`` 를 주면 발행 폼 문서를 만들어 ``replace`` 스크립트까지 넣는다.
    (업로드 기록은 ``upload`` 스크립트의 응답을 그대로 쓰면 된다.)
    """
    out: dict[str, Any] = {
        "version": VERSION,
        "install": install(),
        "probe": probe(),
        "dismiss": dismiss(),
        "title": heading(),
        "models": models(),
        "payload": None,
        "upload": None,
        "replace": None,
        "dialog": None,
        "saveDraft": draft(),
    }
    if document is not None:
        items = list(images) if images is not None else extract(document)
        if items:
            out["upload"] = upload(items)
        if uploads is not None:
            payload = publishform.build(
                document,
                font=font,
                align=align,
                uploads=uploads,
                signs=signs or {},
                hero=hero if hero is not None else publishform.NIL,
            )
            out["payload"] = payload
            out["replace"] = place(payload["document"]["components"], title, font)
        else:
            out["payload"] = dict(document)

    if plan is not None:
        out["dialog"] = {
            "open": step("open", plan),
            "run": dialog(plan),
            "confirm": step("confirm", plan),
        }
    return out


def export(
    out: str | Path,
    document: Mapping[str, Any] | None = None,
    *,
    payload: Mapping[str, Any] | None = None,
    uploads: Mapping[str, Any] | None = None,
    signs: Mapping[str, Any] | None = None,
    font: str = publishform.FONT,
    align: str = publishform.ALIGN,
    hero: str | None = None,
    title: str = "",
    plan: Mapping[str, Any] | None = None,
    images: Iterable[Mapping[str, Any]] | None = None,
) -> list[Path]:
    """브릿지 파일 묶음을 폴더에 쓴다 — 브라우저에 붙여 넣을 수 있는 꼴로."""
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    bridge = folder / "bridge.js"
    bridge.write_text(source(), encoding="utf-8")
    written.append(bridge)

    if payload is not None:
        publish = payload
    elif document is not None and uploads is not None:
        publish = publishform.build(
            document,
            font=font,
            align=align,
            uploads=uploads,
            signs=signs or {},
            hero=hero if hero is not None else publishform.NIL,
        )
    else:
        publish = None

    target = folder / "payload.json"
    if publish is not None:
        target.write_text(json.dumps(publish, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(target)

    scripts = bundle(
        document,
        uploads=uploads,
        signs=signs,
        font=font,
        align=align,
        hero=hero,
        title=title,
        plan=plan,
        images=images,
    )
    if publish is not None:
        scripts["payload"] = publish
        scripts["replace"] = place(publish["document"]["components"], title, font)

    manifest = folder / "scripts.json"
    manifest.write_text(json.dumps(scripts, ensure_ascii=False, indent=2), encoding="utf-8")
    written.append(manifest)

    if uploads is not None:
        index = folder / "uploads.json"
        index.write_text(json.dumps(dict(uploads), ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(index)

    doc = folder / "RUN.md"
    doc.write_text(guide(scripts, publish is not None, plan is not None), encoding="utf-8")
    written.append(doc)
    return written


def guide(scripts: Mapping[str, Any], wrote: bool, planned: bool) -> str:
    lines = [
        "# 브라우저에서 실행하기",
        "",
        "에이전트의 `browser_evaluate`(또는 Playwright)로 아래 차례대로 실행한다.",
        "네이버 글쓰기 화면(`https://blog.naver.com/{블로그id}/postwrite`)이 열려 있어야 한다.",
        "",
        "1. 브릿지 심기 — 한 번만",
        "```js",
        "/* bridge.js 전문을 실행 */",
        "```",
        "2. 준비 확인",
        "```js",
        "window.pen.probe()",
        "```",
    ]
    if scripts.get("upload"):
        lines += [
            "3. 사진 올리기 — 돌려준 배열을 `uploads.json` 으로 저장한다",
            "```js",
            "await window.pen.upload(/* scripts.json 의 upload 인자 */)",
            "```",
        ]
    if wrote:
        lines += [
            "4. 문서 얹기",
            "```js",
            "window.pen.fill(/* payload.json 의 document.components */, " + json.dumps("제목", ensure_ascii=False) + ", " + json.dumps(publishform.FONT) + ")",
            "```",
        ]
    else:
        lines += [
            "4. 사진 업로드 기록으로 발행 폼을 먼저 만든다",
            "```python",
            "from components import Blog",
            "payload = Blog(id='myblog').payload(document, uploads=uploads)",
            "```",
        ]
    if planned:
        lines += [
            "5. 발행 대화상자 몰기",
            "```js",
            "await window.pen.dialog(/* scripts.json 의 dialog 인자 */)",
            "```",
            "",
            "> `runDialog` 는 예약이면 발행까지 누른다. 공개설정을 못 찾으면 발행하지 않고",
            "> 멈춘다(엉뚱한 공개 범위로 올라가는 것보다 낫다).",
        ]
    lines += [
        "",
        "문서를 얹기만 하고 발행은 직접 하려면 `replaceDocument` 뒤에 두면 된다.",
        "",
    ]
    return "\n".join(lines)
