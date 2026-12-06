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
            "숙소 콘센트 수가 적은 경우가 있어 3구 멀티탭이 의외로 유용하다.",
        ],
        "tables": [[["항목", "확인 포인트"]]],
        "images": [{"url": "a.png"}],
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


def test_summary_lines_mentions_verdict():
    lines = audit.summary_lines(audit.audit(_content()))
    assert lines and "품질 진단" in lines[0]
