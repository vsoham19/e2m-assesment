"""Parsing and cleanup of vision-model region proposals.

The model replies on a 0-1000 grid; boxes are converted to original image pixels,
clamped, tiny boxes dropped, same-label duplicates merged and labels mapped to our
region types. All thresholds live at the top of this module.
"""

import json
import math
from pathlib import Path
from typing import Any

from .config import PROMPT_PATH

PROMPT_VERSION = "detect_regions-v4"

GRID_SIZE = 1000
MIN_BOX_WIDTH_PX = 12
MIN_BOX_HEIGHT_PX = 12
DUPLICATE_IOU_THRESHOLD = 0.65
# Boxes with less than this share of their area inside the real photo (i.e. mostly or
# fully in the gray padding of the square image) are dropped.
MIN_PHOTO_OVERLAP_FRACTION = 0.5

SUPPORTED_LABELS = (
    "window",
    "door",
    "balcony",
    "gate",
    "pillar",
    "facade",
    "boundary_wall",
)
LABEL_TO_REGION_TYPE = {
    "window": "window",
    "door": "door",
    "balcony": "balcony",
    "gate": "gate",
    "pillar": "pillar",
    "facade": "wall",
    "boundary_wall": "wall",
}


class DetectionParseError(ValueError):
    pass


def get_prompt() -> str:
    return Path(PROMPT_PATH).read_text(encoding="utf-8")


def parse_regions_reply(content: str) -> list[Any]:
    """Parse the model reply into a list of raw region dicts."""
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    if not text:
        raise DetectionParseError("The vision reply was empty.")
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise DetectionParseError("The vision reply was not valid JSON.") from exc
    if isinstance(payload, dict):
        payload = payload.get("regions")
    if not isinstance(payload, list):
        raise DetectionParseError("The vision reply did not contain a list of regions.")
    return payload


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _intersection_over_union(a: list[float], b: list[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    intersection = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if intersection <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - intersection
    return intersection / union if union > 0.0 else 0.0


def _map_box(
    bbox: list[float] | tuple[float, ...],
    image_width: int,
    image_height: int,
    padded_size: float,
    scale: float,
) -> list[float] | None:
    """Map a box from the padded square's 0-1000 grid to original photo pixels.

    The model sees the downscaled photo padded top-left into a square of side
    `padded_size`; the same 0-1000 grid covers both axes of that square. A grid unit
    is `padded_size / scale / 1000` original pixels on both axes. Returns None when
    the box lies mostly or fully in the padding (outside the real photo area).
    """
    x1, y1, x2, y2 = (float(value) for value in bbox)
    pixels_per_unit = padded_size / scale
    px1 = x1 / GRID_SIZE * pixels_per_unit
    px2 = x2 / GRID_SIZE * pixels_per_unit
    py1 = y1 / GRID_SIZE * pixels_per_unit
    py2 = y2 / GRID_SIZE * pixels_per_unit
    if px1 > px2:
        px1, px2 = px2, px1
    if py1 > py2:
        py1, py2 = py2, py1

    photo_width = float(image_width)
    photo_height = float(image_height)
    clip_x1 = max(px1, 0.0)
    clip_x2 = min(px2, photo_width)
    clip_y1 = max(py1, 0.0)
    clip_y2 = min(py2, photo_height)

    box_area = max(0.0, px2 - px1) * max(0.0, py2 - py1)
    overlap_area = max(0.0, clip_x2 - clip_x1) * max(0.0, clip_y2 - clip_y1)
    if box_area <= 0.0 or overlap_area / box_area < MIN_PHOTO_OVERLAP_FRACTION:
        return None
    return [round(clip_x1, 2), round(clip_y1, 2), round(clip_x2, 2), round(clip_y2, 2)]


def box_to_points(box: list[float]) -> list[dict[str, float]]:
    x1, y1, x2, y2 = box
    return [
        {"x": x1, "y": y1},
        {"x": x2, "y": y1},
        {"x": x2, "y": y2},
        {"x": x1, "y": y2},
    ]


def cleanup_proposals(
    raw_regions: list[Any],
    image_width: int,
    image_height: int,
    *,
    padded_size: float | None = None,
    scale: float = 1.0,
) -> tuple[list[dict[str, Any]], list[str]]:
    square_side = float(
        padded_size if padded_size is not None else max(image_width, image_height)
    )
    downscale = float(scale) if scale and scale > 0 else 1.0

    warnings: list[str] = []
    candidates: list[dict[str, Any]] = []
    for raw in raw_regions:
        if not isinstance(raw, dict):
            warnings.append("Dropped an unreadable region proposal.")
            continue
        label_raw = raw.get("label")
        bbox = raw.get("bbox_2d")
        if (
            not isinstance(label_raw, str)
            or not isinstance(bbox, (list, tuple))
            or len(bbox) != 4
            or not all(_is_number(value) for value in bbox)
        ):
            warnings.append("Dropped an unreadable region proposal.")
            continue
        label = label_raw.strip().lower()
        if label not in LABEL_TO_REGION_TYPE:
            shown = label_raw.strip()[:30]
            warnings.append(f"Dropped region with unsupported label '{shown}'.")
            continue
        box = _map_box(bbox, image_width, image_height, square_side, downscale)
        if box is None:
            continue
        width = box[2] - box[0]
        height = box[3] - box[1]
        if width < MIN_BOX_WIDTH_PX or height < MIN_BOX_HEIGHT_PX:
            continue
        candidates.append(
            {"label": label, "type": LABEL_TO_REGION_TYPE[label], "box": box}
        )

    kept: list[dict[str, Any]] = []
    for candidate in candidates:
        duplicate = any(
            existing["type"] == candidate["type"]
            and _intersection_over_union(existing["box"], candidate["box"])
            >= DUPLICATE_IOU_THRESHOLD
            for existing in kept
        )
        if duplicate:
            continue
        kept.append(candidate)

    # Largest first: "Accept all" creates the facade before boundary walls and smaller
    # regions, so creation order (later-wins overlap rule) works in the user's favour.
    kept.sort(
        key=lambda item: (item["box"][2] - item["box"][0])
        * (item["box"][3] - item["box"][1]),
        reverse=True,
    )

    proposals = [
        {
            "id": f"proposal-{index}",
            "label": item["label"],
            "type": item["type"],
            "bbox": item["box"],
            "points": box_to_points(item["box"]),
        }
        for index, item in enumerate(kept, start=1)
    ]
    return proposals, warnings


def detect_regions_from_content(
    content: str,
    image_width: int,
    image_height: int,
    *,
    padded_size: float | None = None,
    scale: float = 1.0,
) -> tuple[list[dict[str, Any]], list[str]]:
    raw_regions = parse_regions_reply(content)
    return cleanup_proposals(
        raw_regions,
        image_width,
        image_height,
        padded_size=padded_size,
        scale=scale,
    )
