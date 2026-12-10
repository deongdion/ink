"""사진 후처리 — 지문·규격·메타가 실제로 달라지는지."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from components import image_sanitize as images


@pytest.fixture()
def sources(tmp_path: Path) -> list[Path]:
    """서로 다른 작은 원본 3장 — 생성 이미지 대신 쓴다."""
    out = []
    for index, color in enumerate(((30, 40, 60), (200, 120, 60), (90, 160, 120))):
        path = tmp_path / f"src_{index}.png"
        image = Image.new("RGB", (360, 300), color)
        draw = ImageDraw.Draw(image)
        # 평면 색만 있으면 회전·리사이즈 뒤에도 "같은 픽셀"이 많다 — 결이 있는 배경을 쓴다
        for y in range(300):
            shade = tuple(min(255, channel + int(y * 0.35)) for channel in color)
            draw.line([(0, y), (360, y)], fill=shade)
        draw.ellipse([40 + index * 20, 30, 220, 210], fill=(250, 245, 230))
        draw.rectangle([60, 120, 300, 240], outline=(20, 20, 20), width=5)
        draw.text((30, 260), f"sample {index} 0123456789", fill=(255, 255, 255))
        noise = Image.effect_noise((360, 300), 18).convert("L")
        image = Image.blend(image, Image.merge("RGB", (noise, noise, noise)), 0.08)
        image.save(path)
        out.append(path)
    return out


def test_natural_filename_patterns() -> None:
    rng = random.Random(1)
    names = set()
    for index in range(40):
        device = images.pick_device(rng)
        name = images.natural_name(device, images.session_time(rng), rng)
        names.add(name.split("_")[0] if name.startswith("IMG_") is False else "IMG_")
        assert name.endswith(".jpg")
        assert "cp" not in name and "d10" not in name
    assert "IMG_" in names or "DSC" in names


def test_sanitize_changes_pixels_and_adds_camera_exif(sources: list[Path], tmp_path: Path) -> None:
    result = images.sanitize_file(sources[0], tmp_path / "out", kind="body", seed=3)
    distance = images.pixel_distance(sources[0], result.path)
    assert distance["changed_ratio"] > 0.5, distance
    assert distance["mean_abs"] > 1.0, distance
    exif = images.read_exif(result.path)
    assert exif["Make"] and exif["Model"]
    assert exif["DateTimeOriginal"]
    assert exif["gps"] is False
    assert result.exif_tags >= 5
    with Image.open(result.path) as image:
        assert image.format == "JPEG"
        assert image.size == (result.width, result.height)
    assert result.width != result.height  # 본문은 정사각 고정이 아니다


def test_thumbnail_stays_square(sources: list[Path], tmp_path: Path) -> None:
    result = images.sanitize_file(sources[0], tmp_path / "thumb", kind="thumb", seed=5)
    assert abs(result.width - result.height) <= 0, (result.width, result.height)
    assert 990 <= result.width <= 1090


def test_three_runs_differ_in_name_size_and_metadata(sources: list[Path], tmp_path: Path) -> None:
    runs = [images.sanitize_post(sources, tmp_path / f"run{index}", thumb_index=0, seed=20 + index)
            for index in range(3)]
    names = [image.name for run in runs for image in run]
    assert len(set(names)) == len(names), names
    devices = {(run[0].device, run[0].taken_at) for run in runs}
    assert len(devices) == 3
    sizes = {(image.width, image.height) for run in runs for image in run[1:]}
    assert len(sizes) == 6, sizes
    # 같은 원본이라도 회전·크롭·노이즈·재인코딩이 달라 픽셀이 달라진다
    luma = [images.strippable_signature(image.path)["luma_mean"] for run in runs for image in run]
    assert len({round(value, 2) for value in luma}) == len(luma), luma
    hashes = [images.strippable_signature(image.path)["ahash"] for run in runs for image in run]
    distances = [images.hamming(hashes[0], other) for other in hashes[1:]]
    assert max(distances) >= 2, distances


def test_post_keeps_one_device_and_one_session(sources: list[Path], tmp_path: Path) -> None:
    results = images.sanitize_post(sources, tmp_path / "session", thumb_index=0, seed=9)
    assert len(results) == 3
    makes = {images.read_exif(item.path)["Make"] for item in results}
    models = {images.read_exif(item.path)["Model"] for item in results}
    assert len(makes) == 1 and len(models) == 1
    dates = sorted(images.read_exif(item.path)["DateTimeOriginal"] for item in results)
    assert dates[0] <= dates[-1]
    assert len({item.taken_at[:10] for item in results}) == 1


def test_ratio_pool_varies(tmp_path: Path, sources: list[Path]) -> None:
    rng = random.Random(4)
    ratios = [images.target_size("body", rng, key) for key in images.BODY_SIZES]
    for (width, height), key in zip(ratios, images.BODY_SIZES):
        expect_w, expect_h = images.BODY_SIZES[key]
        assert abs(width - expect_w) <= 12 and abs(height - expect_h) <= 12
        assert abs(width / height - expect_w / expect_h) < 0.05


def test_exif_fallback_without_piexif(sources: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """piexif 가 없는 환경에서도 EXIF 를 직접 써서 붙인다."""
    monkeypatch.setattr(images, "piexif", None)
    result = images.sanitize_file(sources[0], tmp_path / "fallback", kind="body", seed=8)
    exif = images.read_exif(result.path)
    assert exif["Make"] and exif["Model"]
    assert exif["DateTimeOriginal"]
    assert exif["gps"] is False
    assert result.exif_tags >= 5


def test_seed_is_reproducible(sources: list[Path], tmp_path: Path) -> None:
    first = images.sanitize_post(sources, tmp_path / "a", thumb_index=0, seed=77)
    second = images.sanitize_post(sources, tmp_path / "b", thumb_index=0, seed=77)
    assert [item.name for item in first] == [item.name for item in second]
    assert [item.width for item in first] == [item.width for item in second]
