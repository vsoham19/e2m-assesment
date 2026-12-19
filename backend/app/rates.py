import json
import math
import os
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from .materials import MATERIALS

SQUARE_FEET_PER_SQUARE_METRE = 10.7639
TILE_EPSILON = 1e-9
PRICING_CATEGORIES = ("paint", "tile", "area")
DEFAULT_RATES_PATH = Path(__file__).with_name("rates.json")

EXPECTED_PRICING = {
    material["id"]: (
        "paint"
        if material["category"] == "paint"
        else "tile"
        if material["id"] == "texture_tile"
        else "area"
    )
    for material in MATERIALS
}

EXPECTED_FIELDS = {
    "paint": {
        "coverage_m2_per_litre": "positive",
        "coats": "positive",
        "wastage": "non_negative",
        "price_per_litre": "non_negative",
        "labour_per_sq_ft": "non_negative",
    },
    "tile": {
        "tile_width_mm": "positive",
        "tile_height_mm": "positive",
        "wastage": "non_negative",
        "price_per_piece": "non_negative",
        "labour_per_sq_ft": "non_negative",
    },
    "area": {
        "wastage": "non_negative",
        "price_per_sq_ft": "non_negative",
        "labour_per_sq_ft": "non_negative",
    },
}


class RatesError(ValueError):
    pass


def default_rates() -> dict:
    return json.loads(DEFAULT_RATES_PATH.read_text(encoding="utf-8"))


def load_rates(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        return default_rates()
    return json.loads(path.read_text(encoding="utf-8"))


def save_rates(path: Path, rates: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rates, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _require_number(entry: dict, field: str, material_id: str, rule: str) -> float:
    if field not in entry:
        raise RatesError(f"Missing rate field '{field}' for material '{material_id}'.")
    value = entry[field]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RatesError(f"Rate field '{field}' for '{material_id}' must be a number.")
    value = float(value)
    if not math.isfinite(value):
        raise RatesError(f"Rate field '{field}' for '{material_id}' must be finite.")
    if value < 0:
        raise RatesError(f"Rate field '{field}' for '{material_id}' must not be negative.")
    if rule == "positive" and value <= 0:
        raise RatesError(f"Rate field '{field}' for '{material_id}' must be greater than 0.")
    return value


def normalize_rates(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise RatesError("Rates payload must be a JSON object.")
    currency = payload.get("currency")
    if not isinstance(currency, str) or not currency.strip():
        raise RatesError("Currency must be a non-empty string.")
    label = payload.get("label", "")
    if not isinstance(label, str):
        raise RatesError("Label must be a string.")
    materials = payload.get("materials")
    if not isinstance(materials, dict):
        raise RatesError("Rates must include a 'materials' object.")

    unknown = [material_id for material_id in materials if material_id not in EXPECTED_PRICING]
    if unknown:
        raise RatesError(f"Unknown material id in rates: {sorted(unknown)[0]}")
    missing = [material_id for material_id in EXPECTED_PRICING if material_id not in materials]
    if missing:
        raise RatesError(f"Missing rates for material: {missing[0]}")

    normalized_materials: dict[str, dict] = {}
    for material_id, expected_category in EXPECTED_PRICING.items():
        entry = materials[material_id]
        if not isinstance(entry, dict):
            raise RatesError(f"Rates for '{material_id}' must be an object.")
        if entry.get("category") != expected_category:
            raise RatesError(
                f"Material '{material_id}' must use category '{expected_category}'."
            )
        normalized = {"category": expected_category}
        for field, rule in EXPECTED_FIELDS[expected_category].items():
            normalized[field] = _require_number(entry, field, material_id, rule)
        normalized_materials[material_id] = normalized

    return {"currency": currency.strip(), "label": label, "materials": normalized_materials}


def round_for_display(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def square_feet(area_m2: float) -> float:
    return area_m2 * SQUARE_FEET_PER_SQUARE_METRE


def tiles_needed(
    area_m2: float, tile_width_mm: float, tile_height_mm: float, wastage: float
) -> int:
    tile_area_m2 = (tile_width_mm / 1000.0) * (tile_height_mm / 1000.0)
    raw = area_m2 / tile_area_m2 * (1.0 + wastage)
    return math.ceil(raw - TILE_EPSILON)


def price_region(area_m2: float, rate: dict) -> dict:
    area_sq_ft = square_feet(area_m2)
    wastage = rate["wastage"]
    category = rate["category"]

    if category == "paint":
        quantity: float | int = (
            area_m2 / rate["coverage_m2_per_litre"] * rate["coats"] * (1.0 + wastage)
        )
        unit = "litres"
        material_cost = quantity * rate["price_per_litre"]
    elif category == "tile":
        quantity = tiles_needed(
            area_m2, rate["tile_width_mm"], rate["tile_height_mm"], wastage
        )
        unit = "tiles"
        material_cost = quantity * rate["price_per_piece"]
    elif category == "area":
        quantity = area_sq_ft * (1.0 + wastage)
        unit = "sq ft"
        material_cost = quantity * rate["price_per_sq_ft"]
    else:
        raise RatesError(f"Unknown pricing category: {category}")

    labour_cost = area_sq_ft * rate["labour_per_sq_ft"]
    return {
        "area_m2": area_m2,
        "area_sq_ft": area_sq_ft,
        "quantity": quantity,
        "unit": unit,
        "material_cost": material_cost,
        "labour_cost": labour_cost,
        "total": material_cost + labour_cost,
    }
