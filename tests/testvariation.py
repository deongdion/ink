"""서식 변주 — 글마다 다른 벌이 나오는지, 값이 유효한지."""

from __future__ import annotations

import pytest

from components.content.variation import StyleProfile, spread


def test_defaults_are_valid() -> None:
    profile = StyleProfile()
    assert profile.font in StyleProfile.FONTS
    assert profile.body_size in StyleProfile.BODY_SIZES
    assert profile.line_layout in StyleProfile.LINE_LAYOUTS
    assert profile.og_layout in StyleProfile.OG_LAYOUTS
    assert profile.heading_size == "fs19"  # 소제목(인용구) 기본 크기


def test_random_spreads_across_options() -> None:
    profiles = [StyleProfile.random(seed=index) for index in range(24)]
    counts = spread(profiles)
    for font in StyleProfile.FONTS:
        assert counts.get(f"font={font}", 0) >= 2, counts
    assert counts.get("body_size=fs15", 0) and counts.get("body_size=fs16", 0)
    lines = {profile.line_layout for profile in profiles}
    assert len(lines) >= 3, lines
    # 좌/우 배치는 스마트에디터가 썸네일을 버려(2026-12-10 실측) 고르지 않는다
    layouts = {profile.og_layout for profile in profiles}
    assert layouts == {"large_image"}, layouts


def test_side_layouts_still_valid_but_never_picked() -> None:
    profile = StyleProfile(og_layout="image_left")  # 예전에 만든 문서·수동 지정은 그대로 둔다
    assert profile.og_layout == "image_left"
    assert StyleProfile.OG_PICK == ("large_image",)
    assert "image_left" not in StyleProfile.OG_PICK


def test_avoid_skips_recent_profile() -> None:
    base = StyleProfile.random(seed=1)
    same = StyleProfile(font=base.font, body_size=base.body_size, text_color=base.text_color,
                        line_layout=base.line_layout, og_layout=base.og_layout)
    other = StyleProfile.random(seed=1, avoid=[same])
    assert other.key != base.key


def test_invalid_value_rejected() -> None:
    with pytest.raises(ValueError):
        StyleProfile(font="comicsans")
    with pytest.raises(ValueError):
        StyleProfile(line_layout="line9")
    with pytest.raises(ValueError):
        StyleProfile(og_layout="video")


def test_styles_carry_font_and_size() -> None:
    profile = StyleProfile(font="nanummyeongjo", body_size="fs16", text_color="#222222")
    body = profile.text_style()
    assert body["fontFamily"] == "nanummyeongjo"
    assert body["fontSizeCode"] == "fs16"
    assert body["color"] == "#222222"
    assert "bold" not in body
    heading = profile.heading_style()
    assert heading["bold"] is True and heading["fontSizeCode"] == "fs19"
    assert profile.describe().startswith("nanummyeongjo")
    assert profile.to_dict()["font"] == "nanummyeongjo"
