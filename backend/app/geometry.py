import math
from collections.abc import Sequence
from typing import Any

import numpy as np


def region_mask(shape: tuple[int, ...], points: Sequence[dict[str, float]]) -> np.ndarray:
    """Rasterize a polygon as the set of pixel centres (col + 0.5, row + 0.5) inside it."""
    height, width = shape[:2]
    mask = np.zeros((height, width), dtype=bool)
    if len(points) < 3:
        return mask

    xs = np.array([float(point["x"]) for point in points], dtype=np.float64)
    ys = np.array([float(point["y"]) for point in points], dtype=np.float64)
    next_xs = np.roll(xs, -1)
    next_ys = np.roll(ys, -1)

    first_row = max(int(math.floor(ys.min())), 0)
    last_row = min(int(math.ceil(ys.max())), height - 1)

    for row in range(first_row, last_row + 1):
        y = row + 0.5
        crossings_mask = ((ys <= y) & (y < next_ys)) | ((next_ys <= y) & (y < ys))
        if not crossings_mask.any():
            continue
        x1 = xs[crossings_mask]
        y1 = ys[crossings_mask]
        x2 = next_xs[crossings_mask]
        y2 = next_ys[crossings_mask]
        crossings = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        crossings.sort()
        for index in range(0, len(crossings) - 1, 2):
            start = max(int(math.ceil(crossings[index] - 0.5)), 0)
            end = min(int(math.ceil(crossings[index + 1] - 0.5)), width)
            if end > start:
                mask[row, start:end] = True
    return mask


def build_region_masks(
    shape: tuple[int, ...], regions: Sequence[dict[str, Any]]
) -> dict[str, np.ndarray]:
    """Return each region's effective (owned) boolean mask, shared by render and estimates.

    Rules:
    - Non-wall regions are always cut out of wall regions (regardless of creation order).
    - Where eligible regions overlap, the region created later wins. Regions are
      ordered by creation (`regions` list order); later regions therefore remove
      their pixels from earlier ones. Ownership is geometric and independent of
      whether a material is assigned.
    """
    masks = {
        region["id"]: region_mask(shape, region["points"]) for region in regions
    }
    non_wall_union = np.zeros(shape[:2], dtype=bool)
    for region in regions:
        if region.get("type") != "wall":
            non_wall_union |= masks[region["id"]]

    effective: dict[str, np.ndarray] = {}
    claimed_by_later = np.zeros(shape[:2], dtype=bool)
    for region in reversed(regions):
        mask = masks[region["id"]]
        eligible = mask if region.get("type") != "wall" else mask & ~non_wall_union
        effective[region["id"]] = eligible & ~claimed_by_later
        claimed_by_later |= eligible
    return effective


def net_pixel_areas(
    shape: tuple[int, ...], regions: Sequence[dict[str, Any]]
) -> dict[str, int]:
    effective = build_region_masks(shape, regions)
    return {
        region["id"]: int(np.count_nonzero(effective[region["id"]]))
        for region in regions
    }
