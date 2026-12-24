"""브라우저 브릿지 — 피클의 browser_evaluate(또는 Playwright)에서 바로 쓰는 JS 조각.

1급 길은 :mod:`components.publish` 의 Playwright 발행기다. 이 모듈은 그 길이
막혔을 때(로그인 화면을 손으로 거쳐야 하는 환경, 이미 열려 있는 편집기 탭)를
위한 **보조 수단**이다 — 페이지 안에서 도는 순수 JS 와, 그 JS 에 넘길 인자를
만들어 주는 파이썬 코드뿐이다. 로그인 세션은 확장이 PC 안에서 전달한
``storage_state.json`` 을 쓴다(쿠키 값은 이 브릿지로 다루지 않는다).

쓰는 차례::

    install          window.__NB 를 심는다 (한 번)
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
import urllib.request
from importlib import resources
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..content import publishform
from .version import VERSION

BRIDGE_PACKAGE = "components.editor"
BRIDGE_FILE = "bridge.js"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def bridge_source() -> str:
    """브릿지 JS 원문 — 페이지에 한 번 실행해 두면 ``window.__NB`` 가 생긴다."""
    return resources.files(BRIDGE_PACKAGE).joinpath(BRIDGE_FILE).read_text(encoding="utf-8")


def js(value: Any) -> str:
    """파이썬 값 → JS 식. ``</script>`` 가 HTML 에 끼어들지 않게 막는다."""
    text = json.dumps(value, ensure_ascii=False)
    return text.replace("</script", "<\\/script")


# ---------------------------------------------------------------------------
# 한 줄짜리 스크립트
# ---------------------------------------------------------------------------


def install_script() -> str:
    return bridge_source()


def probe_script() -> str:
    return "window.__NB.probe()"


def dismiss_script() -> str:
    return "window.__NB.dismiss()"


def title_script() -> str:
    return "window.__NB.titleText()"


def model_images_script() -> str:
    return "window.__NB.modelImages()"


def replace_script(components: list[dict[str, Any]], title: str = "", font: str = publishform.DEFAULT_FONT,
                   options: Mapping[str, Any] | None = None) -> str:
    """문서 전체를 사람처럼 나눠 얹는다(클릭·키 입력·스크롤·머무름 포함).

    ``options``: ``startDelayMin``·``startDelayMax``·``stepMin``·``stepMax``·
    ``chunks``·``dwellMs``·``typeChars`` (생략하면 브릿지 기본값).
    """
    if options:
        return f"window.__NB.replaceDocument({js(components)}, {js(title)}, {js(font)}, {js(dict(options))})"
    return f"window.__NB.replaceDocument({js(components)}, {js(title)}, {js(font)})"


def stage_script(components: list[dict[str, Any]], title: str = "", font: str = publishform.DEFAULT_FONT,
                 options: Mapping[str, Any] | None = None) -> str:
    """``replaceDocument`` 와 같은 일을 이름으로 드러낸 것 — 단계별 편집."""
    if options:
        return f"window.__NB.stage({js(components)}, {js(title)}, {js(font)}, {js(dict(options))})"
    return f"window.__NB.stage({js(components)}, {js(title)}, {js(font)})"


def dialog_step_script(step: str, plan: Mapping[str, Any], arg: Any = None) -> str:
    return f"window.__NB.dialogStep({js(step)}, {js(dict(plan))}, {js(arg)})"


def run_dialog_script(plan: Mapping[str, Any], timeout_ms: int = 15000) -> str:
    return f"window.__NB.runDialog({js(dict(plan))}, {js({'timeoutMs': timeout_ms})})"


def save_draft_script() -> str:
    return "window.__NB.saveDraft()"


# ---------------------------------------------------------------------------
# 편집기 페이지 안에서 도는 fetch — 발행기(editor.py)가 이 문자열만 쓴다
# ---------------------------------------------------------------------------


def fetch_blog_id_script() -> str:
    """편집기 페이지에서 ``BlogUserInfo.naver`` 를 읽어 로그인 사용자를 돌려준다."""
    return """async () => {
      const r = await fetch('https://section.blog.naver.com/ajax/BlogUserInfo.naver',
        {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
    }"""


def fetch_categories_script() -> str:
    """편집기 페이지에서 블로그 카테고리 목록을 읽는다."""
    return """async (blogId) => {
      const r = await fetch('https://m.blog.naver.com/api/blogs/' + encodeURIComponent(blogId) + '/category-list',
        {credentials: 'include', headers: {accept: 'application/json, text/plain, */*'}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {isSuccess: false, error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {isSuccess: false, error: String(e)}; }
    }"""


def fetch_oglink_script() -> str:
    """링크 카드 메타 — RabbitTokenGenerate → platform.editor.naver.com oglink."""
    return """async (args) => {
      const mk = () => 'SE-' + crypto.randomUUID();
      const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
        + encodeURIComponent(args.blogId) + '&t=' + Date.now(),
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk()}});
      const tt = await tr.text(); const ti = tt.indexOf('{');
      const token = ti >= 0 ? (JSON.parse(tt.slice(ti)).token || '') : '';
      const r = await fetch('https://platform.editor.naver.com/api/blogpc001/v1/oglink?url=' + encodeURIComponent(args.link),
        {credentials: 'include', headers: {accept: 'application/json', 'se-app-id': mk(), 'se-authorization': token}});
      const t = await r.text(); const i = t.indexOf('{');
      if (i < 0) return {error: t.slice(0, 200)};
      try { return JSON.parse(t.slice(i)); } catch (e) { return {error: String(e)}; }
    }"""


def fetch_static_map_script() -> str:
    """장소 지도 썸네일 주소 — platform.editor.naver.com staticmap."""
    return """async (args) => {
      const mk = () => 'SE-' + crypto.randomUUID();
      const tr = await fetch('https://blog.naver.com/RabbitTokenGenerate.naver?target_appcode=blogpc001&user_id='
        + encodeURIComponent(args.blogId) + '&t=' + Date.now(),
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


def upload_batch_script(items: Iterable[Mapping[str, Any]]) -> str:
    prepared = [_item_for_browser(item) for item in items]
    return f"window.__NB.uploadBatch({js(prepared)}, {js({'timeoutMs': 90000})})"


def _item_for_browser(item: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": str(item.get("key") or item.get("src") or ""),
        "name": str(item.get("name") or ""),
        "mime": str(item.get("mime") or ""),
    }
    if item.get("base64"):
        out["base64"] = item["base64"]
    elif item.get("path") or item.get("url"):
        data, name, mime = read_image(item)
        out["base64"] = base64.b64encode(data).decode("ascii")
        out["mime"] = out["mime"] or mime
        out["name"] = out["name"] or name
    else:
        raise ValueError(f"사진 항목에 base64·path·url 중 하나가 필요합니다: {item!r}")
    return out


# ---------------------------------------------------------------------------
# 사진 읽기
# ---------------------------------------------------------------------------


def guess_mime(data: bytes, name: str = "") -> str:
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


def read_image(item: Mapping[str, Any]) -> tuple[bytes, str, str]:
    """``path`` 또는 ``url`` 에서 사진 바이트를 읽는다 → ``(바이트, 이름, mime)``."""
    if item.get("path"):
        path = Path(str(item["path"])).expanduser()
        data = path.read_bytes()
        return data, path.name, guess_mime(data, path.name)
    url = str(item.get("url") or "")
    if url.startswith("data:"):
        header, _, payload = url.partition(",")
        mime = header[5:].split(";")[0] or "image/png"
        return base64.b64decode(payload), "image", mime
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 — 사용자가 준 주소
        data = response.read()
    name = url.split("?")[0].rsplit("/", 1)[-1] or "image"
    return data, name, guess_mime(data, name)


def image_items_from_document(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """문서의 사진 자리 → 붙여넣기 항목(히든 사진은 올리지 않는다)."""
    items = []
    for component in document.get("components") or []:
        if component.get("@ctype") != "image":
            continue
        if component.get("hiddenImage") or publishform.is_hidden_image(component):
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


def build_browser_scripts(
    document: Mapping[str, Any] | None = None,
    *,
    uploads: Mapping[str, Any] | None = None,
    signs: Mapping[str, Any] | None = None,
    font: str = publishform.DEFAULT_FONT,
    align: str = publishform.DEFAULT_ALIGN,
    represent_id: str | None = None,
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
        "install": install_script(),
        "probe": probe_script(),
        "dismiss": dismiss_script(),
        "title": title_script(),
        "modelImages": model_images_script(),
        "payload": None,
        "upload": None,
        "replace": None,
        "dialog": None,
        "saveDraft": save_draft_script(),
    }
    if document is not None:
        items = list(images) if images is not None else image_items_from_document(document)
        if items:
            out["upload"] = upload_batch_script(items)
        if uploads is not None:
            payload = publishform.to_publish_document(
                document,
                font=font,
                align=align,
                uploads=uploads,
                signs=signs or {},
                represent_id=represent_id if represent_id is not None else publishform.UNSET,
            )
            out["payload"] = payload
            out["replace"] = replace_script(payload["document"]["components"], title, font)
        else:
            out["payload"] = dict(document)

    if plan is not None:
        out["dialog"] = {
            "open": dialog_step_script("open", plan),
            "run": run_dialog_script(plan),
            "confirm": dialog_step_script("confirm", plan),
        }
    return out


def export_bridge(
    out_dir: str | Path,
    document: Mapping[str, Any] | None = None,
    *,
    payload: Mapping[str, Any] | None = None,
    uploads: Mapping[str, Any] | None = None,
    signs: Mapping[str, Any] | None = None,
    font: str = publishform.DEFAULT_FONT,
    align: str = publishform.DEFAULT_ALIGN,
    represent_id: str | None = None,
    title: str = "",
    plan: Mapping[str, Any] | None = None,
    images: Iterable[Mapping[str, Any]] | None = None,
) -> list[Path]:
    """브릿지 파일 묶음을 폴더에 쓴다 — 브라우저에 붙여 넣을 수 있는 꼴로."""
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    bridge = folder / "bridge.js"
    bridge.write_text(bridge_source(), encoding="utf-8")
    written.append(bridge)

    if payload is not None:
        publish = payload
    elif document is not None and uploads is not None:
        publish = publishform.to_publish_document(
            document,
            font=font,
            align=align,
            uploads=uploads,
            signs=signs or {},
            represent_id=represent_id if represent_id is not None else publishform.UNSET,
        )
    else:
        publish = None

    payload_path = folder / "payload.json"
    if publish is not None:
        payload_path.write_text(json.dumps(publish, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(payload_path)

    scripts = build_browser_scripts(
        document,
        uploads=uploads,
        signs=signs,
        font=font,
        align=align,
        represent_id=represent_id,
        title=title,
        plan=plan,
        images=images,
    )
    if publish is not None:
        scripts["payload"] = publish
        scripts["replace"] = replace_script(publish["document"]["components"], title, font)

    scripts_path = folder / "scripts.json"
    scripts_path.write_text(json.dumps(scripts, ensure_ascii=False, indent=2), encoding="utf-8")
    written.append(scripts_path)

    if uploads is not None:
        uploads_path = folder / "uploads.json"
        uploads_path.write_text(json.dumps(dict(uploads), ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(uploads_path)

    readme = folder / "RUN.md"
    readme.write_text(_run_markdown(scripts, publish is not None, plan is not None), encoding="utf-8")
    written.append(readme)
    return written


def _run_markdown(scripts: Mapping[str, Any], has_payload: bool, has_plan: bool) -> str:
    lines = [
        "# 브라우저에서 실행하기",
        "",
        "피클의 `browser_evaluate`(또는 Playwright)로 아래 차례대로 실행한다.",
        "네이버 글쓰기 화면(`https://blog.naver.com/{블로그id}/postwrite`)이 열려 있어야 한다.",
        "",
        "1. 브릿지 심기 — 한 번만",
        "```js",
        "/* bridge.js 전문을 실행 */",
        "```",
        "2. 준비 확인",
        "```js",
        "window.__NB.probe()",
        "```",
    ]
    if scripts.get("upload"):
        lines += [
            "3. 사진 올리기 — 돌려준 배열을 `uploads.json` 으로 저장한다",
            "```js",
            "await window.__NB.uploadBatch(/* scripts.json 의 upload 인자 */)",
            "```",
        ]
    if has_payload:
        lines += [
            "4. 문서 얹기",
            "```js",
            "window.__NB.replaceDocument(/* payload.json 의 document.components */, " + json.dumps("제목", ensure_ascii=False) + ", " + json.dumps(publishform.DEFAULT_FONT) + ")",
            "```",
        ]
    else:
        lines += [
            "4. 사진 업로드 기록으로 발행 폼을 먼저 만든다",
            "```python",
            "from components import Blog",
            "payload = Blog(blog_id='myblog').payload(document, uploads=uploads)",
            "```",
        ]
    if has_plan:
        lines += [
            "5. 발행 대화상자 몰기",
            "```js",
            "await window.__NB.runDialog(/* scripts.json 의 dialog 인자 */)",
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
