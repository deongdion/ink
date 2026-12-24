from __future__ import annotations

from components.content import tables


def testinformation() -> None:
    rows = tables.normalize([["a", "b"], ["c", "d"]])
    assert rows == [["a", "b"], ["c", "d"]]


def testcontact() -> None:
    # 첫 칸만 있고 값 칸이 빈 행은 표에 둘 이유가 없다 (build.py 와 같은 규칙)
    assert tables.normalize([["a", "b"], ["c"]]) is None


def testbusiness() -> None:
    rows = tables.normalize([["이름", "값"], ["가", "1"], ["나", "확인 필요"], ["다", "2"]])
    assert rows == [["이름", "값"], ["가", "1"], ["다", "2"]]


def testonline() -> None:
    assert tables.normalize([["a", "b"]]) is None
    assert tables.normalize([["a"], ["b"]]) is None
    assert tables.normalize("nope") is None


def testmark() -> None:
    text = "앞 문단\n\n| 항목 | 값 |\n| --- | --- |\n| 무게 | 1kg |\n| 가격 | 1000원 |\n\n뒤 문단"
    rest, found = tables.markdown(text)
    assert "|" not in rest
    assert "앞 문단" in rest and "뒤 문단" in rest
    assert found == [[["항목", "값"], ["무게", "1kg"], ["가격", "1000원"]]]


def testsentence() -> None:
    rest, found = tables.markdown("a | b 는 표가 아니다")
    assert rest == "a | b 는 표가 아니다"
    assert found == []


def testheader() -> None:
    table = tables.component("SE-table-1", [["항목", "값"], ["무게", "1kg"]])
    assert table["@ctype"] == "table"
    assert table["columnCount"] == 2
    first = table["rows"][0]["cells"][0]
    assert first["backgroundColor"] == tables.HEADER
    assert first["width"] == 50
    assert first["value"][0]["nodes"][0]["style"]["bold"] is True


def testcolor() -> None:
    table = tables.component(
        "SE-t",
        [["항목", "값"], ["무게", "1kg"]],
        shade="#f0f2f3",
        head="#333d4b",
        body="#4e5968",
    )
    assert table["rows"][0]["cells"][0]["backgroundColor"] == "#f0f2f3"
    assert table["rows"][0]["cells"][0]["value"][0]["nodes"][0]["style"]["color"] == "#333d4b"
    assert table["rows"][1]["cells"][1]["value"][0]["nodes"][0]["style"]["color"] == "#4e5968"


def testline() -> None:
    box = tables.box(
        "SE-box",
        "안내",
        [{"text": "전화", "url": "tel:0200000000"}, {"text": "예약", "url": "https://example.com"}],
    )
    assert box["columnCount"] == 1
    assert box["rows"][0]["cells"][0]["backgroundColor"] == tables.HEADER
    body = box["rows"][1]["cells"][0]["value"]
    assert body[0]["nodes"][0]["link"]["url"] == "tel:0200000000"
    assert body[1]["nodes"][0]["link"]["@ctype"] == "urlLink"


def testservices() -> None:
    table = tables.component("SE-t", [["항목", "값"], ["무게", "1kg"]])
    assert tables.grid(table) == [["항목", "값"], ["무게", "1kg"]]


def testsome() -> None:
    table = tables.blank("SE-b")
    assert table["columnCount"] == 3
    assert len(table["rows"]) == 3
