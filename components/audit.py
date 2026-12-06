"""발행 전 글 품질·SEO 자가진단.

블로그 운영 자료(``pdf/023네이버블로그수익화월2000만원완전가이드.md``,
``pdf/01AI블로그로한달만에월700만원.md``, ``pdf/13초보자용어종합사전.md``,
``pdf/07고단가황금키워드100선.md``)의 규칙을 코드로 옮긴 검사기다.
발행 직전에 한 번 돌려 **모바일 가독성·키워드 배치·구조·얇은 콘텐츠·낚시성 제목**을 기계적으로 잡는다.

    nbblog audit --content posts/02.yaml --keyword "항공권 싸게 사는 법"
    nbblog audit --document build/02/doc.json --keyword "겨울 일본 여행 준비물" --json

검사는 네트워크를 쓰지 않는다 — 순수 로컬 판정이라 언제나 같은 결과가 나오고,
실패(``ok: false``)면 발행 스크립트가 그대로 멈출 수 있다.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

MIN_TITLE = 12
MAX_TITLE = 50
#: 인용구를 소제목으로 볼 최대 글자 수 — 이보다 길면 본문 인용문으로 본다.
MAX_QUOTE_HEADING = 60
MIN_BODY = 700
MAX_PARAGRAPH = 320
MAX_SENTENCES = 4
MAX_HASHTAGS = 10
MAX_LINKS = 3
MAX_KEYWORD_RATIO = 0.03

CLICKBAIT = ("충격", "경악", "대박", "무조건", "100%", "역대급", "역대 최초", "속보", "결국 터졌")
SENTENCE_END = re.compile(r"[.!?。！？]")


def _text_of_paragraph(paragraph: Mapping[str, Any]) -> str:
    nodes = paragraph.get("nodes") or []
    return "".join(str(node.get("value", "")) for node in nodes)


def collect(document: Mapping[str, Any] | None = None,
            content: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """문서(doc.json) 또는 콘텐츠(content.yaml)에서 검사에 필요한 값만 뽑는다."""
    title = ""
    paragraphs: list[str] = []
    images = 0
    tables = 0
    sections = 0

    if document:
        comps = (document.get("document") or document).get("components") or []
        for comp in comps:
            ctype = comp.get("@ctype") or ""
            if ctype == "documentTitle":
                title_text = "".join(_text_of_paragraph(p) for p in comp.get("title") or [])
                if title_text.strip():
                    title = title_text.strip()
                continue
            if ctype == "text":
                for para in comp.get("value") or []:
                    text = _text_of_paragraph(para).strip()
                    if not text:
                        continue
                    style = ((para.get("nodes") or [{}])[0].get("style") or {})
                    if style.get("fontSizeCode") in ("fs19", "fs17") and not paragraphs and len(text) < 80:
                        title = title or text
                    elif style.get("fontSizeCode") == "fs19" and len(text) < 60 and not title:
                        title = text
                    else:
                        paragraphs.append(text)
            elif ctype == "image":
                images += 1
            elif ctype == "table":
                tables += 1
        sections = 0
        line_before = False
        for comp in comps:
            ctype = comp.get("@ctype") or ""
            if ctype == "horizontalLine":
                # 구분선 다음에 오는 인용구는 소제목이다 (v3/v4 발행 글의 실제 모양)
                line_before = True
                continue
            if ctype == "quotation":
                text = " ".join(_text_of_paragraph(p) for p in comp.get("value") or []).strip()
                first = (comp.get("value") or [{}])[0]
                node = ((first.get("nodes") or [{}])[0].get("style") or {})
                is_heading = bool(text) and text != title and (
                    len(text) <= MAX_QUOTE_HEADING and (bool(node.get("bold")) or line_before)
                )
                if is_heading:
                    sections += 1
                line_before = False
                continue
            if ctype != "text":
                line_before = False
                continue
            first = (comp.get("value") or [{}])[0]
            body_text = _text_of_paragraph(first).strip()
            node = ((first.get("nodes") or [{}])[0].get("style") or {})
            if body_text and len(body_text) <= 45 and node.get("bold") and body_text != title:
                sections += 1
            # 빈 줄 블럭은 구분선과 인용구 사이에 끼어 있어도 소제목 판정을 끊지 않는다
            if body_text:
                line_before = False
        # documentTitle 컴포넌트가 없으면 첫 텍스트를 제목으로 보고 본문에서는 뺀다
        if not title and paragraphs:
            title = paragraphs[0]
            paragraphs = paragraphs[1:]

    if content:
        title = str(content.get("title") or title)
        for item in content.get("texts") or []:
            text = str(item).strip()
            if text:
                paragraphs.append(text)
        tables += len(content.get("tables") or [])
        images += len(content.get("images") or [])
        sections += len([p for p in paragraphs if len(p) <= 40 and not p.endswith((".", "다."))])

    body = "\n".join(paragraphs)
    hashtags = content.get("hashtags") or content.get("tags") if content else None
    return {
        "title": title.strip(),
        "paragraphs": paragraphs,
        "body": body,
        "images": images,
        "tables": tables,
        "sections": sections,
        "hashtags": hashtags or [],
    }


def _sentences(text: str) -> int:
    return max(1, len([s for s in SENTENCE_END.split(text) if s.strip()]))


def audit(content: Mapping[str, Any] | None = None,
          document: Mapping[str, Any] | None = None,
          *,
          keyword: str = "") -> dict[str, Any]:
    data = collect(document, content)
    title = data["title"]
    body = data["body"]
    paragraphs = data["paragraphs"]
    keyword = (keyword or "").strip()

    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, *, severity: str = "warn", penalty: int = 6) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "severity": severity, "penalty": 0 if ok else penalty})

    add("title", bool(title), "제목이 비어 있습니다." if not title else f"제목 {len(title)}자", severity="fail", penalty=30)
    if title:
        ok = MIN_TITLE <= len(title) <= MAX_TITLE
        add("title_length", ok, f"제목 {len(title)}자 (권장 {MIN_TITLE}~{MAX_TITLE}자)", penalty=10)

    if keyword:
        add("keyword_in_title", keyword in title, f"'{keyword}' 제목 포함" if keyword in title else f"제목에 '{keyword}' 없음", penalty=12)
        head = (title + "\n" + body)[:200]
        add("keyword_in_lead", keyword in head, "첫 200자에 키워드 포함" if keyword in head else "첫 200자에 키워드 없음", penalty=8)
        hits = body.count(keyword)
        ratio = (len(keyword) * hits) / max(1, len(body))
        stuffed = hits >= 4 and ratio > MAX_KEYWORD_RATIO
        add("keyword_stuffing", not stuffed,
            f"키워드 {hits}회 (본문 비중 {ratio * 100:.1f}%)", penalty=8)

    chars = len(body.replace("\n", ""))
    add("body_length", chars >= MIN_BODY, f"본문 {chars}자 (최소 {MIN_BODY}자)", penalty=12)

    long_paras = [p for p in paragraphs if len(p) > MAX_PARAGRAPH]
    add("paragraph_length", not long_paras,
        f"{len(long_paras)}개 문단이 {MAX_PARAGRAPH}자 초과" if long_paras else "문단 길이 정상", penalty=8)

    crowded = [p for p in paragraphs if _sentences(p) > MAX_SENTENCES and "\n" not in p]
    add("line_breaks", not crowded,
        f"{len(crowded)}개 문단이 줄바꿈 없이 {MAX_SENTENCES}문장 초과" if crowded else "문단 줄바꿈 규칙 준수", penalty=8)

    add("images", data["images"] >= 1, f"이미지 {data['images']}장", penalty=10)
    add("structure", data["sections"] >= 2, f"소제목 {data['sections']}개", penalty=8)

    links = len(re.findall(r"https?://", body))
    add("links", links <= MAX_LINKS, f"본문 링크 {links}개 (권장 {MAX_LINKS}개 이하)", penalty=6)

    tags = data["hashtags"] if isinstance(data["hashtags"], (list, tuple)) else []
    add("hashtags", len(tags) <= MAX_HASHTAGS, f"해시태그 {len(tags)}개", penalty=4)

    bait = [word for word in CLICKBAIT if word in title]
    add("clickbait", not bait, f"낚시성 표현: {', '.join(bait)}" if bait else "제목 표현 적절", penalty=10)

    score = max(0, 100 - sum(c["penalty"] for c in checks))
    failed = [c for c in checks if not c["ok"]]
    verdict = "fail" if any(c["severity"] == "fail" and not c["ok"] for c in checks) or score < 60 else ("warn" if failed else "pass")
    return {
        "ok": verdict != "fail",
        "verdict": verdict,
        "score": score,
        "title": title,
        "stats": {"chars": chars, "paragraphs": len(paragraphs), "images": data["images"],
                  "tables": data["tables"], "sections": data["sections"], "links": links},
        "checks": checks,
        "issues": [c for c in failed],
    }


def summary_lines(result: Mapping[str, Any]) -> list[str]:
    """사람이 읽는 한 줄 요약."""
    stats = result.get("stats") or {}
    lines = [
        f"품질 진단: {result.get('verdict')} · 점수 {result.get('score')}/100 "
        f"(본문 {stats.get('chars')}자 · 이미지 {stats.get('images')}장 · 소제목 {stats.get('sections')}개)",
    ]
    for issue in result.get("issues") or []:
        lines.append(f"- [{issue['severity']}] {issue['name']}: {issue['detail']}")
    return lines
