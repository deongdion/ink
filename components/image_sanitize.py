"""사진 후처리 — 생성 이미지의 AI 지문·고정 규격·메타 흔적을 지운다.

발행하는 사진은 대부분 이미지 생성기로 만든 것이라, 사람이 찍거나 저장한 사진과
다른 흔적이 남는다. 이 모듈은 그 흔적을 **한 장 단위**로 지우고, 사람 사진처럼
보이는 이름·해상도·EXIF 를 붙인다.

파이프라인(순서가 중요하다 — 지문 파괴는 픽셀을 실제로 건드려야 한다)::

    1. 미세 회전      ±0.2~0.7도 (expand 후 잘라내 검은 모서리를 남기지 않는다)
    2. 가장자리 크롭  0.5~1.2% (회전·리사이즈 격자 흔적을 함께 걷어낸다)
    3. 리사이즈       비율별 목표 크기 ± 수 픽셀
    4. 색 변조        밝기·대비·채도·선명도 ±2~5%
    5. 가우시안 노이즈 σ1.5~3.0 (육안 무영향)
    6. JPEG 2단 재인코딩  quality 86~94 → 다시 저장 88~94 (4:2:0/4:2:2 섞음)
    7. EXIF 주입      기종·촬영시각·조리개·초점거리 (GPS 없음, Orientation 1)

이름·해상도·촬영시각은 **한 글 안에서 같은 기기·같은 촬영 세션**으로 묶는다
(:func:`sanitize_post`). 사진마다 기종이 바뀌면 그 자체가 자동 생성의 흔적이다.

CLI::

    python3 -m components.image_sanitize --in a.png --out out/ --kind body
    python3 -m components.image_sanitize --in thumb.png --out out/ --kind thumb --seed 7
    python3 -m components.image_sanitize --report out/IMG_4821.jpg
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import struct
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from PIL import Image, ImageEnhance, ImageFilter
from PIL.Image import Image as PILImage

try:  # piexif 가 있으면 그걸로 쓴다 — 없으면 아래 순수 struct 작성기로 간다
    import piexif  # type: ignore
except Exception:  # noqa: BLE001 - 선택 의존성
    piexif = None  # type: ignore

try:
    import numpy as np  # type: ignore
except Exception:  # noqa: BLE001 - 선택 의존성
    np = None  # type: ignore


# ---------------------------------------------------------------------------
# 기기 · 이름 · 촬영시각
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Device:
    """사진기에 찍힌 것처럼 보이는 한 대 — 이름 규칙과 EXIF 가 여기서 나온다."""

    make: str
    model: str
    lens: str
    patterns: tuple[str, ...]
    iso: tuple[int, ...] = (100, 200, 400, 800)
    fnum: tuple[int, ...] = (18, 20, 28, 35, 40, 56)  # f/1.8 … f/4.0 (x10)
    focal: tuple[int, ...] = (24, 28, 35, 50)  # mm
    exposure: tuple[tuple[int, int], ...] = ((1, 60), (1, 125), (1, 250), (1, 500))


DEVICES: tuple[Device, ...] = (
    Device("Apple", "iPhone 15 Pro", "iPhone 15 Pro back triple camera 6.765mm f/1.78",
           ("IMG_{n4}.jpg",), iso=(64, 100, 200), fnum=(17, 18, 22), focal=(24, 26, 35)),
    Device("Apple", "iPhone 14", "iPhone 14 back dual wide camera 5.7mm f/1.5",
           ("IMG_{n4}.jpg",), iso=(50, 100, 160), fnum=(15, 16, 24), focal=(24, 26)),
    Device("samsung", "SM-S918N", "Samsung Galaxy S23 Ultra Rear Wide Camera",
           ("{ymd}_{hms}.jpg", "IMG_{n4}.jpg"), iso=(50, 100, 200, 400), fnum=(17, 18, 22),
           focal=(23, 24, 69)),
    Device("samsung", "SM-G991N", "Samsung Galaxy S21 Rear Wide Camera",
           ("{ymd}_{hms}.jpg",), iso=(50, 100, 250), fnum=(18, 20), focal=(24, 26)),
    Device("Google", "Pixel 8 Pro", "Pixel 8 Pro back camera 6.9mm f/1.68",
           ("PXL_{ymd}_{hms}{n3}.jpg",), iso=(21, 44, 100), fnum=(17, 18), focal=(24, 25)),
    Device("SONY", "ILCE-6400", "E PZ 16-50mm F3.5-5.6 OSS",
           ("DSC{n4}.jpg",), iso=(100, 200, 400, 800), fnum=(35, 40, 45, 56),
           focal=(16, 24, 35, 50), exposure=((1, 80), (1, 125), (1, 200), (1, 320))),
    Device("Canon", "Canon EOS 850D", "EF-S18-55mm f/4-5.6 IS STM",
           ("IMG_{n4}.jpg",), iso=(100, 200, 400), fnum=(40, 45, 56),
           focal=(18, 24, 35, 55), exposure=((1, 100), (1, 160), (1, 250), (1, 400))),
    Device("NIKON CORPORATION", "NIKON Z 50", "NIKKOR Z DX 16-50mm f/3.5-6.3 VR",
           ("DSC_{n4}.jpg",), iso=(100, 200, 320, 640), fnum=(35, 45, 63),
           focal=(16, 24, 35, 50), exposure=((1, 100), (1, 200), (1, 320))),
    Device("FUJIFILM", "X-T30 II", "XF18-55mmF2.8-4 R LM OI",
           ("DSCF{n4}.jpg",), iso=(160, 200, 320), fnum=(28, 35, 40),
           focal=(18, 23, 35, 55), exposure=((1, 120), (1, 250), (1, 500))),
)


def pick_device(rng: random.Random | None = None) -> Device:
    """한 글에 쓸 기기 하나 — 휴대폰이 조금 더 자주 나온다."""
    rng = rng or random.Random()
    phones = [d for d in DEVICES if d.make.lower() in ("apple", "samsung", "google")]
    pool = phones + phones + list(DEVICES)  # 휴대폰 가중
    return rng.choice(pool)


def natural_name(device: Device, when: datetime, rng: random.Random | None = None) -> str:
    """촬영 파일명 — ``IMG_4821.jpg`` · ``20261210_132411.jpg`` · ``DSC03912.jpg``.

    기기마다 쓰는 규칙이 다르므로 같은 글 안에서는 기기 하나로 통일한다.
    """
    rng = rng or random.Random()
    pattern = rng.choice(device.patterns)
    return pattern.format(
        n4=f"{rng.randint(1000, 9999)}",
        n3=f"{rng.randint(100, 999)}",
        ymd=when.strftime("%Y%m%d"),
        hms=when.strftime("%H%M%S"),
    )


def session_time(rng: random.Random | None = None, *, now: datetime | None = None,
                 days: tuple[int, int] = (1, 7)) -> datetime:
    """최근 1~7일 안의 촬영 시각 — 분·초까지 흩뜨린다."""
    rng = rng or random.Random()
    now = now or datetime.now()
    back = rng.randint(*days)
    base = now - timedelta(days=back)
    base = base.replace(hour=rng.randint(7, 21), minute=rng.randint(0, 59),
                        second=rng.randint(0, 59), microsecond=0)
    return base


# ---------------------------------------------------------------------------
# EXIF
# ---------------------------------------------------------------------------


def _rational(value: int, denominator: int = 1) -> tuple[int, int]:
    return (int(value), int(denominator))


def camera_exif(device: Device, when: datetime, rng: random.Random | None = None,
                *, software: str | None = None) -> bytes:
    """실제 카메라가 쓰는 태그만 — GPS 는 넣지 않는다."""
    rng = rng or random.Random()
    stamp = when.strftime("%Y:%m:%d %H:%M:%S")
    exif_ifd = {
        "DateTimeOriginal": stamp,
        "DateTimeDigitized": stamp,
        "ExposureTime": _rational(1, rng.choice(device.exposure)[1]),
        "FNumber": _rational(rng.choice(device.fnum), 10),
        "ISOSpeedRatings": int(rng.choice(device.iso)),
        "FocalLength": _rational(rng.choice(device.focal), 1),
        "LensModel": device.lens,
        "ExifVersion": "0231",
        "ColorSpace": 1,
        "PixelXDimension": None,
        "PixelYDimension": None,
    }
    if piexif is not None:
        zeroth: dict[int, Any] = {
            piexif.ImageIFD.Make: device.make.encode(),
            piexif.ImageIFD.Model: device.model.encode(),
            piexif.ImageIFD.Orientation: 1,
            piexif.ImageIFD.DateTime: stamp.encode(),
            piexif.ImageIFD.ResolutionUnit: 2,
            piexif.ImageIFD.XResolution: (72, 1),
            piexif.ImageIFD.YResolution: (72, 1),
        }
        if software:
            zeroth[piexif.ImageIFD.Software] = software.encode()
        exif: dict[int, Any] = {
            piexif.ExifIFD.DateTimeOriginal: stamp.encode(),
            piexif.ExifIFD.DateTimeDigitized: stamp.encode(),
            piexif.ExifIFD.ExposureTime: exif_ifd["ExposureTime"],
            piexif.ExifIFD.FNumber: exif_ifd["FNumber"],
            piexif.ExifIFD.ISOSpeedRatings: exif_ifd["ISOSpeedRatings"],
            piexif.ExifIFD.FocalLength: exif_ifd["FocalLength"],
            piexif.ExifIFD.LensModel: device.lens.encode(),
            piexif.ExifIFD.ExifVersion: b"0231",
            piexif.ExifIFD.ColorSpace: 1,
        }
        return piexif.dump({"0th": zeroth, "Exif": exif, "1st": {}, "GPS": {}})
    return _exif_bytes(device, stamp, exif_ifd)


def _exif_bytes(device: Device, stamp: str, values: Mapping[str, Any]) -> bytes:
    """piexif 없이 만드는 최소 TIFF/EXIF (APP1 본문).

    태그: Make(0x010F)·Model(0x0110)·Orientation(0x0112)·DateTime(0x0132)·
    ExifIFDPointer(0x8769) → DateTimeOriginal(0x9003)·ExposureTime(0x829A)·
    FNumber(0x829D)·ISOSpeedRatings(0x8827)·FocalLength(0x920A)·LensModel(0xA434).
    """
    entries0: list[tuple[int, int, int, bytes]] = [
        (0x010F, 2, len(device.make) + 1, device.make.encode() + b"\x00"),
        (0x0110, 2, len(device.model) + 1, device.model.encode() + b"\x00"),
        (0x0112, 3, 1, struct.pack("<H", 1)),
        (0x0132, 2, 20, stamp.encode() + b"\x00"),
    ]
    entries_e: list[tuple[int, int, int, bytes]] = [
        (0x9003, 2, 20, stamp.encode() + b"\x00"),
        (0x829A, 5, 1, struct.pack("<II", *values["ExposureTime"])),
        (0x829D, 5, 1, struct.pack("<II", *values["FNumber"])),
        (0x8827, 3, 1, struct.pack("<H", int(values["ISOSpeedRatings"]))),
        (0x920A, 5, 1, struct.pack("<II", *values["FocalLength"])),
        (0xA434, 2, len(device.lens) + 1, device.lens.encode() + b"\x00"),
    ]
    return _tiff_with_ifds(entries0, entries_e)


def _ifd_size(entries: list[tuple[int, int, int, bytes]]) -> int:
    return 2 + 12 * len(entries) + 4


def _ifd_data_size(entries: list[tuple[int, int, int, bytes]]) -> int:
    """4바이트를 넘는 값을 IFD 뒤에 붙일 때의 길이(짝수 맞춤 포함)."""
    total = 0
    for _tag, _typ, _count, data in entries:
        if len(data) > 4:
            total += len(data) + (len(data) % 2)
    return total


def _emit_ifd(entries: list[tuple[int, int, int, bytes]], *, start: int,
              data_start: int) -> bytes:
    """한 IFD 를 ``start`` 위치에 놓을 때의 바이트(값은 data_start 부터 이어 붙인다)."""
    out = struct.pack("<H", len(entries))
    extra = b""
    cursor = data_start
    for tag, typ, count, data in entries:
        if len(data) > 4:
            out += struct.pack("<HHI", tag, typ, count) + struct.pack("<I", cursor)
            extra += data
            cursor += len(data)
            if len(data) % 2:
                extra += b"\x00"
                cursor += 1
        else:
            out += struct.pack("<HHI", tag, typ, count) + data.ljust(4, b"\x00")
    out += b"\x00\x00\x00\x00"
    return out + extra


def _tiff_with_ifds(zeroth: list[tuple[int, int, int, bytes]],
                    exif: list[tuple[int, int, int, bytes]]) -> bytes:
    """작은 TIFF 작성기 — 0th IFD 안에 Exif IFD 포인터를 넣는다."""
    zeroth = sorted(zeroth, key=lambda item: item[0])
    exif = sorted(exif, key=lambda item: item[0])
    # Exif IFD 위치를 먼저 계산하고 포인터를 0th IFD 에 끼워 넣는다
    zeroth_after = sorted(zeroth + [(0x8769, 4, 1, b"\x00\x00\x00\x00")], key=lambda item: item[0])
    ifd0_start = 8
    ifd0_data = ifd0_start + _ifd_size(zeroth_after)
    ifd0_data_size = _ifd_data_size(zeroth_after)
    exif_start = ifd0_data + ifd0_data_size
    exif_data = exif_start + _ifd_size(exif)
    pointer = struct.pack("<I", exif_start)
    zeroth_final = [(tag, typ, count, pointer if tag == 0x8769 else data)
                    for tag, typ, count, data in zeroth_after]
    header = b"II\x2a\x00" + struct.pack("<I", ifd0_start)
    return (header
            + _emit_ifd(zeroth_final, start=ifd0_start, data_start=ifd0_data)
            + _emit_ifd(exif, start=exif_start, data_start=exif_data))


# ---------------------------------------------------------------------------
# 크기
# ---------------------------------------------------------------------------

#: 본문 사진 비율 — 실제 카메라·휴대폰이 쓰는 값과 그 해상도
BODY_SIZES: dict[str, tuple[int, int]] = {
    "4:3": (1200, 900),
    "16:9": (1280, 720),
    "3:2": (1200, 800),
    "4:5": (1080, 1350),
}
THUMB_SIZES: tuple[tuple[int, int], ...] = ((1000, 1000), (1080, 1080), (1000, 1000))


def target_size(kind: str = "body", rng: random.Random | None = None,
                ratio: str | None = None) -> tuple[int, int]:
    """비율별 목표 크기 + 몇 픽셀 흔들기(같은 값이 반복되지 않게).

    썸네일은 정사각을 유지해야 목록에서 잘리지 않으므로 가로·세로에 같은 값을 더한다.
    """
    rng = rng or random.Random()
    if kind == "thumb":
        w, h = rng.choice(THUMB_SIZES)
        jitter = rng.randint(-8, 8)
        return max(320, w + jitter), max(320, h + jitter)
    key = ratio or rng.choice(list(BODY_SIZES))
    w, h = BODY_SIZES[key]
    return max(320, w + rng.randint(-12, 12)), max(320, h + rng.randint(-12, 12))


# ---------------------------------------------------------------------------
# 지문 파괴 파이프라인
# ---------------------------------------------------------------------------


def _to_rgb(image: Image.Image) -> Image.Image:
    if image.mode in ("RGBA", "LA", "P"):
        base = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        base.paste(rgba, mask=rgba.split()[-1])
        return base
    return image.convert("RGB")


def _micro_rotate(image: Image.Image, rng: random.Random) -> tuple[Image.Image, float]:
    """±0.2~0.7도 — expand 로 돌린 뒤 잘라 검은 모서리를 남기지 않는다."""
    angle = rng.uniform(0.2, 0.7) * rng.choice((-1, 1))
    w, h = image.size
    rotated = image.rotate(angle, resample=Image.BICUBIC, expand=True)
    rw, rh = rotated.size
    # 회전으로 생긴 빈 삼각형을 걷어낼 만큼만 안쪽으로
    inset = math.ceil(max(rw - w, rh - h) / 2) + 2
    left = (rw - w) // 2
    top = (rh - h) // 2
    return rotated.crop((left + inset, top + inset, left + w - inset, top + h - inset)), angle


def _edge_crop(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    frac = rng.uniform(0.005, 0.012)
    dx = max(1, int(w * frac))
    dy = max(1, int(h * frac))
    return image.crop((dx, dy, w - dx, h - dy))


def _color_shift(image: Image.Image, rng: random.Random) -> Image.Image:
    out = image
    for enhancer, low, high in (
        (ImageEnhance.Brightness, 0.97, 1.03),
        (ImageEnhance.Contrast, 0.97, 1.03),
        (ImageEnhance.Color, 0.98, 1.02),
        (ImageEnhance.Sharpness, 0.95, 1.05),
    ):
        out = enhancer(out).enhance(rng.uniform(low, high))
    return out


def _gaussian_noise(image: Image.Image, rng: random.Random, sigma: float | None = None) -> Image.Image:
    sigma = sigma if sigma is not None else rng.uniform(1.5, 3.0)
    if np is not None:
        arr = np.asarray(image, dtype=np.float32)
        noise = np.random.default_rng(rng.randrange(2**32)).normal(0.0, sigma, arr.shape)
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, "RGB")
    # numpy 가 없으면 PIL 로 같은 효과(약한 blur + 차이)를 낸다
    noise_layer = Image.effect_noise(image.size, sigma * 2.2).convert("L")
    return Image.blend(image, Image.merge("RGB", (noise_layer, noise_layer, noise_layer)), 0.02)


def _exif_payload(exif: bytes | None) -> bytes:
    """Pillow ``save(exif=...)`` 에는 ``Exif\\0\\0`` 머리말이 붙은 것을 넘긴다."""
    if not exif:
        return b""
    return exif if exif.startswith(b"Exif\x00\x00") else b"Exif\x00\x00" + exif


def _jpeg_twice(image: Image.Image, rng: random.Random, tmp_dir: Path | None = None,
                exif: bytes | None = None) -> tuple[Image.Image, bytes, int, int]:
    """quality 86~94 로 한 번, 다시 88~94 로 한 번 — 격자·블록 흔적을 섞는다."""
    q1 = rng.randint(86, 94)
    q2 = rng.randint(88, 94)
    subsampling = rng.choice((2, 2, 1))  # 4:2:0 위주, 가끔 4:2:2
    tmp_dir = tmp_dir or Path(os.environ.get("TMPDIR", "/tmp"))
    tmp = tmp_dir / f".sanitize_{os.getpid()}_{rng.randrange(10**6)}.jpg"
    try:
        image.save(tmp, "JPEG", quality=q1, subsampling=subsampling, optimize=False)
        with Image.open(tmp) as again:
            again.load()
            first = again.convert("RGB")
        tmp.unlink(missing_ok=True)
        from io import BytesIO
        buf = BytesIO()
        first.save(buf, "JPEG", quality=q2, subsampling=subsampling, optimize=False,
                   exif=_exif_payload(exif))
        return first, buf.getvalue(), q1, q2
    finally:
        tmp.unlink(missing_ok=True)


def _cover(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """비율을 지키며 목표 크기로 — 남는 쪽은 가운데를 남기고 조금 흔든다."""
    w, h = image.size
    tw, th = size
    scale = max(tw / w, th / h)
    resized = image.resize((max(tw, int(w * scale) + 1), max(th, int(h * scale) + 1)),
                           Image.LANCZOS)
    rw, rh = resized.size
    left = (rw - tw) // 2
    top = (rh - th) // 2
    return resized.crop((left, top, left + tw, top + th))


@dataclass
class SanitizedImage:
    """한 장 처리 결과 — 로그·검증에 그대로 남길 수 있는 값."""

    path: str
    name: str
    width: int
    height: int
    bytes: int
    device: str
    taken_at: str
    quality: tuple[int, int]
    rotation: float
    crop: tuple[int, int]
    noise_sigma: float
    exif_tags: int
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sanitize_file(
    src: str | Path,
    out_dir: str | Path | None = None,
    *,
    kind: str = "body",
    seed: int | None = None,
    rng: random.Random | None = None,
    device: Device | None = None,
    when: datetime | None = None,
    ratio: str | None = None,
    name: str | None = None,
    quality: tuple[int, int] | None = None,
    write_exif: bool = True,
) -> SanitizedImage:
    """사진 한 장을 지문 없이 다시 굽는다 → :class:`SanitizedImage`."""
    rng = rng or random.Random(seed)
    src = Path(src)
    device = device or pick_device(rng)
    when = when or session_time(rng)
    with Image.open(src) as opened:
        opened.load()
        image = _to_rgb(opened)
    orig = image.size
    rotated, angle = _micro_rotate(image, rng)
    cropped = _edge_crop(rotated, rng)
    size = target_size(kind, rng, ratio)
    scaled = _cover(cropped, size)
    shifted = _color_shift(scaled, rng)
    sigma = rng.uniform(1.5, 3.0)
    noisy = _gaussian_noise(shifted, rng, sigma)
    exif = camera_exif(device, when, rng, software=rng.choice((None, None, "Adobe Lightroom 13.2"))) if write_exif else None
    tmp_dir = Path(out_dir) if out_dir else src.parent
    tmp_dir.mkdir(parents=True, exist_ok=True)
    final_image, data, q1, q2 = _jpeg_twice(noisy, rng, tmp_dir=tmp_dir, exif=exif)
    if quality:
        q1, q2 = quality
        from io import BytesIO
        buf = BytesIO()
        final_image.save(buf, "JPEG", quality=q2, subsampling=2, exif=_exif_payload(exif))
        data = buf.getvalue()
    folder = Path(out_dir) if out_dir else src.parent
    folder.mkdir(parents=True, exist_ok=True)
    filename = name or natural_name(device, when, rng)
    if not filename.lower().endswith((".jpg", ".jpeg")):
        filename += ".jpg"
    out_path = folder / filename
    # 같은 이름이 이미 있으면 이름 규칙을 유지한 채 숫자만 올린다
    stem, suffix = out_path.stem, out_path.suffix
    bump = 1
    while out_path.exists():
        out_path = folder / f"{stem}_{bump}{suffix}"
        bump += 1
    out_path.write_bytes(data)
    tags = count_exif(out_path)
    return SanitizedImage(
        path=str(out_path),
        name=out_path.name,
        width=final_image.size[0],
        height=final_image.size[1],
        bytes=len(data),
        device=f"{device.make} {device.model}",
        taken_at=when.strftime("%Y-%m-%d %H:%M:%S"),
        quality=(q1, q2),
        rotation=round(angle, 2),
        crop=(orig[0] - cropped.size[0], orig[1] - cropped.size[1]),
        noise_sigma=round(sigma, 2),
        exif_tags=tags,
        extra={"source": str(src), "source_size": list(orig), "ratio": ratio or ""},
    )


def sanitize_post(
    items: Sequence[str | Path | Mapping[str, Any]],
    out_dir: str | Path,
    *,
    thumb_index: int = 0,
    seed: int | None = None,
    ratios: Sequence[str] | None = None,
    kinds: Sequence[str] | None = None,
) -> list[SanitizedImage]:
    """한 글의 사진 묶음 — **같은 기기·같은 촬영 세션**으로 이름·EXIF·시각을 맞춘다.

    ``items`` 는 경로 목록이거나 ``{"path": ..., "kind": ...}`` 목록이다.
    ``thumb_index`` 자리만 1:1 썸네일 규격으로 굽는다.
    """
    if isinstance(items, (str, Path)):  # 실수로 한 장만 넘겼을 때
        items = [items]
    rng = random.Random(seed)
    device = pick_device(rng)
    base_time = session_time(rng)
    ratio_pool = list(ratios) if ratios else list(BODY_SIZES)
    rng.shuffle(ratio_pool)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[SanitizedImage] = []
    stamp = base_time
    for index, item in enumerate(items):
        if isinstance(item, Mapping):
            src = item.get("path") or item.get("src")
            kind = str(item.get("kind") or ("thumb" if index == thumb_index else "body"))
            ratio = item.get("ratio")
        else:
            src = item
            kind = "thumb" if index == thumb_index else "body"
            ratio = None
        if kind != "thumb":
            ratio = ratio or ratio_pool[index % len(ratio_pool)]
        # 촬영 시각은 세션 안에서 몇 분씩 뒤로 — 찍은 순서대로 흐른다
        if index:
            stamp = stamp + timedelta(minutes=rng.randint(1, 6), seconds=rng.randint(0, 59))
        when = stamp
        image = sanitize_file(src, out_dir, kind=kind, rng=rng, device=device,
                              when=when, ratio=ratio)
        results.append(image)
    return results


def count_exif(path: str | Path) -> int:
    """이 파일에 실린 EXIF 태그 수(0 이면 촬영 정보 없음)."""
    try:
        with Image.open(path) as image:
            data = image.getexif()
            total = sum(1 for _ in data)
            for ifd in (0x8769, 0x8825):
                try:
                    total += sum(1 for _ in data.get_ifd(ifd))
                except Exception:  # noqa: BLE001
                    pass
            return int(total)
    except Exception:  # noqa: BLE001
        return 0


def _readable(value: Any) -> Any:
    """EXIF 값 → JSON 에 넣을 수 있는 값(분수는 ``1/250`` 꼴)."""
    if isinstance(value, bytes):
        return value.decode(errors="replace").strip("\x00").strip()
    numerator = getattr(value, "numerator", None)
    denominator = getattr(value, "denominator", None)
    if numerator is not None and denominator is not None:
        return f"{numerator}/{denominator}"
    if isinstance(value, (str, int, float)) or value is None:
        return value
    return str(value)


def read_exif(path: str | Path) -> dict[str, Any]:
    """검증용 — 사람이 읽을 수 있는 태그만."""
    with Image.open(path) as image:
        exif = image.getexif()
        out: dict[str, Any] = {}
        names = {0x010F: "Make", 0x0110: "Model", 0x0112: "Orientation", 0x0132: "DateTime",
                 0x0131: "Software", 0x010E: "ImageDescription"}
        for tag, value in exif.items():
            if tag in names:
                out[names[tag]] = _readable(value)
        try:
            sub = exif.get_ifd(0x8769)
        except Exception:  # noqa: BLE001
            sub = {}
        sub_names = {0x9003: "DateTimeOriginal", 0x9004: "DateTimeDigitized",
                     0x829A: "ExposureTime", 0x829D: "FNumber", 0x8827: "ISO",
                     0x920A: "FocalLength", 0xA434: "LensModel", 0xA002: "PixelXDimension",
                     0xA003: "PixelYDimension"}
        for tag, value in sub.items():
            if tag in sub_names:
                out[sub_names[tag]] = _readable(value)
        out["size"] = list(image.size)
        out["format"] = image.format
        out["gps"] = bool(exif.get(0x8825))
    return out


# ---------------------------------------------------------------------------
# 비교(테스트·검증)
# ---------------------------------------------------------------------------


def pixel_distance(a: str | Path, b: str | Path) -> dict[str, float]:
    """두 사진이 실제로 다른가 — 평균 절대차·다른 픽셀 비율·히스토그램 거리."""
    with Image.open(a) as ia, Image.open(b) as ib:
        a_img = _to_rgb(ia).resize((256, 256), Image.BILINEAR)
        b_img = _to_rgb(ib).resize((256, 256), Image.BILINEAR)
    if np is not None:
        arr_a = np.asarray(a_img, dtype=np.float32)
        arr_b = np.asarray(b_img, dtype=np.float32)
        diff = np.abs(arr_a - arr_b)
        changed = float((diff.max(axis=2) > 2).mean())
        return {
            "mean_abs": float(diff.mean()),
            "p99_abs": float(np.percentile(diff, 99)),
            "changed_ratio": changed,
        }
    # numpy 없이: 히스토그램 차이
    hist_a = a_img.histogram()
    hist_b = b_img.histogram()
    total = sum(abs(x - y) for x, y in zip(hist_a, hist_b)) / max(1, sum(hist_a))
    return {"mean_abs": float("nan"), "p99_abs": float("nan"), "changed_ratio": total}


def strippable_signature(path: str | Path) -> dict[str, Any]:
    """파일 지문 — 이름·크기·해상도·EXIF·픽셀 통계를 한 번에(비교용)."""
    with Image.open(path) as image:
        rgb = _to_rgb(image).resize((128, 128), Image.BILINEAR)
    arr = np.asarray(rgb, dtype=np.float32) if np is not None else None
    info = read_exif(path)
    info["file"] = Path(path).name
    info["bytes"] = Path(path).stat().st_size
    info["mtime"] = datetime.fromtimestamp(Path(path).stat().st_mtime).isoformat(timespec="seconds")
    if arr is not None:
        gray = arr.mean(axis=2)
        info["luma_mean"] = round(float(gray.mean()), 3)
        info["luma_std"] = round(float(gray.std()), 3)
        # 8x8 저주파 지문(평균 해시) — 두 사진이 같은 틀인지 보는 값
        small = np.asarray(rgb.convert("L") if hasattr(rgb, "convert") else rgb, dtype=np.float32)
        if small.ndim == 3:
            small = small.mean(axis=2)
        info["ahash"] = _average_hash(small)
    return info


def _average_hash(gray: Any, size: int = 8) -> str:
    if np is None:
        return ""
    h, w = gray.shape
    blocks = []
    for row in range(size):
        for col in range(size):
            block = gray[row * h // size:(row + 1) * h // size,
                         col * w // size:(col + 1) * w // size]
            blocks.append(float(block.mean()))
    threshold = sum(blocks) / len(blocks)
    return "".join("1" if value > threshold else "0" for value in blocks)


def hamming(a: str, b: str) -> int:
    return sum(1 for x, y in zip(a, b) if x != y) + abs(len(a) - len(b))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image_sanitize",
                                     description="사진 지문·규격·메타 후처리")
    parser.add_argument("--in", dest="sources", action="append", default=[],
                        help="입력 사진(여러 번 줄 수 있다)")
    parser.add_argument("--out", default=".", help="출력 폴더")
    parser.add_argument("--kind", default="body", choices=("body", "thumb"))
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--report", default=None, help="이 파일의 지문만 출력")
    args = parser.parse_args(argv)
    if args.report:
        print(json.dumps(strippable_signature(args.report), ensure_ascii=False, indent=1))
        return 0
    if not args.sources:
        parser.error("--in 이 필요합니다")
    rows = []
    if args.kind == "thumb" or len(args.sources) == 1:
        for index, src in enumerate(args.sources):
            rows.append(sanitize_file(src, args.out, kind=args.kind,
                                      seed=None if args.seed is None else args.seed + index).to_dict())
    else:
        rows = [item.to_dict() for item in sanitize_post(args.sources, args.out, seed=args.seed)]
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
