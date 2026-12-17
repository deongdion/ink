from __future__ import annotations

from components import audit


def _content(**overrides):
    base = {
        "title": "겨울 일본 여행 준비물, 출국 전 꼭 확인할 5가지",
        "texts": [
            "겨울 일본 여행 준비물은 결론부터 정리하면 방한용품·상비약·충전기 세 묶음이다.\n"
            "도쿄 12월 평균 기온은 5도 안팎이고, 오사카는 7도 정도지만 아침저녁 바람이 강해 체감은 더 낮다.\n"
            "그래서 짐을 쌀 때는 부피보다 겹쳐 입기 좋은 옷이 유리하다. "
            "이 글은 실제 12월 출국 경험을 기준으로, 현지에서 사면 비싸거나 구하기 어려운 것만 골라 정리했다.\n"
            "가방 무게를 줄이면서도 추위와 컨디션 관리에 필요한 것들을 우선순위대로 담았다.",
            "방한용품 체크리스트",
            "첫째, 방한용품이다. 목도리와 장갑은 현지에서 사면 비싸니 가져가는 편이 낫다.\n"
            "내복은 히트텍 1~2벌이면 충분하고, 양말은 두꺼운 것 두 켤레를 챙긴다.\n"
            "귀마개는 겨울철 야외 일정이 있다면 필수에 가깝다.\n"
            "우산은 접이식보다 현지 편의점 우산이 가볍고 저렴한 경우가 많다.",
            "상비약 체크리스트",
            "둘째, 상비약이다. 감기약과 소화제는 일본 약국에서도 살 수 있지만 성분 표기가 낯설다.\n"
            "평소 먹던 처방약은 영문 처방전을 함께 준비한다.\n"
            "밴드와 연고, 체온계는 작은 파우치에 모아 두면 찾기 쉽다.\n"
            "멀미약은 비행기와 버스 이동이 많은 일정이면 챙긴다.",
            "충전기와 보조배터리",
            "마지막으로 충전기와 보조배터리다. 기내 반입 규정상 100Wh 이하만 가능하다.\n"
            "일본 콘센트는 110V라 돼지코를 준비하고, 멀티 충전기는 하나로 통일한다.\n"
            "보조배터리는 기내 선반이 아니라 좌석 아래 가방에 넣어야 한다.\n"
            "숙소 콘센트 수가 적은 경우가 있어 3구 멀티탭이 의외로 유용하다.\n"
            "여러분은 일본 여행에서 꼭 챙기는 준비물이 있나요?",
        ],
        "tables": [[["항목", "확인 포인트"]]],
        "images": [{"url": "a.png"}],
        "links": ["https://blog.naver.com/deongdion/224508095558"],
        "hashtags": ["일본여행", "여행준비물"],
    }
    base.update(overrides)
    return base


def test_audit_passes_a_well_formed_post():
    result = audit.audit(_content(), keyword="겨울 일본 여행 준비물")
    assert result["ok"] is True
    assert result["verdict"] == "pass"
    assert result["score"] >= 80
    assert result["stats"]["images"] == 1


def test_audit_flags_missing_title_and_short_body():
    result = audit.audit({"title": "", "texts": ["짧은 글"]})
    names = {issue["name"] for issue in result["issues"]}
    assert result["ok"] is False
    assert "title" in names
    assert "body_length" in names


def test_audit_flags_keyword_not_in_title_and_clickbait():
    result = audit.audit(_content(title="충격! 무조건 알아야 할 여행 팁", texts=["본문만 있는 글"] * 3),
                         keyword="겨울 일본 여행 준비물")
    names = {issue["name"] for issue in result["issues"]}
    assert "keyword_in_title" in names
    assert "clickbait" in names


def test_audit_reads_document_title_component():
    document = {
        "document": {
            "components": [
                {"@ctype": "documentTitle", "title": [{"@ctype": "paragraph", "nodes": [{"value": "항공권 싸게 사는 법 5가지"}]}]},
                {"@ctype": "text", "value": [{"nodes": [{"value": "항공권 싸게 사는 법은 결론부터 다르다."}]}]},
                {"@ctype": "image", "src": "a.png"},
            ]
        }
    }
    result = audit.audit(document=document, keyword="항공권 싸게 사는 법")
    assert result["title"] == "항공권 싸게 사는 법 5가지"
    assert result["stats"]["images"] == 1


def _paragraph(text, *, size="fs16", bold=False):
    style = {"fontFamily": "nanumsquare", "fontSizeCode": size, "color": "#333d4b"}
    if bold:
        style["bold"] = True
    return {"@ctype": "paragraph", "nodes": [{"@ctype": "textNode", "value": text, "style": style}]}


