import copy
import math

import pytest

from app.estimate import EstimationError, estimate_design
from app.rates import (
    default_rates,
    price_region,
    round_for_display,
    square_feet,
    tiles_needed,
)


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def region(region_id, region_type, points):
    return {"id": region_id, "type": region_type, "points": points}


def worked_example_regions():
    return [
        region("wall", "wall", rect(0, 0, 1000, 600)),
        region("window", "window", rect(300, 300, 600, 500)),
        region("terrace", "wall", rect(1050, 100, 1450, 500)),
    ]


def worked_example(rates=None):
    return estimate_design(
        (700, 1500),
        worked_example_regions(),
        {"wall": "paint_blue_grey", "terrace": "texture_tile"},
        0.005,
        rates or default_rates(),
    )


def test_worked_example_matches_expected_quantities_and_grand_total():
    result = worked_example()

    assert [line["region_id"] for line in result["regions"]] == ["wall", "terrace"]
    paint, tile = result["regions"]

    assert paint["type"] == "wall"
    assert paint["material"] == "paint_blue_grey"
    assert paint["material_name"] == "Blue Grey"
    assert paint["unit"] == "litres"
    assert paint["area_m2"] == pytest.approx(13.5)
    assert paint["area_sq_ft"] == pytest.approx(145.31265)
    assert paint["quantity"] == pytest.approx(2.97)
    assert paint["material_cost"] == pytest.approx(1336.5)
    assert paint["labour_cost"] == pytest.approx(2615.6277)
    assert paint["total"] == pytest.approx(3952.1277)

    assert tile["type"] == "wall"
    assert tile["material"] == "texture_tile"
    assert tile["unit"] == "tiles"
    assert tile["area_m2"] == pytest.approx(4.0)
    assert tile["area_sq_ft"] == pytest.approx(43.0556)
    assert tile["quantity"] == 13
    assert tile["material_cost"] == pytest.approx(1105.0)
    assert tile["labour_cost"] == pytest.approx(2583.336)
    assert tile["total"] == pytest.approx(3688.336)

    assert set(result["totals_by_category"]) == {"paint", "tile", "area"}
    assert result["totals_by_category"]["paint"]["material_cost"] == pytest.approx(1336.5)
    assert result["totals_by_category"]["paint"]["labour_cost"] == pytest.approx(2615.6277)
    assert result["totals_by_category"]["paint"]["total"] == pytest.approx(3952.1277)
    assert result["totals_by_category"]["tile"]["total"] == pytest.approx(3688.336)
    assert result["totals_by_category"]["area"]["total"] == 0

    assert result["grand_total"]["material_cost"] == pytest.approx(2441.5)
    assert result["grand_total"]["labour_cost"] == pytest.approx(5198.9637)
    assert result["grand_total"]["total"] == pytest.approx(7640.4637)
    assert round_for_display(result["grand_total"]["total"]) == 7640.46


def test_square_feet_conversion_uses_exact_factor_without_rounding():
    assert square_feet(1.0) == pytest.approx(10.7639)
    assert square_feet(13.5) == pytest.approx(145.31265)
    assert square_feet(4.0) == pytest.approx(43.0556)


def test_paint_coats_and_wastage_scale_litres_but_not_labour():
    base_rate = {
        "category": "paint",
        "coverage_m2_per_litre": 10.0,
        "coats": 2.0,
        "wastage": 0.0,
        "price_per_litre": 100.0,
        "labour_per_sq_ft": 20.0,
    }

    no_waste = price_region(10.0, base_rate)
    with_waste = price_region(10.0, {**base_rate, "wastage": 0.1})

    assert no_waste["quantity"] == pytest.approx(2.0)
    assert with_waste["quantity"] == pytest.approx(2.2)
    assert with_waste["material_cost"] == pytest.approx(220.0)
    assert with_waste["labour_cost"] == no_waste["labour_cost"] == pytest.approx(10.0 * 10.7639 * 20.0)


