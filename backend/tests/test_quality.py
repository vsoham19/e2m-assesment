import cv2
import numpy as np
import pytest

from app.quality import (
    BLUR_VARIANCE_THRESHOLD,
    BRIGHT_MEAN_BRIGHTNESS,
    DARK_MEAN_BRIGHTNESS,
    MESSAGE_BLURRY,
    MESSAGE_TOO_BRIGHT,
    MESSAGE_TOO_DARK,
    MESSAGE_TOO_SMALL,
    STATUS_OK,
    STATUS_REJECT,
    STATUS_WARN,
    WARN_LONG_SIDE_PX,
    assess_image,
    low_resolution_message,
)


def make_sharp(width=1600, height=1200, seed=42):
    rng = np.random.default_rng(seed)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    image = np.empty((height, width, 3), dtype=np.float32)
    image[..., 0] = 120 + 40 * xs / width
    image[..., 1] = 130 + 30 * ys / height
    image[..., 2] = 140 + 20 * (xs + ys) / (width + height)
    image[
        int(height * 0.25) : int(height * 0.6), int(width * 0.25) : int(width * 0.55)
    ] = (60, 70, 90)
    for x in range(40, width, 64):
        image[:, x : x + 2] *= 0.9
    for y in range(40, height, 64):
        image[y : y + 2, :] *= 0.9
    image += rng.normal(0, 14, (height, width, 1)).astype(np.float32)
    return np.clip(image, 0, 255).astype(np.uint8)


def make_noisy(width=1600, height=1200, mean=128.0, sigma=9.0, seed=7):
    rng = np.random.default_rng(seed)
    image = mean + rng.normal(0, sigma, (height, width, 3))
    return np.clip(image, 0, 255).astype(np.uint8)


def test_sharp_image_passes():
    result = assess_image(make_sharp(1600, 1200))

    assert result["status"] == STATUS_OK
    assert result["messages"] == []
    metrics = result["metrics"]
    assert metrics["width"] == 1600
    assert metrics["height"] == 1200
    assert metrics["longest_side_px"] == 1600
    assert metrics["shortest_side_px"] == 1200
    assert metrics["blur_variance"] >= BLUR_VARIANCE_THRESHOLD
    assert DARK_MEAN_BRIGHTNESS < metrics["mean_brightness"] < BRIGHT_MEAN_BRIGHTNESS


def test_heavily_blurred_copy_warns_about_blur():
    sharp = make_sharp(1600, 1200)
    blurred = cv2.GaussianBlur(sharp, (0, 0), sigmaX=10.0, sigmaY=10.0)

    result = assess_image(blurred)

    assert result["status"] == STATUS_WARN
    assert result["messages"] == [MESSAGE_BLURRY]
    assert result["metrics"]["blur_variance"] < BLUR_VARIANCE_THRESHOLD


def test_300x200_image_is_rejected():
    result = assess_image(make_noisy(300, 200))

    assert result["status"] == STATUS_REJECT
    assert result["messages"] == [MESSAGE_TOO_SMALL]
    assert result["metrics"]["longest_side_px"] == 300
    assert result["metrics"]["shortest_side_px"] == 200


def test_1000x700_image_warns_about_size():
    result = assess_image(make_sharp(1000, 700))

    assert result["status"] == STATUS_WARN
    assert result["messages"] == [low_resolution_message()]
    assert "under 1200 px" in result["messages"][0]
    assert result["metrics"]["longest_side_px"] == 1000


def test_almost_black_image_warns_about_brightness():
    result = assess_image(make_noisy(mean=20.0, sigma=9.0))

    assert result["status"] == STATUS_WARN
    assert result["messages"] == [MESSAGE_TOO_DARK]
    assert result["metrics"]["mean_brightness"] < DARK_MEAN_BRIGHTNESS


def test_very_bright_image_warns_about_brightness():
    result = assess_image(make_noisy(mean=235.0, sigma=9.0))

    assert result["status"] == STATUS_WARN
    assert result["messages"] == [MESSAGE_TOO_BRIGHT]
    assert result["metrics"]["mean_brightness"] > BRIGHT_MEAN_BRIGHTNESS


def test_all_warnings_are_listed_for_a_dark_low_resolution_flat_image():
    result = assess_image(np.full((700, 1000, 3), 12, dtype=np.uint8))

    assert result["status"] == STATUS_WARN
    assert result["messages"] == [
        low_resolution_message(),
        MESSAGE_BLURRY,
        MESSAGE_TOO_DARK,
    ]


@pytest.mark.parametrize(
    ("width", "height", "expected_status"),
    [
        (600, 400, STATUS_WARN),
        (599, 500, STATUS_REJECT),
        (800, 399, STATUS_REJECT),
        (1200, 1000, STATUS_OK),
        (1199, 1000, STATUS_WARN),
    ],
)
def test_size_threshold_boundaries(width, height, expected_status):
    result = assess_image(make_sharp(width, height))
    has_size_warning = any("low resolution" in message for message in result["messages"])

    assert result["status"] == expected_status
    assert has_size_warning == (expected_status == STATUS_WARN and width < WARN_LONG_SIDE_PX)


@pytest.mark.parametrize(
    "bad_image",
    [
        np.zeros((100, 100), dtype=np.uint8),
        np.zeros((100, 100, 3), dtype=np.float32),
        None,
    ],
)
def test_assess_image_rejects_invalid_input(bad_image):
    with pytest.raises(ValueError):
        assess_image(bad_image)