def _section_heading(text):
    """v3/v4 발행 글의 소제목 모양 — 구분선 + 인용구(굵게)."""
    return [
        {"@ctype": "horizontalLine", "layout": "line5", "align": "center"},
        {"@ctype": "quotation", "layout": "default", "align": "center", "value": [_paragraph(text, size="fs19", bold=True)]},
    ]


def test_audit_counts_quotation_headings_as_sections():
    components = [
        {"@ctype": "documentTitle", "title": [_paragraph("겨울 일본 여행 준비물, 출국 전 꼭 확인할 5가지")]},
        {"@ctype": "text", "value": [
            _paragraph("겨울 일본 여행 준비물은 결론부터 정리하면 방한용품·상비약·충전기 세 쌍이다."),
            _paragraph("실제 12월 출국 경험을 기준으로, 현지에서 사면 비싸거나 구하기 어려운 것만 골라 정리했다."),
        ]},
        {"@ctype": "image", "src": "a.png"},
    ]
    for heading, body in [
        ("비행기 안에서 정리할 것", "첫째, 방한용품이다. 목도리와 장갑은 현지에서 사면 비싸니 가져가는 편이 낫다."),
        ("숙소에서 확인할 것", "둘째, 상비약이다. 감기약과 소화제는 일본 약국에서도 살 수 있지만 성분 표기가 낯설다."),
        ("돌아오기 전에 확인할 것", "마지막으로 충전기와 보조배터리다. 기내 반입 규정상 100Wh 이하만 가능하다."),
    ]:
        components += _section_heading(heading)
        components.append({"@ctype": "text", "value": [_paragraph(body + " 현지 사정에 따라 다를 수 있으니 출발 전에 한 번 더 확인한다.")]})
    for _ in range(4):
        filler = "\n".join(["일본 12월 날씨는 서울과 비슷하지만 바람이 강해 체감 온도가 낮다."] * 3)
        components.append({"@ctype": "text", "value": [_paragraph(filler)]})

    result = audit.audit(document={"document": {"components": components}}, keyword="겨울 일본 여행 준비물")
    assert result["stats"]["sections"] == 3
    structure = next(check for check in result["checks"] if check["name"] == "structure")
    assert structure["ok"] is True
    # 내부링크·마지막 질문은 새 기본값이라 여기서는 빠져 있다(감점만). 구조 판정만 본다.
    assert result["score"] >= 80


def test_audit_ignores_long_quotation_as_body_quote():
    long_quote = (
        "이 문장은 인용문이다. 소제목이 아니라 본문에서 인용한 긴 문장이므로 소제목으로 세면 안 된다. "
        "구분선 뒤에 와도 길면 인용문이다."
    )
    document = {
        "document": {
            "components": [
                {"@ctype": "documentTitle", "title": [_paragraph("겨울 일본 여행 준비물 5가지")]},
                {"@ctype": "horizontalLine", "layout": "line5"},
                {"@ctype": "quotation", "value": [_paragraph(long_quote)]},
                {"@ctype": "text", "value": [_paragraph("본문입니다.")]},
            ]
        }
    }
    result = audit.audit(document=document)
    assert result["stats"]["sections"] == 0


def test_summary_lines_mentions_verdict():
    lines = audit.summary_lines(audit.audit(_content()))
    assert lines and "품질 진단" in lines[0]


def test_audit_blocks_external_link_phone_and_hidden() -> None:
    result = audit.audit(_content(
        texts=["외부 안내는 https://example.com/guide 에서 확인한다.", "문의는 02-1234-5678 로 한다. 끝."],
        links=["https://example.com/guide"],
        images=[{"url": "https://postfiles.pstatic.net/x.png"}],
    ))
    names = {issue["name"] for issue in result["issues"]}
    assert "external_links" in names
    assert "phone_number" in names
    assert "hidden_elements" in names
    assert result["ok"] is False


def test_audit_counts_internal_link_and_closing_question() -> None:
    result = audit.audit(_content())
    stats = result["stats"]
    assert stats["internalLinks"] == 1 and stats["externalLinks"] == 0
    closing = next(check for check in result["checks"] if check["name"] == "closing_question")
    assert closing["ok"] is True


def test_audit_phone_patterns() -> None:
    for text in ("문의 02-1234-5678", "예약 070-7178-5599", "대표 1588-7967", "010.1234.5678"):
        result = audit.audit({"title": "문의 안내", "texts": [text]})
        names = {issue["name"] for issue in result["issues"]}
        assert "phone_number" in names, text
    for text in ("2026-12-16 발권", "1,000엔", "3,140엔", "100-240V"):
        result = audit.audit({"title": "일본 면세 환급", "texts": [text]})
        names = {issue["name"] for issue in result["issues"]}
        assert "phone_number" not in names, text
