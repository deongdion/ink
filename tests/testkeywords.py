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


# ---------------------------------------------------------------------------
# 검증(verify) — 문서 수·상위 글 품질·검색량
# ---------------------------------------------------------------------------

from components import cli, keywords  # noqa: E402  (아래 검증 테스트용)


def make_post(title: str, *, chars: int, images: int, tables: int = 0, published: str = "2026-12-01 10:00", ok: bool = True) -> dict:
    return {
        "ok": ok,
        "title": title,
        "url": f"https://blog.naver.com/a/{abs(hash(title)) % 10000}",
        "publishedAt": published,
        "stats": {"chars": chars, "images": images, "tables": tables, "headings": 2},
    }


def test_parse_count_handles_thresholds():
    assert keywords.parse_count(1200) == (1200, True)
    assert keywords.parse_count("1,200") == (1200, True)
    assert keywords.parse_count("< 10") == (5, False)
    assert keywords.parse_count("") == (0, True)


def test_parse_volume_picks_exact_keyword_and_sums():
    payload = {
        "keywordList": [
            {"relKeyword": "여행 준비물", "monthlyPcQcCnt": 2100, "monthlyMobileQcCnt": "< 10", "compIdx": "중간"},
            {"relKeyword": "여행준비물", "monthlyPcQcCnt": 300, "monthlyMobileQcCnt": 700},
        ]
    }
    data = keywords.parse_volume(payload, "여행준비물")
    assert data["pc"] == 300 and data["mobile"] == 700
    assert data["monthly"] == 1000 and data["exact"] is True
    loose = keywords.parse_volume(payload, "없는 키워드")
    assert loose["monthly"] == 2105  # 못 찾으면 첫 줄
    assert loose["exact"] is False


def test_ad_signature_is_base64_hmac():
    import base64
    import hashlib
    import hmac

    expected = base64.b64encode(
        hmac.new(b"secret", b"1700000000000.POST./keywordstool", hashlib.sha256).digest()
    ).decode()
    assert keywords.ad_signature("secret", "1700000000000", "POST", "/keywordstool") == expected


def test_searchad_volume_without_keys_returns_none(monkeypatch):
    for name in (keywords.ENV_AD_KEY, keywords.ENV_AD_SECRET, keywords.ENV_AD_CUSTOMER):
        monkeypatch.delenv(name, raising=False)
    assert keywords.searchad_volume("여행 준비물") is None


def test_searchad_volume_with_keys_parses(monkeypatch):
    monkeypatch.setenv(keywords.ENV_AD_KEY, "key")
    monkeypatch.setenv(keywords.ENV_AD_SECRET, "secret")
    monkeypatch.setenv(keywords.ENV_AD_CUSTOMER, "123")

    sent: dict = {}

    def sender(url, body, headers, timeout):
        sent["url"] = url
        sent["body"] = body
        sent["headers"] = headers
        return '{"keywordList":[{"relKeyword":"여행 준비물","monthlyPcQcCnt":1000,"monthlyMobileQcCnt":4000}]}'

    data = keywords.searchad_volume("여행 준비물", sender=sender, now=1700000000)
    assert data["monthly"] == 5000
    assert sent["headers"]["X-Customer"] == "123"
    assert sent["headers"]["X-Timestamp"] == "1700000000000"
    assert sent["headers"]["X-Signature"]


def test_searchad_volume_survives_network_error(monkeypatch):
    def sender(*args, **kwargs):
        raise keywords.NetError("boom")

    data = keywords.searchad_volume("여행", credentials={"apiKey": "k", "secretKey": "s", "customerId": "c"}, sender=sender)
    assert data is None


def test_title_has_keyword_ignores_spacing_and_case():
    assert keywords.title_has_keyword("도쿄 12월 여행 준비물 5가지", "여행준비물")
    assert keywords.title_has_keyword("TOKYO eSIM 개통", "esim")
    assert not keywords.title_has_keyword("오사카 맛집", "도쿄")


def test_top_quality_averages_and_ratios():
    posts = [
        make_post("여행 준비물 총정리", chars=2000, images=6, tables=1),
        make_post("도쿄 여행 후기", chars=1000, images=2, published="2026-01-01 10:00"),
        make_post("깨진 글", chars=0, images=0, ok=False),
    ]
    now = keywords.datetime(2026, 12, 6, tzinfo=keywords.SEOUL)
    quality = keywords.top_quality(posts, "여행 준비물", now=now)
    assert quality["count"] == 2  # 실패한 글은 뺀다
    assert quality["avgChars"] == 1500.0
    assert quality["avgImages"] == 4.0
    assert quality["titleKeywordCount"] == 1
    assert quality["titleKeywordRatio"] == 0.5
    assert quality["recent30Count"] == 1
    assert quality["recent30Ratio"] == 0.5
    assert quality["posts"][1]["daysOld"] > 300


