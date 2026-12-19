"""Stain / mildew cleanup for paint rendering (lightness channel only).

Chosen method: a large median filter applied to a low-resolution copy of the
painted area's lightness gives the large-scale shading field. Median is used
because it ignores dark blotches (robust to outliers) instead of smearing them
into the shading the way a Gaussian mean would, and running it at a working
resolution of at most 96 px on the longest side keeps the filter radius
proportional to the wall (scale independent) and fast on 2560 px photos.
The original high-pass detail is added back partially so fine grain survives
and fully cleaned walls do not look flat.
"""

import cv2
import numpy as np

DEFAULT_PAINT_CLEANUP = 60
MIN_PAINT_CLEANUP = 0
MAX_PAINT_CLEANUP = 100

# Working resolution (longest side, px) used to estimate the large-scale shading field.
CLEANUP_WORK_MAX_SIDE_PX = 96
# Median window as a fraction of the working side: removes blotches up to roughly
# this fraction of the wall while keeping larger shadows / gradients.
CLEANUP_MEDIAN_KSIZE_FRACTION = 0.33
# Radius (native px) splitting fine grain from medium blotches.
CLEANUP_FINE_SIGMA_PX = 1.2
# Share of original fine grain kept when cleanup strength is 100%.
CLEANUP_GRAIN_KEEP = 0.6


def clean_lightness(lightness: np.ndarray, strength: float) -> np.ndarray:
    """Return cleaned lightness (0..100 float32) for a painted crop.

    `strength` is 0..100. At 0 the input array is returned unchanged (exact old
    behaviour). At 100 the result is the large-scale shading plus
    CLEANUP_GRAIN_KEEP of the original fine grain.
    """
    if strength <= 0:
        return lightness
    amount = min(float(strength), float(MAX_PAINT_CLEANUP)) / 100.0
    height, width = lightness.shape[:2]
    longest = max(height, width)
    scale = min(1.0, CLEANUP_WORK_MAX_SIDE_PX / float(longest))
    work_w = max(2, int(round(width * scale)))
    work_h = max(2, int(round(height * scale)))

    work = cv2.resize(
        np.ascontiguousarray(lightness), (work_w, work_h), interpolation=cv2.INTER_AREA
    )
    work_u8 = np.clip(np.rint(work * 2.55), 0, 255).astype(np.uint8)
    ksize = max(3, int(round(CLEANUP_MEDIAN_KSIZE_FRACTION * max(work_w, work_h))))
    if ksize % 2 == 0:
        ksize += 1
    max_odd = min(work_w, work_h)
    if max_odd % 2 == 0:
        max_odd -= 1
    ksize = min(ksize, max_odd) if max_odd >= 3 else 1

    smooth_u8 = cv2.medianBlur(work_u8, ksize) if ksize >= 3 else work_u8
    large = cv2.resize(
        smooth_u8.astype(np.float32) / 2.55, (width, height), interpolation=cv2.INTER_LINEAR
    )
    blurred = cv2.GaussianBlur(
        np.ascontiguousarray(lightness),
        (0, 0),
        sigmaX=CLEANUP_FINE_SIGMA_PX,
        sigmaY=CLEANUP_FINE_SIGMA_PX,
    )
    fine = lightness - blurred
    fully_cleaned = np.clip(large + CLEANUP_GRAIN_KEEP * fine, 0.0, 100.0)
    return np.clip(lightness + amount * (fully_cleaned - lightness), 0.0, 100.0).astype(
        np.float32
    )