def test_area_priced_material_wastage_applies_to_material_only():
    rate = {
        "category": "area",
        "wastage": 0.1,
        "price_per_sq_ft": 100.0,
        "labour_per_sq_ft": 50.0,
    }
    sq_ft = 10.0 * 10.7639

    line = price_region(10.0, rate)

    assert line["unit"] == "sq ft"
    assert line["area_m2"] == pytest.approx(10.0)
    assert line["area_sq_ft"] == pytest.approx(sq_ft)
    assert line["quantity"] == pytest.approx(sq_ft * 1.1)
    assert line["material_cost"] == pytest.approx(sq_ft * 1.1 * 100.0)
    assert line["labour_cost"] == pytest.approx(sq_ft * 50.0)
    assert line["total"] == pytest.approx(sq_ft * 1.1 * 100.0 + sq_ft * 50.0)


def test_tiles_are_ceil_after_wastage():
    assert tiles_needed(4.0, 600, 600, 0.1) == 13
    assert tiles_needed(4.0, 600, 600, 0.0) == 12


def test_tiles_guard_against_float_noise_before_ceil():
    raw = 4.32 / ((600 / 1000.0) * (600 / 1000.0))
    assert math.ceil(raw) == 13
    assert raw > 12.0

    assert tiles_needed(4.32, 600, 600, 0.0) == 12


def test_calculations_are_not_rounded_inside():
    rate = {
        "category": "paint",
        "coverage_m2_per_litre": 10.0,
        "coats": 2.0,
        "wastage": 0.0,
        "price_per_litre": 100.0,
        "labour_per_sq_ft": 10.0,
    }

    line = price_region(10.0 / 3.0, rate)

    assert line["quantity"] == pytest.approx(2.0 / 3.0)
    assert line["material_cost"] == pytest.approx(200.0 / 3.0)
    assert line["total"] == pytest.approx(line["material_cost"] + line["labour_cost"])
    assert line["material_cost"] != round_for_display(line["material_cost"])
    assert round_for_display(line["material_cost"]) == 66.67


def test_region_without_a_material_is_not_counted():
    regions = [
        region("wall", "wall", rect(0, 0, 200, 200)),
        region("window", "window", rect(50, 50, 150, 150)),
    ]

    result = estimate_design(
        (200, 200), regions, {"wall": "paint_blue_grey"}, 0.01, default_rates()
    )

    assert [line["region_id"] for line in result["regions"]] == ["wall"]
    assert result["regions"][0]["area_m2"] == pytest.approx((200 * 200 - 100 * 100) * 0.0001)
    assert result["grand_total"]["total"] == pytest.approx(result["regions"][0]["total"])
    assert result["grand_total"]["total"] == pytest.approx(
        result["grand_total"]["material_cost"] + result["grand_total"]["labour_cost"]
    )

    empty = estimate_design((200, 200), regions, {}, 0.01, default_rates())
    assert empty["regions"] == []
    assert empty["grand_total"] == {"material_cost": 0.0, "labour_cost": 0.0, "total": 0.0}


def test_gate_inside_wall_reduces_wall_area_and_can_have_its_own_material():
    regions = [
        region("wall", "wall", rect(0, 0, 400, 300)),
        region("gate", "gate", rect(100, 100, 200, 200)),
        region("pillar", "pillar", rect(300, 50, 340, 250)),
    ]
    wall_pixels = 400 * 300 - 100 * 100 - 40 * 200
    square_metres_per_pixel = 0.005 ** 2

    unassigned = estimate_design(
        (300, 400), regions, {"wall": "paint_blue_grey"}, 0.005, default_rates()
    )
    assert [line["region_id"] for line in unassigned["regions"]] == ["wall"]
    assert unassigned["regions"][0]["area_m2"] == pytest.approx(
        wall_pixels * square_metres_per_pixel
    )

    assigned = estimate_design(
        (300, 400),
        regions,
        {"wall": "paint_blue_grey", "gate": "texture_wood"},
        0.005,
        default_rates(),
    )
    lines = {line["region_id"]: line for line in assigned["regions"]}
    assert set(lines) == {"wall", "gate"}
    assert lines["wall"]["area_m2"] == pytest.approx(wall_pixels * square_metres_per_pixel)
    assert lines["gate"]["area_m2"] == pytest.approx(100 * 100 * square_metres_per_pixel)
    assert lines["gate"]["material"] == "texture_wood"
    assert lines["gate"]["unit"] == "sq ft"
    assert assigned["totals_by_category"]["area"]["total"] == pytest.approx(
        lines["gate"]["total"]
    )
    assert assigned["grand_total"]["total"] == pytest.approx(
        lines["wall"]["total"] + lines["gate"]["total"]
    )