def test_document_pressure_grows_with_documents():
    values = [keywords.document_pressure(n) for n in (100, 1000, 10000, 100000, 1000000)]
    assert values == sorted(values)
    assert values[0] == 0.0 and values[-1] > 0.85
    assert keywords.document_pressure(None) == 0.5


def test_competition_and_golden_scores_direction():
    easy = keywords.top_quality([make_post("여행 준비물", chars=400, images=1, published="2024-01-01 10:00")], "여행 준비물")
    hard = keywords.top_quality(
        [make_post("여행 준비물", chars=3000, images=10, tables=2) for _ in range(5)], "여행 준비물"
    )
    easy_score = keywords.competition_score(500, easy)["score"]
    hard_score = keywords.competition_score(900000, hard)["score"]
    assert easy_score < hard_score
    assert keywords.golden_score(easy_score, None)["score"] > keywords.golden_score(hard_score, None)["score"]


def test_golden_score_uses_volume_when_known():
    without = keywords.golden_score(30, None)
    with_volume = keywords.golden_score(30, {"monthly": 20000, "pc": 5000, "mobile": 15000})
    assert without["score"] == 70
    assert with_volume["score"] > without["score"]
    assert with_volume["volumeScore"] == 100
    low = keywords.golden_score(30, {"monthly": 10, "pc": 5, "mobile": 5})
    assert low["score"] < without["score"]


def test_grade_thresholds():
    assert keywords.grade_of(90) == "황금키워드"
    assert keywords.grade_of(60) == "도전 가능"
    assert keywords.grade_of(45) == "경쟁 보통"
    assert keywords.grade_of(10) == "경쟁 치열"


def test_verify_keyword_offline_without_volume(monkeypatch):
    for name in (keywords.ENV_AD_KEY, keywords.ENV_AD_SECRET, keywords.ENV_AD_CUSTOMER):
        monkeypatch.delenv(name, raising=False)
    posts = [make_post("여행 준비물 정리", chars=900, images=2) for _ in range(3)]
    result = keywords.verify_keyword("여행 준비물", documents=12000, posts=posts, now=keywords.datetime(2026, 12, 6, tzinfo=keywords.SEOUL))
    assert result["ok"] is True and result["kind"] == "verify"
    assert result["documents"]["total"] == 12000
    assert result["volume"]["source"] == "none"
    assert 0 <= result["competition"]["score"] <= 100
    assert 0 <= result["goldenScore"] <= 100
    assert result["grade"] in {name for _, name in keywords.GRADES}
    text = "\n".join(result["reasons"])
    assert "문서 수 12,000개" in text
    assert "월 검색량 없음" in text


def test_verify_keyword_with_volume_adds_reason():
    posts = [make_post("여행 준비물", chars=600, images=1) for _ in range(2)]
    result = keywords.verify_keyword(
        "여행 준비물",
        documents=800,
        posts=posts,
        volume={"source": "searchad", "monthly": 9000, "pc": 2000, "mobile": 7000},
    )
    assert result["volume"]["monthly"] == 9000
    assert any("월 검색량 9,000회" in reason for reason in result["reasons"])


def test_verify_keyword_reads_search_results(monkeypatch):
    from components import research

    def fake_search(keyword, **kwargs):
        assert keyword == "여행 준비물"
        assert kwargs["count"] >= 10
        return {
            "source": "section.blog.naver.com",
            "keyword": keyword,
            "count": 10,
            "total": 4321,
            "items": [{"url": f"https://blog.naver.com/a/{n}"} for n in range(10)],
            "fallback": False,
        }

    def fake_posts(targets, **kwargs):
        assert len(targets) == 3
        return {"ok": True, "count": 3, "analyzed": 3, "posts": [make_post("여행 준비물", chars=700, images=2)] * 3}

    monkeypatch.setattr(research, "search_blogs", fake_search)
    monkeypatch.setattr(research, "analyze_posts", fake_posts)
    monkeypatch.setattr(keywords, "searchad_volume", lambda *a, **k: None)
    result = keywords.verify_keyword("여행 준비물", limit=3)
    assert result["documents"]["total"] == 4321
    assert result["top"]["count"] == 3


def test_verify_keyword_requires_keyword():
    try:
        keywords.verify_keyword("  ")
    except ValueError as error:
        assert "키워드" in str(error)
    else:  # pragma: no cover
        raise AssertionError("ValueError 가 필요합니다")


