"""서식 변주 — 글마다 다른 벌이 나오는지, 값이 유효한지."""

from __future__ import annotations

import pytest

from components.content.variation import StyleProfile, spread


def testdefaultsarevalid() -> None:
    profile = StyleProfile()
    assert profile.font in StyleProfile.FONTS
    assert profile.bodysize in StyleProfile.BODYSIZES
    assert profile.linelayout in StyleProfile.LINELAYOUTS
    assert profile.oglayout in StyleProfile.OGLAYOUTS
    assert profile.headingsize == "fs19"  # 소제목(인용구) 기본 크기


def testrandomspreadsacrossoptions() -> None:
    profiles = [StyleProfile.random(seed=index) for index in range(24)]
    counts = spread(profiles)
    for font in StyleProfile.FONTS:
        assert counts.get(f"font={font}", 0) >= 2, counts
    assert counts.get("bodysize=fs15", 0) and counts.get("bodysize=fs16", 0)
    lines = {profile.linelayout for profile in profiles}
    assert len(lines) >= 3, lines
    # 좌/우 배치는 스마트에디터가 썸네일을 버려(2026-12-10 실측) 고르지 않는다
    layouts = {profile.oglayout for profile in profiles}
    assert layouts == {"largeimage"}, layouts


def testsidelayoutsstillvalidbutneverpicked() -> None:
    profile = StyleProfile(oglayout="imageleft")  # 예전에 만든 문서·수동 지정은 그대로 둔다
    assert profile.oglayout == "imageleft"
    assert StyleProfile.OGPICK == ("largeimage",)
    assert "imageleft" not in StyleProfile.OGPICK


def testavoidskipsrecentprofile() -> None:
    base = StyleProfile.random(seed=1)
    same = StyleProfile(font=base.font, bodysize=base.bodysize, textcolor=base.textcolor,
                        linelayout=base.linelayout, oglayout=base.oglayout)
    other = StyleProfile.random(seed=1, avoid=[same])
    assert other.key != base.key


def testinvalidvaluerejected() -> None:
    with pytest.raises(ValueError):
        StyleProfile(font="comicsans")
    with pytest.raises(ValueError):
        StyleProfile(linelayout="line9")
    with pytest.raises(ValueError):
        StyleProfile(oglayout="video")


def teststylescarryfontandsize() -> None:
    profile = StyleProfile(font="nanummyeongjo", bodysize="fs16", textcolor="#222222")
    body = profile.textstyle()
    assert body["fontFamily"] == "nanummyeongjo"
    assert body["fontSizeCode"] == "fs16"
    assert body["color"] == "#222222"
    assert "bold" not in body
    heading = profile.headingstyle()
    assert heading["bold"] is True and heading["fontSizeCode"] == "fs19"
    assert profile.describe().startswith("nanummyeongjo")
    assert profile.todict()["font"] == "nanummyeongjo"
