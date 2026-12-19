"""Upload quality checks for house photos.

All thresholds live here so they can be tuned on real photos.
"""

from typing import Any

import cv2
import numpy as np

# --- Size thresholds (pixels, on the stored photo after EXIF orientation / max-side cap) ---
MIN_LONG_SIDE_PX = 600  # reject when the longest side is under this
MIN_SHORT_SIDE_PX = 400  # reject when the shortest side is under this
WARN_LONG_SIDE_PX = 1200  # warn when the longest side is under this

# --- Blur threshold ---
# Variance of cv2.Laplacian(gray, CV_64F) on the grayscale image, resized so the
# longest side is at most BLUR_ANALYSIS_MAX_SIDE_PX before the variance is measured.
BLUR_ANALYSIS_MAX_SIDE_PX = 1024
BLUR_VARIANCE_THRESHOLD = 80.0  # warn when the Laplacian variance is under this

# --- Brightness thresholds (mean grayscale value on the 0-255 scale) ---
DARK_MEAN_BRIGHTNESS = 50.0  # warn when the photo mean is under this
BRIGHT_MEAN_BRIGHTNESS = 205.0  # warn when the photo mean is over this

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_REJECT = "reject"

MESSAGE_TOO_SMALL = "The photo is too small. Use the original photo from your camera."
MESSAGE_BLURRY = "The photo looks blurry. Hold the phone steady and try again."
MESSAGE_TOO_DARK = "The photo is very dark. Take it in daylight."
MESSAGE_TOO_BRIGHT = (
    "The photo is very bright. Avoid direct sunlight or glare and try again."
)


def low_resolution_message() -> str:
    return (
        f"The photo is low resolution (longest side under {WARN_LONG_SIDE_PX} px). "
        "Use a larger photo if you have one for better accuracy."
    )


def _laplacian_variance(gray: np.ndarray) -> float:
    height, width = gray.shape[:2]
    longest = max(height, width)
    scale = min(1.0, BLUR_ANALYSIS_MAX_SIDE_PX / float(longest))
    analysis = gray
    if scale < 1.0:
        analysis = cv2.resize(
            gray,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return float(cv2.Laplacian(analysis, cv2.CV_64F).var())


def assess_image(rgb_image: np.ndarray) -> dict[str, Any]:
    """Assess an RGB HxWx3 uint8 image.

    Returns {"status": "ok" | "warn" | "reject", "messages": [...], "metrics": {...}}.
    A rejected image gets only the rejection guidance; warned images list every warning.
    """
    if (
        not isinstance(rgb_image, np.ndarray)
        or rgb_image.ndim != 3
        or rgb_image.shape[2] != 3
        or rgb_image.dtype != np.uint8
    ):
        raise ValueError("rgb_image must be an HxWx3 uint8 image.")

    height, width = rgb_image.shape[:2]
    longest = max(width, height)
    shortest = min(width, height)

    gray = cv2.cvtColor(rgb_image, cv2.COLOR_RGB2GRAY)
    mean_brightness = float(gray.mean())
    blur_variance = _laplacian_variance(gray)

    metrics = {
        "width": int(width),
        "height": int(height),
        "longest_side_px": int(longest),
        "shortest_side_px": int(shortest),
        "mean_brightness": round(mean_brightness, 2),
        "blur_variance": round(blur_variance, 2),
    }

    if longest < MIN_LONG_SIDE_PX or shortest < MIN_SHORT_SIDE_PX:
        return {
            "status": STATUS_REJECT,
            "messages": [MESSAGE_TOO_SMALL],
            "metrics": metrics,
        }

    messages: list[str] = []
    if longest < WARN_LONG_SIDE_PX:
        messages.append(low_resolution_message())
    if blur_variance < BLUR_VARIANCE_THRESHOLD:
        messages.append(MESSAGE_BLURRY)
    if mean_brightness < DARK_MEAN_BRIGHTNESS:
        messages.append(MESSAGE_TOO_DARK)
    elif mean_brightness > BRIGHT_MEAN_BRIGHTNESS:
        messages.append(MESSAGE_TOO_BRIGHT)

    status = STATUS_WARN if messages else STATUS_OK
    return {"status": status, "messages": messages, "metrics": metrics}
