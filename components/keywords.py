"""키워드 발굴 — 네이버·구글 자동완성으로 씨앗 키워드를 넓힌다.

자료(``pdf/07`` 고단가 키워드 100선, ``pdf/06`` 2026 수익형 키워드, ``pdf/01`` 황금 키워드 6단계)의
첫 단계인 '연관 키워드 확장'을 명령 한 줄로 만든 것이다. 검색량·경쟁도는 네이버 검색광고 API
키가 있어야 정확히 나오므로, 여기서는 **실제 검색창이 제안하는 말**만 모아 후보를 만든다.
(검증 단계는 `nbblog search`·`nbblog analyze`로 상위 글을 확인한다.)

    nbblog keyword "여행용품" --limit 40
    nbblog keyword "일본 eSIM" "유심" --json
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Iterable, Mapping

from .net import UA_MOBILE, NetError

NAVER_SUGGEST = "https://ac.search.naver.com/nx/ac"
GOOGLE_SUGGEST = "https://suggestqueries.google.com/complete/search"


def _get(url: str, timeout: float = 8.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA_MOBILE, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001 - 네트워크는 어떤 예외든 같은 신호로 다룬다
        raise NetError(f"자동완성을 읽지 못했습니다: {error}", url=url) from error


def naver_suggest(seed: str, *, timeout: float = 8.0) -> list[str]:
    query = urllib.parse.urlencode({
        "q": seed, "con": "1", "frm": "nv", "ans": "2", "r_format": "json",
        "r_enc": "UTF-8", "r_unicode": "0", "t_koreng": "1", "run": "2", "rev": "4",
        "q_enc": "UTF-8", "st": "100",
    })
    raw = _get(f"{NAVER_SUGGEST}?{query}", timeout=timeout)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    items = (data.get("items") or [[]])[0] or []
    return [str(item[0]) for item in items if item]


def google_suggest(seed: str, *, timeout: float = 8.0) -> list[str]:
    query = urllib.parse.urlencode({"client": "firefox", "hl": "ko", "q": seed})
    raw = _get(f"{GOOGLE_SUGGEST}?{query}", timeout=timeout)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(word) for word in (data[1] if len(data) > 1 else [])]


def expand(seeds: Iterable[str], *, extra_words: Iterable[str] = (),
           limit: int = 40, timeout: float = 8.0) -> dict[str, Any]:
    """씨앗 키워드 + 꼬리말(방법·후기·조건…)로 자동완성을 긁어 후보를 모은다."""
    seeds = [s.strip() for s in seeds if s and s.strip()]
    if not seeds:
        raise ValueError("씨앗 키워드가 필요합니다.")
    tails = [""] + [w for w in extra_words if w] if extra_words else [""]

    scores: dict[str, int] = {}
    sources: dict[str, set[str]] = {}
    for seed in seeds:
        for tail in tails:
            probe = f"{seed} {tail}".strip()
            for name, fn in (("naver", naver_suggest), ("google", google_suggest)):
                try:
                    words = fn(probe, timeout=timeout)
                except NetError:
                    continue
                for word in words:
                    word = word.strip()
                    if not word or word == seed:
                        continue
                    scores[word] = scores.get(word, 0) + 1
                    sources.setdefault(word, set()).add(name)

    ranked = sorted(scores.items(), key=lambda item: (-item[1], len(item[0]), item[0]))[:limit]
    items = [{"keyword": word, "hits": hits, "sources": sorted(sources.get(word, ()))} for word, hits in ranked]
    return {
        "ok": True,
        "seeds": seeds,
        "count": len(items),
        "items": items,
        "keywords": [item["keyword"] for item in items],
    }


def summary_lines(result: Mapping[str, Any]) -> list[str]:
    seeds = ", ".join(result.get("seeds") or [])
    lines = [f"키워드 후보 {result.get('count')}개 (씨앗: {seeds})"]
    lines.extend(f"- {item['keyword']}" for item in (result.get("items") or [])[:20])
    return lines

