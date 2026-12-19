import math
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

REPORT_TITLE = "Exterior Renovation Estimate"
MEASUREMENT_STATEMENT = (
    "Areas are approximate and depend on the reference object and the camera angle of the photo."
)
NOT_INCLUDED = (
    "Surface preparation and primer",
    "Scaffolding",
    "Removal and disposal of old material",
    "Taxes",
)
DISCLAIMER = (
    "This estimate is advisory and not a legally binding quote. "
    "The redesigned image is an illustration, not a prediction of the finished result."
)
REGION_LABELS = {
    "wall": "Wall",
    "window": "Window",
    "door": "Door",
    "balcony": "Balcony",
    "pillar": "Pillar",
    "parapet": "Parapet",
    "gate": "Gate",
    "roof_edge": "Roof edge",
    "other": "Other",
}
# (pricing category key, group title, material unit label, rate field)
CATEGORY_GROUPS = (
    ("paint", "Paint", "litre", "price_per_litre"),
    ("tile", "Tile", "piece", "price_per_piece"),
    ("area", "Stone & wood", "sq ft", "price_per_sq_ft"),
)
GROUP_TITLES = {key: title for key, title, _, _ in CATEGORY_GROUPS}

_CENT = Decimal("0.01")


def _rounded(value: float) -> Decimal:
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _money(value: Decimal) -> float:
    return float(value)


def report_reference(photo_id: str, design_id: str) -> str:
    photo_part = photo_id[:8].upper()
    design_part = design_id[:4].upper() or "0000"
    return f"RE-{photo_part}-D{design_part}"


def region_labels(regions: list[dict[str, Any]]) -> dict[str, str]:
    counters: dict[str, int] = {}
    labels: dict[str, str] = {}
    for region in regions:
        region_type = region.get("type") or "other"
        counters[region_type] = counters.get(region_type, 0) + 1
        base = REGION_LABELS.get(region_type, str(region_type).replace("_", " ").title())
        labels[region["id"]] = f"{base} {counters[region_type]}"
    return labels


