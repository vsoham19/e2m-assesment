"""Word-only position hints for regions (no pixel or area numbers in the output)."""

from typing import Any

from .regions import polygon_area

# All position thresholds live here. Classification rules:
# - vertical:   centre_y / height < 1/3  -> "top"
#               centre_y / height > 2/3  -> "bottom"
#               otherwise                -> "middle"
# - horizontal: centre_x / width < 1/3   -> "left"
#               centre_x / width > 2/3   -> "right"
#               otherwise                -> "centre"
# - size:       polygon area / photo area < 0.02  -> "small"
#               polygon area / photo area > 0.12  -> "large"
#               otherwise                         -> "medium"
POSITION_THIRD_LOW = 1.0 / 3.0
POSITION_THIRD_HIGH = 2.0 / 3.0
POSITION_SMALL_AREA_SHARE = 0.02
POSITION_LARGE_AREA_SHARE = 0.12


def position_hint(
    region: dict[str, Any], photo_width: float, photo_height: float
) -> dict[str, str]:
    vertical, horizontal, size = "middle", "centre", "small"
    points = list(region.get("points") or [])
    if not points:
        return {"vertical": vertical, "horizontal": horizontal, "size": size}

    xs = [float(point["x"]) for point in points]
    ys = [float(point["y"]) for point in points]
    centre_x = (min(xs) + max(xs)) / 2.0
    centre_y = (min(ys) + max(ys)) / 2.0
    x_ratio = centre_x / float(photo_width) if photo_width > 0 else 0.0
    y_ratio = centre_y / float(photo_height) if photo_height > 0 else 0.0

    if y_ratio < POSITION_THIRD_LOW:
        vertical = "top"
    elif y_ratio > POSITION_THIRD_HIGH:
        vertical = "bottom"
    else:
        vertical = "middle"

    if x_ratio < POSITION_THIRD_LOW:
        horizontal = "left"
    elif x_ratio > POSITION_THIRD_HIGH:
        horizontal = "right"
    else:
        horizontal = "centre"

    area = (
        polygon_area([(float(point["x"]), float(point["y"])) for point in points])
        if len(points) >= 3
        else 0.0
    )
    photo_area = float(photo_width) * float(photo_height)
    share = area / photo_area if photo_area > 0 else 0.0
    if share < POSITION_SMALL_AREA_SHARE:
        size = "small"
    elif share > POSITION_LARGE_AREA_SHARE:
        size = "large"
    else:
        size = "medium"

    return {"vertical": vertical, "horizontal": horizontal, "size": size}


def position_words(hint: dict[str, str]) -> str:
    return f"{hint['vertical']}, {hint['horizontal']}, {hint['size']}"
