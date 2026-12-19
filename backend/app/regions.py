import math
from collections.abc import Sequence

from pydantic import BaseModel

REGION_TYPES = (
    "wall",
    "window",
    "door",
    "balcony",
    "pillar",
    "parapet",
    "gate",
    "roof_edge",
    "other",
)


class RegionError(ValueError):
    pass


class RegionPointIn(BaseModel):
    x: float
    y: float


class RegionIn(BaseModel):
    type: str
    points: list[RegionPointIn]


def polygon_area(points: Sequence[tuple[float, float]]) -> float:
    total = 0.0
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def validate_region(
    region_type: str,
    points: Sequence[tuple[float, float]],
    image_width: float,
    image_height: float,
) -> float:
    if region_type not in REGION_TYPES:
        raise RegionError(
            f"Invalid region type. Use one of: {', '.join(REGION_TYPES)}."
        )
    if len(points) < 3:
        raise RegionError("A region needs at least 3 points.")
    for x, y in points:
        if not (math.isfinite(x) and math.isfinite(y)):
            raise RegionError("All points must be finite numbers.")
        if not (0 <= x <= image_width and 0 <= y <= image_height):
            raise RegionError("All points must lie inside the image.")
    area = polygon_area(points)
    if area <= 0:
        raise RegionError("Region must enclose a non-zero area.")
    return area
