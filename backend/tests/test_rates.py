import copy

import pytest

from app.materials import MATERIALS
from app.rates import (
    EXPECTED_PRICING,
    RatesError,
    default_rates,
    load_rates,
    normalize_rates,
    round_for_display,
    save_rates,
)


def valid_payload(rates=None):
    rates = copy.deepcopy(rates or default_rates())
    return {
        "currency": rates["currency"],
        "label": rates["label"],
        "materials": rates["materials"],
    }


def test_default_rates_file_is_versioned_inr_placeholder_covering_catalog():
    rates = default_rates()

    assert rates["version"] == 2
    assert rates["currency"] == "INR"
    assert "placeholder" in rates["label"].lower()
    assert set(rates["materials"]) == {material["id"] for material in MATERIALS}
    for material_id, entry in rates["materials"].items():
        assert entry["category"] == EXPECTED_PRICING[material_id]
        for key, value in entry.items():
            if key != "category":
                assert isinstance(value, (int, float)) and value >= 0


def test_normalize_rates_accepts_valid_payload_and_returns_floats():
    normalized = normalize_rates(valid_payload())

    assert normalized["currency"] == "INR"
    assert "placeholder" in normalized["label"].lower()
    assert set(normalized["materials"]) == set(EXPECTED_PRICING)
    paint = normalized["materials"]["paint_blue_grey"]
    assert paint == {
        "category": "paint",
        "coverage_m2_per_litre": 10.0,
        "coats": 2.0,
        "wastage": 0.1,
        "price_per_litre": 450.0,
        "labour_per_sq_ft": 18.0,
    }
    assert all(isinstance(value, float) for key, value in paint.items() if key != "category")


def test_normalize_rates_ignores_submitted_version():
    payload = valid_payload()
    payload["version"] = 99

    normalized = normalize_rates(payload)

    assert "version" not in normalized


def test_save_and_load_rates_round_trip(tmp_path):
    path = tmp_path / "rates.json"
    assert load_rates(path) == default_rates()

    stored = {
        "version": 3,
        "currency": "INR",
        "label": "Edited placeholder",
        "materials": normalize_rates(valid_payload())["materials"],
    }
    save_rates(path, stored)

    assert path.is_file()
    assert load_rates(path) == stored


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda p: p["materials"].update({"paint_gold": copy.deepcopy(p["materials"]["paint_sand"])}),
            id="unknown-material",
        ),
        pytest.param(
            lambda p: p["materials"].pop("paint_sage"),
            id="missing-material",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"price_per_litre": -1}),
            id="negative-number",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"price_per_litre": "450"}),
            id="string-number",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"coats": True}),
            id="boolean",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"price_per_litre": float("nan")}),
            id="nan",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"wastage": float("inf")}),
            id="infinity",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"category": "area"}),
            id="wrong-category",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"coverage_m2_per_litre": 0}),
            id="zero-coverage",
        ),
        pytest.param(
            lambda p: p["materials"]["paint_sage"].update({"coats": 0}),
            id="zero-coats",
        ),
        pytest.param(
            lambda p: p["materials"]["texture_tile"].update({"tile_width_mm": 0}),
            id="zero-tile-width",
        ),
        pytest.param(
            lambda p: p["materials"]["texture_stone"].pop("labour_per_sq_ft"),
            id="missing-field",
        ),
        pytest.param(
            lambda p: p["materials"].update({"texture_tile": []}),
            id="material-not-object",
        ),
        pytest.param(
            lambda p: p.update({"currency": ""}),
            id="empty-currency",
        ),
        pytest.param(
            lambda p: p.update({"label": 123}),
            id="label-not-string",
        ),
        pytest.param(
            lambda p: p.pop("materials"),
            id="missing-materials",
        ),
    ],
)
def test_normalize_rates_rejects_invalid_material_rates(mutate):
    payload = valid_payload()
    mutate(payload)

    with pytest.raises(RatesError):
        normalize_rates(payload)


@pytest.mark.parametrize("payload", [[], "rates", {}, None])
def test_normalize_rates_rejects_non_object_payload(payload):
    with pytest.raises(RatesError):
        normalize_rates(payload)


def test_round_for_display_rounds_to_two_decimals_half_up():
    assert round_for_display(7640.4637) == 7640.46
    assert round_for_display(2.675) == 2.68
    assert round_for_display(0.005) == 0.01
    assert round_for_display(100) == 100.0
