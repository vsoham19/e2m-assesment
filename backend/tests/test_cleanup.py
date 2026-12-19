import cv2
import numpy as np
import pytest

from app.cleanup import (
    CLEANUP_GRAIN_KEEP,
    DEFAULT_PAINT_CLEANUP,
    clean_lightness,
)
from app.geometry import region_mask
from app.materials import generate_textures, get_material, hex_to_lab
from app.render import render_design


@pytest.fixture(scope="module")
def textures_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("textures")
    generate_textures(directory)
    return directory


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def make_wall_scene(width=480, height=360, margin=20, seed=11):
    """Synthetic wall: smooth shading gradient, three dark medium blotches, fine grain."""
    rng = np.random.default_rng(seed)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    shading = 80.0 - 22.0 * xs / (width - 1) - 6.0 * ys / (height - 1)
    blotch = np.zeros((height, width), np.float32)
    core = np.zeros((height, width), bool)
    for cx, cy, amp, sigma in ((140, 120, 16.0, 14.0), (310, 170, 15.0, 16.0), (240, 285, 17.0, 12.0)):
        d2 = (xs - cx) ** 2 + (ys - cy) ** 2
        blotch += amp * np.exp(-d2 / (2 * sigma**2))
        core |= d2 <= (sigma * 0.5) ** 2
    noise = rng.normal(0, 1.6, (height, width)).astype(np.float32)
    lightness = np.clip(shading - blotch + noise, 2.0, 98.0).astype(np.float32)

    lab = np.dstack(
        [lightness, np.zeros_like(lightness), np.zeros_like(lightness)]
    ).astype(np.float32)
    bgr = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    photo = np.clip(np.rint(bgr * 255.0), 0, 255).astype(np.uint8)
    wall = {
        "id": "wall-1",
        "type": "wall",
        "points": rect(margin, margin, width - margin, height - margin),
    }
    return photo, wall, shading, core


