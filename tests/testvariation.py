"""서식 변주 — 글마다 다른 벌이 나오는지, 값이 유효한지."""

from __future__ import annotations

import pytest

from components.content.variation import Profile, spread


def testvalid() -> None:
    profile = Profile()
    assert profile.font in Profile.FONTS
    assert profile.body in Profile.SIZES
    assert profile.line in Profile.LINES
    assert profile.card in Profile.CARDS
    assert profile.head == "fs19"  # 소제목(인용구) 기본 크기


def testoption() -> None:
    profiles = [Profile.random(seed=index) for index in range(24)]
    counts = spread(profiles)
    for font in Profile.FONTS:
        assert counts.get(f"font={font}", 0) >= 2, counts
    assert counts.get("body=fs15", 0) and counts.get("body=fs16", 0)
    lines = {profile.line for profile in profiles}
    assert len(lines) >= 3, lines
    # 좌/우 배치는 스마트에디터가 썸네일을 버려(2026-12-10 실측) 고르지 않는다
    layouts = {profile.card for profile in profiles}
    assert layouts == {"largeimage"}, layouts


def testpicked() -> None:
    profile = Profile(card="imageleft")  # 예전에 만든 문서·수동 지정은 그대로 둔다
    assert profile.card == "imageleft"
    assert Profile.PICK == ("largeimage",)
    assert "imageleft" not in Profile.PICK


def testprofile() -> None:
    base = Profile.random(seed=1)
    same = Profile(font=base.font, body=base.body, ink=base.ink,
                        line=base.line, card=base.card)
    other = Profile.random(seed=1, avoid=[same])
    assert other.key != base.key


def testrejected() -> None:
    with pytest.raises(ValueError):
        Profile(font="comicsans")
    with pytest.raises(ValueError):
        Profile(line="line9")
    with pytest.raises(ValueError):
        Profile(card="video")


def testsize() -> None:
    profile = Profile(font="nanummyeongjo", body="fs16", ink="#222222")
    body = profile.sheet()
    assert body["fontFamily"] == "nanummyeongjo"
    assert body["fontSizeCode"] == "fs16"
    assert body["color"] == "#222222"
    assert "bold" not in body
    heading = profile.heading()
    assert heading["bold"] is True and heading["fontSizeCode"] == "fs19"
    assert profile.describe().startswith("nanummyeongjo")
    assert profile.dump()["font"] == "nanummyeongjo"