def test_verify_summary_lines():
    result = {
        "keyword": "여행 준비물",
        "grade": "도전 가능",
        "goldenScore": 64,
        "competition": {"score": 40},
        "reasons": ["문서 수 12,000개 — 상위 노출 여지가 있는 편"],
    }
    lines = keywords.verify_summary_lines(result)
    assert lines[0].startswith("[도전 가능]")
    assert "64/100" in lines[0]
    assert lines[1].startswith("- 문서 수")


def test_cli_keyword_verify(capsys, monkeypatch):
    def fake_expand(seeds, **kwargs):
        return {"ok": True, "seeds": list(seeds), "count": 0, "items": [], "keywords": []}

    def fake_verify(keyword, **kwargs):
        return {
            "ok": True,
            "kind": "verify",
            "keyword": keyword,
            "documents": {"total": 100},
            "volume": {"source": "none", "monthly": None},
            "top": {"count": 0},
            "competition": {"score": 30},
            "goldenScore": 70,
            "grade": "도전 가능",
            "reasons": ["문서 수 100개 — 상위 노출 여지가 있는 편"],
        }

    monkeypatch.setattr(keywords, "expand", fake_expand)
    monkeypatch.setattr(keywords, "verify_keyword", fake_verify)
    code = cli.main(["keyword", "여행 준비물", "--verify"])
    out = capsys.readouterr().out.strip()
    import json

    data = json.loads(out)
    assert code == 0
    assert data["verified"][0]["keyword"] == "여행 준비물"
    assert any("[도전 가능]" in line for line in data["text"])


def test_cli_keyword_verify_reports_failure(capsys, monkeypatch):
    from components import research

    monkeypatch.setattr(keywords, "expand", lambda seeds, **kwargs: {"ok": True, "seeds": list(seeds), "count": 0, "items": [], "keywords": []})

    def boom(keyword, **kwargs):
        raise research.SearchError("검색이 막혔습니다")

    monkeypatch.setattr(keywords, "verify_keyword", boom)
    code = cli.main(["keyword", "여행", "--verify"])
    out = capsys.readouterr().out.strip()
    import json

    data = json.loads(out)
    assert code == 1
    assert data["verifyErrors"][0]["error"] == "검색이 막혔습니다"


def test_document_pressure_capped_is_conservative():
    # 섹션 검색은 1,000건에서 잘린다 — 잘린 값은 '많음'으로 봐야 과대평가를 피한다
    assert keywords.document_pressure(1000, capped=True) > keywords.document_pressure(1000) * 2
    assert keywords.document_pressure(None) == 0.5


def test_verify_keyword_labels_capped_documents():
    posts = [make_post("여행 준비물", chars=900, images=2)]
    result = keywords.verify_keyword(
        "여행 준비물",
        documents=1000,
        capped=True,
        posts=posts,
        volume={"source": "none", "monthly": None},
    )
    assert result["documents"]["capped"] is True
    assert any("1,000개 이상" in reason and "잘려" in reason for reason in result["reasons"])


def test_verify_keyword_infers_cap_from_section_source(monkeypatch):
    from components import research

    monkeypatch.setattr(
        research,
        "search_blogs",
        lambda keyword, **kwargs: {
            "source": "section.blog.naver.com",
            "keyword": keyword,
            "count": 10,
            "total": 1000,
            "items": [{"url": "https://blog.naver.com/a/1"}],
            "fallback": False,
        },
    )
    monkeypatch.setattr(
        research,
        "analyze_posts",
        lambda targets, **kwargs: {"ok": True, "count": 1, "analyzed": 1, "posts": [make_post("여행", chars=500, images=1)]},
    )
    monkeypatch.setattr(keywords, "searchad_volume", lambda *a, **k: None)
    result = keywords.verify_keyword("여행", limit=1)
    assert result["documents"]["capped"] is True


def test_post_type_classifies_shape():
    assert keywords.post_type(2000, 2, 1) == "정보형"
    assert keywords.post_type(800, 8, 0) == "사진 후기형"
    assert keywords.post_type(300, 1, 0) == "짧은 일상형"
    assert keywords.post_type(1000, 3, 0) == "보통 글"


def test_top_quality_counts_types_and_reason():
    posts = [
        make_post("여행 준비물", chars=2000, images=2, tables=1),
        make_post("여행 준비물", chars=900, images=7),
    ]
    quality = keywords.top_quality(posts, "여행 준비물")
    assert quality["types"] == {"정보형": 1, "사진 후기형": 1}
    result = keywords.verify_keyword(
        "여행 준비물",
        documents=500,
        posts=posts,
        volume={"source": "none", "monthly": None},
    )
    assert any("상위 글 유형" in reason for reason in result["reasons"])