def test_overlapping_regions_later_one_wins_in_estimate_areas():
    regions = [
        region("door", "door", rect(0, 0, 200, 300)),
        region("gate", "gate", rect(100, 100, 300, 300)),
    ]

    result = estimate_design(
        (400, 400),
        regions,
        {"door": "paint_blue_grey", "gate": "paint_sage"},
        0.01,
        default_rates(),
    )

    lines = {line["region_id"]: line for line in result["regions"]}
    # door: 60,000 - 20,000 overlap px -> 4.0 m2; gate owns its 40,000 px -> 4.0 m2
    assert lines["door"]["area_m2"] == pytest.approx(4.0)
    assert lines["gate"]["area_m2"] == pytest.approx(4.0)
    assert lines["door"]["material"] == "paint_blue_grey"
    assert lines["gate"]["material"] == "paint_sage"


def test_overlapping_wall_regions_do_not_double_count_area():
    regions = [
        region("wall-1", "wall", rect(0, 0, 400, 300)),
        region("wall-2", "wall", rect(200, 0, 600, 300)),
    ]

    result = estimate_design(
        (600, 800),
        regions,
        {"wall-1": "paint_sage", "wall-2": "texture_brick"},
        0.01,
        default_rates(),
    )

    lines = {line["region_id"]: line for line in result["regions"]}
    # wall-2 (later) owns the 200x300 = 60,000 px overlap (6.0 m2 at 0.01 m/px).
    assert lines["wall-1"]["area_m2"] == pytest.approx(6.0)
    assert lines["wall-2"]["area_m2"] == pytest.approx(12.0)
    assert lines["wall-1"]["area_m2"] + lines["wall-2"]["area_m2"] == pytest.approx(18.0)
    assert result["grand_total"]["total"] == pytest.approx(
        lines["wall-1"]["total"] + lines["wall-2"]["total"]
    )


def test_later_unassigned_region_still_removes_overlap_from_earlier_area():
    regions = [
        region("door", "door", rect(0, 0, 200, 300)),
        region("gate", "gate", rect(100, 100, 300, 300)),
    ]

    result = estimate_design(
        (400, 400), regions, {"door": "paint_blue_grey"}, 0.01, default_rates()
    )

    assert [line["region_id"] for line in result["regions"]] == ["door"]
    assert result["regions"][0]["area_m2"] == pytest.approx(4.0)


def test_editing_a_rate_changes_the_total():
    original = worked_example()
    edited = copy.deepcopy(default_rates())
    edited["materials"]["paint_blue_grey"]["price_per_litre"] = 500
    edited["materials"]["texture_tile"]["labour_per_sq_ft"] = 80

    result = worked_example(edited)
    paint, tile = result["regions"]

    assert paint["material_cost"] == pytest.approx(2.97 * 500)
    assert paint["labour_cost"] == pytest.approx(2615.6277)
    assert tile["material_cost"] == pytest.approx(1105.0)
    assert tile["labour_cost"] == pytest.approx(43.0556 * 80)
    expected_delta = 2.97 * 50 + 43.0556 * 20
    assert result["grand_total"]["total"] - original["grand_total"]["total"] == pytest.approx(
        expected_delta
    )
    assert result["totals_by_category"]["paint"]["total"] == pytest.approx(3952.1277 + 2.97 * 50)


@pytest.mark.parametrize("scale", [0, -0.005, float("nan"), float("inf")])
def test_invalid_scale_is_rejected(scale):
    with pytest.raises(EstimationError):
        estimate_design((700, 1500), [], {}, scale, default_rates())


def test_missing_rate_for_assigned_material_is_rejected():
    rates = default_rates()
    del rates["materials"]["paint_sage"]

    with pytest.raises(EstimationError, match="No rate found"):
        estimate_design(
            (700, 1500),
            [region("wall", "wall", rect(0, 0, 100, 100))],
            {"wall": "paint_sage"},
            0.005,
            rates,
        )