def light_of(bgr_image):
    lab = cv2.cvtColor(bgr_image.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    return lab[..., 0], lab


def old_paint_output(photo, wall, material_id):
    """Frozen copy of the pre-cleanup paint path (L unchanged, a/b from paint)."""
    mask = region_mask(photo.shape[:2], wall["points"])
    base_lab = cv2.cvtColor(photo.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    result_lab = base_lab.copy()
    coverage = mask.astype(np.float32)
    alpha = cv2.GaussianBlur(coverage, (5, 5), 1.0) * coverage
    _, target_a, target_b = hex_to_lab(get_material(material_id)["hex"])
    ys, xs = np.nonzero(mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    current = result_lab[y0:y1, x0:x1]
    target = np.empty_like(current)
    target[..., 0] = current[..., 0]
    target[..., 1] = target_a
    target[..., 2] = target_b
    alpha3 = alpha[y0:y1, x0:x1, None]
    result_lab[y0:y1, x0:x1] = current * (1.0 - alpha3) + target * alpha3
    rendered = cv2.cvtColor(result_lab, cv2.COLOR_LAB2BGR)
    converted = np.clip(np.rint(rendered * 255.0), 0, 255).astype(np.uint8)
    output = photo.copy()
    output[mask] = converted[mask]
    return output


def test_clean_lightness_at_zero_returns_input_exactly():
    lightness = np.linspace(0, 100, 64 * 48, dtype=np.float32).reshape(48, 64)

    assert clean_lightness(lightness, 0) is lightness
    assert np.array_equal(clean_lightness(lightness, 0), lightness)


def test_zero_strength_render_equals_old_paint_output_exactly(textures_dir):
    photo, wall, _shading, _core = make_wall_scene()

    out_zero = render_design(
        photo, [wall], {"wall-1": "paint_warm_white"}, textures_dir, paint_cleanup=0
    )

    assert np.array_equal(out_zero, old_paint_output(photo, wall, "paint_warm_white"))
    assert np.array_equal(
        out_zero,
        render_design(
            photo, [wall], {"wall-1": "paint_warm_white"}, textures_dir, paint_cleanup=0
        ),
    )


def test_cleanup_100_reduces_blotch_contrast_and_keeps_shading_and_grain(textures_dir):
    photo, wall, shading, core = make_wall_scene()
    mask = region_mask(photo.shape[:2], wall["points"])
    blotch_core = mask & core

    out_100 = render_design(
        photo, [wall], {"wall-1": "paint_warm_white"}, textures_dir, paint_cleanup=100
    )

    l_in, _ = light_of(photo)
    l_out, _ = light_of(out_100)

    before = abs(float((l_in[blotch_core] - shading[blotch_core]).mean()))
    after = abs(float((l_out[blotch_core] - shading[blotch_core]).mean()))
    reduction = 1.0 - after / before
    assert before > 10.0
    assert reduction >= 0.60, f"blotch contrast reduced by only {reduction:.1%}"

    # Large-scale shading: compare heavily blurred lightness inside the wall.
    inner = (slice(40, 320), slice(40, 440))
    low_in = cv2.GaussianBlur(l_in, (0, 0), 24.0)[inner]
    low_out = cv2.GaussianBlur(l_out, (0, 0), 24.0)[inner]
    correlation = float(np.corrcoef(low_in.ravel(), low_out.ravel())[0, 1])
    assert correlation > 0.95, f"shading correlation only {correlation:.4f}"

    # A little fine grain survives so the wall does not look flat.
    detail_in = l_in[inner] - cv2.GaussianBlur(l_in, (0, 0), 1.5)[inner]
    detail_out = l_out[inner] - cv2.GaussianBlur(l_out, (0, 0), 1.5)[inner]
    grain_ratio = float(detail_out.std() / detail_in.std())
    assert grain_ratio > 0.25
    assert grain_ratio < 0.95
    assert CLEANUP_GRAIN_KEEP == pytest.approx(0.6)


def test_cleanup_preserves_pixels_outside_the_mask_exactly(textures_dir):
    photo, wall, _shading, _core = make_wall_scene()
    mask = region_mask(photo.shape[:2], wall["points"])

    for strength in (0, DEFAULT_PAINT_CLEANUP, 100):
        out = render_design(
            photo, [wall], {"wall-1": "paint_sage"}, textures_dir, paint_cleanup=strength
        )
        assert np.array_equal(out[~mask], photo[~mask])
        assert not np.array_equal(out[mask], photo[mask])


def test_default_cleanup_strength_is_sixty_percent(textures_dir):
    photo, wall, _shading, _core = make_wall_scene()

    default_out = render_design(photo, [wall], {"wall-1": "paint_sage"}, textures_dir)
    sixty_out = render_design(
        photo, [wall], {"wall-1": "paint_sage"}, textures_dir, paint_cleanup=60
    )

    assert DEFAULT_PAINT_CLEANUP == 60
    assert np.array_equal(default_out, sixty_out)


def test_stronger_cleanup_removes_more_blotch_contrast(textures_dir):
    photo, wall, shading, core = make_wall_scene()
    mask = region_mask(photo.shape[:2], wall["points"])
    blotch_core = mask & core
    l_in, _ = light_of(photo)
    before = abs(float((l_in[blotch_core] - shading[blotch_core]).mean()))

    contrasts = []
    for strength in (30, 60, 100):
        out = render_design(
            photo, [wall], {"wall-1": "paint_warm_white"}, textures_dir, paint_cleanup=strength
        )
        l_out, _ = light_of(out)
        contrasts.append(abs(float((l_out[blotch_core] - shading[blotch_core]).mean())) / before)

    assert contrasts[0] > contrasts[1] > contrasts[2]
    assert contrasts[2] < 0.40


def test_cleanup_does_not_change_texture_rendering(textures_dir):
    photo, wall, _shading, _core = make_wall_scene()

    out_zero = render_design(
        photo, [wall], {"wall-1": "texture_stone"}, textures_dir, paint_cleanup=0
    )
    out_full = render_design(
        photo, [wall], {"wall-1": "texture_stone"}, textures_dir, paint_cleanup=100
    )

    assert np.array_equal(out_zero, out_full)
