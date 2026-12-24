"""글마다 서식 한 벌 — 같은 뼈대를 매번 똑같이 찍지 않게 한다.

발행하는 글이 전부 ``nanumsquare + #333d4b + fs16 + line5 + largeimage`` 로 같으면,
본문이 달라도 "같은 틀로 찍어낸 글"이라는 신호가 된다. 이 모듈은 **한 글에 한 벌**을
뽑아 서체·본문 크기·글자색·구분선·링크카드 배치를 바꾼다.

* 글 안에서는 한 벌로 통일한다 — 한 글에서 서체가 문단마다 바뀌는 것이 더 이상하다.
* 소제목(인용구) 크기는 ``fs19`` 로 고정한다. 발행 전 ``audit`` 이 소제목을 알아보는
  기준이라(굵은 fs19 인용구) 여기까지 흔들면 품질 검사가 오탐한다.
* ``seed`` 를 주면 같은 벌이 다시 나온다 — 테스트·재현용.

    >>> profile = StyleProfile.random(seed=7)
    >>> profile.font in StyleProfile.FONTS
    True
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from typing import Any, ClassVar, Sequence


FONTS: tuple[str, ...] = ("nanumgothic", "nanumsquare", "nanummyeongjo")
BODYSIZES: tuple[str, ...] = ("fs15", "fs16")
TEXTCOLORS: tuple[str, ...] = ("#333d4b", "#333333", "#2f2f2f", "#222222")
LINELAYOUTS: tuple[str, ...] = ("line1", "line2", "line3", "line4", "line5")
OGLAYOUTS: tuple[str, ...] = ("largeimage", "imageleft", "imageright")
#: 실제로 골라 쓰는 배치. 스마트에디터는 좌/우 배치(imageleft·imageright)를 받아는 주지만
#: 썸네일을 버리고 글자만 남긴다 — 그림 없는 카드가 되어 largeimage 로 고정한다.
#: (2026-12-10 집 PC 실측: 같은 링크·같은 서명으로 largeimage 는 높이 382px·이미지 450×270,
#:  imageleft·imageright 는 높이 112px·<img> 없음. 그래도 레이아웃 값 자체는 보존됨.)
OGPICK: tuple[str, ...] = ("largeimage",)


@dataclass(frozen=True)
class StyleProfile:
    """한 글의 서식 — 서체·본문 크기·글자색·구분선·링크카드 배치."""

    FONTS: ClassVar[tuple[str, ...]] = FONTS
    BODYSIZES: ClassVar[tuple[str, ...]] = BODYSIZES
    TEXTCOLORS: ClassVar[tuple[str, ...]] = TEXTCOLORS
    LINELAYOUTS: ClassVar[tuple[str, ...]] = LINELAYOUTS
    OGLAYOUTS: ClassVar[tuple[str, ...]] = OGLAYOUTS
    OGPICK: ClassVar[tuple[str, ...]] = OGPICK

    font: str = "nanumgothic"
    bodysize: str = "fs15"
    textcolor: str = "#333333"
    linelayout: str = "line5"
    oglayout: str = "largeimage"
    headingsize: str = "fs19"  # 소제목(인용구) 기본 크기

    def __post_init__(self) -> None:
        if self.font not in self.FONTS:
            raise ValueError(f"font 는 {', '.join(self.FONTS)} 중 하나입니다: {self.font!r}")
        if self.bodysize not in self.BODYSIZES:
            raise ValueError(f"bodysize 는 {', '.join(self.BODYSIZES)} 중 하나입니다: {self.bodysize!r}")
        if self.linelayout not in self.LINELAYOUTS:
            raise ValueError(f"linelayout 은 {', '.join(self.LINELAYOUTS)} 중 하나입니다: {self.linelayout!r}")
        if self.oglayout not in self.OGLAYOUTS:
            raise ValueError(f"oglayout 은 {', '.join(self.OGLAYOUTS)} 중 하나입니다: {self.oglayout!r}")

    # -- 뽑기 --------------------------------------------------------------
    @classmethod
    def random(cls, rng: random.Random | None = None, *, seed: int | None = None,
               avoid: Sequence["StyleProfile"] | None = None) -> "StyleProfile":
        """한 벌 뽑기 — 직전 글들과 같은 조합이 나오면 다시 뽑는다."""
        rng = rng or random.Random(seed)
        avoidkeys = {p.key for p in (avoid or [])}
        for unused in range(64):
            profile = cls(
                font=rng.choice(cls.FONTS),
                bodysize=rng.choice(cls.BODYSIZES),
                textcolor=rng.choice(cls.TEXTCOLORS),
                linelayout=rng.choice(cls.LINELAYOUTS),
                oglayout=rng.choice(cls.OGPICK),
                headingsize="fs19",
            )
            if profile.key not in avoidkeys:
                return profile
        return profile

    @property
    def key(self) -> str:
        return f"{self.font}|{self.bodysize}|{self.textcolor}|{self.linelayout}|{self.oglayout}"

    # -- 문서에 쓰기 --------------------------------------------------------
    def textstyle(self, size: str | None = None, bold: bool = False) -> dict[str, Any]:
        style: dict[str, Any] = {
            "fontFamily": self.font,
            "fontSizeCode": size or self.bodysize,
            "color": self.textcolor,
        }
        if bold:
            style["bold"] = True
        return style

    def headingstyle(self) -> dict[str, Any]:
        return {
            "fontFamily": self.font,
            "fontSizeCode": self.headingsize,
            "color": self.textcolor,
            "bold": True,
        }

    def todict(self) -> dict[str, Any]:
        return asdict(self)

    def describe(self) -> str:
        return (f"{self.font} · {self.bodysize} · {self.textcolor} · "
                f"{self.linelayout} · {self.oglayout}")


def spread(profiles: Sequence[StyleProfile]) -> dict[str, int]:
    """여러 글의 서식이 얼마나 퍼졌는지(검증용) — 값별 개수."""
    out: dict[str, int] = {}
    for profile in profiles:
        for name in ("font", "bodysize", "linelayout", "oglayout"):
            key = f"{name}={getattr(profile, name)}"
            out[key] = out.get(key, 0) + 1
    return out