def build_report_data(
    *,
    photo: dict[str, Any],
    rates: dict[str, Any],
    estimate: dict[str, Any],
    before_image_path: str,
    after_image_path: str,
    generated_at: datetime,
    design: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the display-ready report content (bill of quantities) from an estimate.

    Rounding rule: each line amount is rounded to 2 decimals, line total = material
    amount + labour amount, group subtotals = sum of their line totals and the grand
    total = sum of the group subtotals, so every displayed total adds up exactly.
    """
    if generated_at.tzinfo is None:
        generated_at = generated_at.replace(tzinfo=timezone.utc)
    generated_utc = generated_at.astimezone(timezone.utc)
    date_label = generated_utc.strftime("%d %B %Y").lstrip("0")

    design_info = {"id": design.get("id"), "name": design.get("name")} if design else None
    design_name = str(design.get("name", "")) if design else ""
    design_id = str(design.get("id", "")) if design else ""
    reference = report_reference(photo["id"], design_id)

    scale = photo.get("scale") or {}
    metres_per_pixel = float(scale.get("metres_per_pixel") or 0.0)
    height_m = scale.get("height_m")
    if height_m is not None and scale.get("top") and scale.get("bottom"):
        top = scale["top"]
        bottom = scale["bottom"]
        distance_px = math.hypot(
            float(bottom["x"]) - float(top["x"]), float(bottom["y"]) - float(top["y"])
        )
        reference_text = f"Reference object: door, {height_m:g} m over {distance_px:.0f} px."
    else:
        reference_text = "Reference object: door."
    scale_text = f"Scale: 1 px = {metres_per_pixel:g} m."

    labels = region_labels(list(photo.get("regions", [])))
    rate_materials = rates.get("materials", {})
    category_specs = {key: (title, unit, field) for key, title, unit, field in CATEGORY_GROUPS}

    items_by_category: dict[str, list[dict[str, Any]]] = {
        key: [] for key, _, _, _ in CATEGORY_GROUPS
    }
    material_names: list[str] = []
    total_area_sqm = Decimal("0.00")

    for line in estimate.get("regions", []):
        category = line.get("category")
        if category not in category_specs:
            raise ValueError(f"Unknown pricing category: {category}")
        material_id = line.get("material", "")
        rate = rate_materials.get(material_id)
        if rate is None:
            raise ValueError(f"No rate found for material: {material_id}")
        _, material_unit, rate_field = category_specs[category]

        area_sqm = _rounded(float(line["area_m2"]))
        area_sqft = _rounded(float(line["area_sq_ft"]))
        unit = line["unit"]
        quantity = (
            int(line["quantity"])
            if unit == "tiles"
            else float(_rounded(float(line["quantity"])))
        )
        material_amount = _rounded(float(line["material_cost"]))
        labour_amount = _rounded(float(line["labour_cost"]))
        line_total = material_amount + labour_amount

        region_label = labels.get(line["region_id"]) or REGION_LABELS.get(
            line.get("type"), "Region"
        )
        material_name = line["material_name"]
        if material_name not in material_names:
            material_names.append(material_name)

        items_by_category[category].append(
            {
                "region_id": line["region_id"],
                "region_label": region_label,
                "region_type": line["type"],
                "material": material_name,
                "material_id": material_id,
                "description": f"{region_label} — {material_name}",
                "area_sqm": _money(area_sqm),
                "area_sqft": _money(area_sqft),
                "quantity": quantity,
                "unit": unit,
                "unit_rate": {
                    "material": _money(_rounded(float(rate[rate_field]))),
                    "material_unit": material_unit,
                    "labour": _money(_rounded(float(rate["labour_per_sq_ft"]))),
                    "labour_unit": "sq ft",
                },
                "material_amount": _money(material_amount),
                "labour_amount": _money(labour_amount),
                "line_total": _money(line_total),
                "_total_decimal": line_total,
            }
        )
        total_area_sqm += area_sqm

    groups: list[dict[str, Any]] = []
    totals: list[dict[str, Any]] = []
    grand_total = Decimal("0.00")
    for key, title, _, _ in CATEGORY_GROUPS:
        items = items_by_category[key]
        if not items:
            continue
        subtotal = Decimal("0.00")
        public_items: list[dict[str, Any]] = []
        for index, item in enumerate(items, start=1):
            item_total = item.pop("_total_decimal")
            subtotal += item_total
            public_items.append({"item_no": index, **item})
        grand_total += subtotal
        groups.append(
            {"key": key, "title": title, "items": public_items, "subtotal": _money(subtotal)}
        )
        totals.append({"key": key, "title": title, "amount": _money(subtotal)})

    project_name = photo.get("filename") or f"Photo {photo['id'][:8]}"
    after_caption = (
        f'After: illustration of "{design_name}" (not a prediction).'
        if design_name
        else "After: illustration of the design (not a prediction)."
    )

    return {
        "title": REPORT_TITLE,
        "reference": reference,
        "date": date_label,
        "generated_at": generated_utc.isoformat(),
        "project": project_name,
        "design": design_info,
        "currency": rates.get("currency", "INR"),
        "summary": {
            "grand_total": _money(grand_total),
            "total_area_sqm": _money(total_area_sqm),
            "area_unit": "sq m",
            "materials": material_names,
        },
        "images": {
            "before": str(before_image_path),
            "after": str(after_image_path),
            "before_caption": "Before: original photo.",
            "after_caption": after_caption,
        },
        "groups": groups,
        "totals": totals,
        "grand_total": _money(grand_total),
        "measurement_basis": {
            "reference_text": reference_text,
            "scale_text": scale_text,
            "statement": MEASUREMENT_STATEMENT,
        },
        "not_included": list(NOT_INCLUDED),
        "disclaimer": DISCLAIMER,
        "rates_version": rates.get("version"),
        "rates_label": rates.get("label", ""),
    }
