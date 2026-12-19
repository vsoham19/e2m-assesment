import math
from collections.abc import Sequence
from typing import Any

from .geometry import net_pixel_areas
from .materials import get_material
from .rates import PRICING_CATEGORIES, price_region


class EstimationError(ValueError):
    pass


def _empty_totals() -> dict[str, float]:
    return {"material_cost": 0.0, "labour_cost": 0.0, "total": 0.0}


def estimate_design(
    image_shape: tuple[int, ...],
    regions: Sequence[dict[str, Any]],
    assignments: dict[str, str],
    metres_per_pixel: float,
    rates: dict,
) -> dict:
    if (
        isinstance(metres_per_pixel, bool)
        or not isinstance(metres_per_pixel, (int, float))
        or not math.isfinite(metres_per_pixel)
        or metres_per_pixel <= 0
    ):
        raise EstimationError("Invalid scale for this photo. Set the scale first.")

    pixel_areas = net_pixel_areas(image_shape, regions)
    rate_materials = rates.get("materials", {})
    scale_squared = float(metres_per_pixel) ** 2

    totals_by_category = {category: _empty_totals() for category in PRICING_CATEGORIES}
    grand_total = _empty_totals()
    lines: list[dict[str, Any]] = []

    for region in regions:
        material_id = assignments.get(region["id"])
        if material_id is None:
            continue
        rate = rate_materials.get(material_id)
        if rate is None:
            raise EstimationError(f"No rate found for material: {material_id}")
        material = get_material(material_id)
        area_m2 = pixel_areas[region["id"]] * scale_squared
        priced = price_region(area_m2, rate)
        category = rate["category"]

        lines.append(
            {
                "region_id": region["id"],
                "type": region["type"],
                "material": material_id,
                "material_name": material["name"] if material else material_id,
                "category": category,
                **priced,
            }
        )

        bucket = totals_by_category[category]
        for key in ("material_cost", "labour_cost", "total"):
            bucket[key] += priced[key]
            grand_total[key] += priced[key]

    return {
        "regions": lines,
        "totals_by_category": totals_by_category,
        "grand_total": grand_total,
    }
