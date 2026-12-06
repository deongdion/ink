from __future__ import annotations

import json

from components import keywords


def test_naver_suggest_parses_items(monkeypatch):
    payload = {"items": [[["여행용품", "0"], ["다이소 여행용품", "0"]]]}
    monkeypatch.setattr(keywords, "_get", lambda url, timeout=8.0: json.dumps(payload))
    assert keywords.naver_suggest("여행용품") == ["여행용품", "다이소 여행용품"]


def test_google_suggest_parses_list(monkeypatch):
    payload = ["여행용품", ["여행용품 추천", "여행용품 다이소"], [], {}]
    monkeypatch.setattr(keywords, "_get", lambda url, timeout=8.0: json.dumps(payload))
    assert keywords.google_suggest("여행용품") == ["여행용품 추천", "여행용품 다이소"]


def test_expand_ranks_and_dedupes(monkeypatch):
    def fake(seed, *, timeout=8.0):
        return ["여행용품", "여행용품 추천", "여행용품 추천", "여행용품 정리"]

    monkeypatch.setattr(keywords, "naver_suggest", fake)
    monkeypatch.setattr(keywords, "google_suggest", lambda seed, *, timeout=8.0: ["여행용품 추천", "여행용품 가격"])
    result = keywords.expand(["여행용품"], limit=10)
    words = result["keywords"]
    assert words[0] == "여행용품 추천"          # 두 곳에서 모두 제안 → 최상위
    assert "여행용품" not in words              # 씨앗 자체는 제외
    assert set(words) == {"여행용품 추천", "여행용품 정리", "여행용품 가격"}


def test_expand_requires_seed():
    try:
        keywords.expand([])
    except ValueError as error:
        assert "씨앗" in str(error)
    else:  # pragma: no cover
        raise AssertionError("ValueError 가 필요합니다")
