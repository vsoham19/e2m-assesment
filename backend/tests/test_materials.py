import cv2
import pytest

from app.materials import (
    MATERIALS,
    TEXTURE_GENERATORS,
    ensure_textures,
    generate_textures,
    hex_to_lab,
)


def test_catalog_has_all_paints_and_textures_with_aliases():
    paints = [material for material in MATERIALS if material["category"] == "paint"]
    textures = [material for material in MATERIALS if material["category"] == "texture"]

    assert len(paints) == 15  # 14 fixed colours + paint_custom
    assert len(textures) == 6
    assert len({material["id"] for material in MATERIALS}) == 21

    for paint in paints:
        assert paint["id"] and paint["name"]
        assert paint.get("aliases")
        if paint["id"] == "paint_custom":
            assert paint.get("custom") is True
            assert "hex" not in paint
        else:
            assert paint["hex"].startswith("#") and len(paint["hex"]) == 7
    for texture in textures:
        assert texture["id"] in TEXTURE_GENERATORS
        assert texture["name"]
        assert texture.get("aliases")


def test_generate_textures_writes_tileable_png_files(tmp_path):
    paths = generate_textures(tmp_path)

    assert set(paths) == set(TEXTURE_GENERATORS)
    for material_id, path in paths.items():
        assert path.is_file()
        assert path.name == f"{material_id}.png"
        image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        assert image is not None
        assert image.shape == (256, 256, 3)
        assert image.dtype.name == "uint8"
        assert image.std() > 5


def test_generated_textures_are_deterministic(tmp_path):
    first = generate_textures(tmp_path / "first")
    second = generate_textures(tmp_path / "second")

    for material_id in TEXTURE_GENERATORS:
        first_image = cv2.imread(str(first[material_id]))
        second_image = cv2.imread(str(second[material_id]))
        assert (first_image == second_image).all()


def test_ensure_textures_only_generates_when_missing(tmp_path):
    directory = tmp_path / "textures"
    ensure_textures(directory)
    marker = directory / "texture_stone.png"
    mtime = marker.stat().st_mtime_ns

    ensure_textures(directory)

    assert marker.stat().st_mtime_ns == mtime


def test_hex_to_lab_maps_grey_to_zero_chroma():
    lightness, a, b = hex_to_lab("#808080")

    assert 50 < lightness < 56
    assert abs(a) < 0.5
    assert abs(b) < 0.5


def test_hex_to_lab_distinguishes_warm_and_cool_colours():
    _, warm_a, warm_b = hex_to_lab("#c46a4f")
    _, cool_a, cool_b = hex_to_lab("#7d97a6")

    assert warm_b > 10
    assert cool_b < -2
    assert warm_a > cool_a
