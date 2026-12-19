import json
import re
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.estimate import estimate_design
from app.rates import default_rates
from app.report import (
    DISCLAIMER,
    MEASUREMENT_STATEMENT,
    NOT_INCLUDED,
    build_report_data,
    region_labels,
    report_reference,
)
from app.render import render_input_hash

GENERATED_AT = datetime(2026, 12, 19, 10, 30, tzinfo=timezone.utc)


def dec(value):
    return Decimal(str(value))


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def region(region_id, region_type, points):
    return {"id": region_id, "type": region_type, "points": points}


WORKED_REGIONS = [
    region("wall", "wall", rect(0, 0, 1000, 600)),
    region("window", "window", rect(300, 300, 600, 500)),
    region("terrace", "wall", rect(1050, 100, 1450, 500)),
]
WORKED_ASSIGNMENTS = [
    {"region_id": "wall", "material_id": "paint_blue_grey"},
    {"region_id": "terrace", "material_id": "texture_tile"},
]
WORKED_PHOTO = {
    "id": "1c4dc91e000000000000000000000000",
    "filename": "house.jpg",
    "width": 1500,
    "height": 700,
    "regions": WORKED_REGIONS,
    "scale": {
        "metres_per_pixel": 0.005,
        "height_m": 2.1,
        "top": {"x": 100, "y": 100},
        "bottom": {"x": 100, "y": 520},
    },
}
WORKED_DESIGN = {"id": "7a54d6bf000000000000000000000000", "name": "Design 1"}


def worked_estimate(rates=None):
    rates = rates or default_rates()
    resolved = {item["region_id"]: item["material_id"] for item in WORKED_ASSIGNMENTS}
    return estimate_design((700, 1500), WORKED_REGIONS, resolved, 0.005, rates)


def worked_report_data():
    rates = default_rates()
    return build_report_data(
        photo=WORKED_PHOTO,
        design=WORKED_DESIGN,
        rates=rates,
        estimate=worked_estimate(rates),
        before_image_path="before.jpg",
        after_image_path="after.jpg",
        generated_at=GENERATED_AT,
    )


def test_reference_number_is_built_from_photo_and_design_ids_and_is_stable():
    reference = report_reference("1c4dc91eaaaa0000", "7a54d6bfbbbb0000")

    assert reference == "RE-1C4DC91E-D7A54"
    assert re.fullmatch(r"RE-[0-9A-F]{8}-D[0-9A-F]{4}", reference)
    assert report_reference("1c4dc91eaaaa0000", "7a54d6bfbbbb0000") == reference
    assert report_reference("1c4dc91eaaaa0000", "9999ffff00000000") != reference
    assert report_reference("ffffffffaaaa0000", "7a54d6bfbbbb0000") != reference


def test_worked_example_report_header_and_summary_under_new_rounding_rule():
    data = worked_report_data()

    assert data["title"] == "Exterior Renovation Estimate"
    assert data["title"] != WORKED_PHOTO["filename"]
    assert data["reference"] == "RE-1C4DC91E-D7A54"
    assert data["date"] == "19 December 2026"
    assert data["project"] == "house.jpg"
    assert data["design"] == {"id": WORKED_DESIGN["id"], "name": "Design 1"}
    assert data["currency"] == "INR"
    assert data["rates_version"] == 2
    assert "placeholder" in data["rates_label"].lower()

    assert data["summary"] == {
        "grand_total": 7640.47,
        "total_area_sqm": 17.5,
        "area_unit": "sq m",
        "materials": ["Blue Grey", "Ceramic Tile"],
    }
    assert data["grand_total"] == 7640.47

    assert data["images"]["before"] == "before.jpg"
    assert data["images"]["after"] == "after.jpg"
    assert data["images"]["before_caption"] == "Before: original photo."
    assert 'Design 1' in data["images"]["after_caption"]
    assert "not a prediction" in data["images"]["after_caption"]

    assert data["measurement_basis"] == {
        "reference_text": "Reference object: door, 2.1 m over 420 px.",
        "scale_text": "Scale: 1 px = 0.005 m.",
        "statement": MEASUREMENT_STATEMENT,
    }
    assert "approximate" in MEASUREMENT_STATEMENT
    assert "reference object" in MEASUREMENT_STATEMENT
    assert "camera angle" in MEASUREMENT_STATEMENT
    assert data["not_included"] == list(NOT_INCLUDED)
    assert data["not_included"] == [
        "Surface preparation and primer",
        "Scaffolding",
        "Removal and disposal of old material",
        "Taxes",
    ]
    assert data["disclaimer"] == DISCLAIMER
    assert "advisory" in data["disclaimer"]
    assert "not a legally binding quote" in data["disclaimer"]
    assert "illustration" in data["disclaimer"]
    assert "m²" not in json.dumps(data, ensure_ascii=False)


def test_worked_example_report_lines_group_subtotals_and_grand_total():
    data = worked_report_data()

    assert [group["key"] for group in data["groups"]] == ["paint", "tile"]
    paint_group, tile_group = data["groups"]
    assert paint_group["title"] == "Paint"
    assert paint_group["subtotal"] == 3952.13
    assert len(paint_group["items"]) == 1

    paint = paint_group["items"][0]
    assert paint == {
        "item_no": 1,
        "region_id": "wall",
        "region_label": "Wall 1",
        "region_type": "wall",
        "material": "Blue Grey",
        "material_id": "paint_blue_grey",
        "description": "Wall 1 — Blue Grey",
        "area_sqm": 13.5,
        "area_sqft": 145.31,
        "quantity": 2.97,
        "unit": "litres",
        "unit_rate": {
            "material": 450.0,
            "material_unit": "litre",
            "labour": 18.0,
            "labour_unit": "sq ft",
        },
        "material_amount": 1336.5,
        "labour_amount": 2615.63,
        "line_total": 3952.13,
    }

    assert tile_group["title"] == "Tile"
    assert tile_group["subtotal"] == 3688.34
    tile = tile_group["items"][0]
    assert tile["item_no"] == 1
    assert tile["region_label"] == "Wall 2"
    assert tile["description"] == "Wall 2 — Ceramic Tile"
    assert tile["area_sqm"] == 4.0
    assert tile["area_sqft"] == 43.06
    assert tile["quantity"] == 13
    assert tile["unit"] == "tiles"
    assert tile["unit_rate"] == {
        "material": 85.0,
        "material_unit": "piece",
        "labour": 60.0,
        "labour_unit": "sq ft",
    }
    assert tile["material_amount"] == 1105.0
    assert tile["labour_amount"] == 2583.34
    assert tile["line_total"] == 3688.34

    assert data["totals"] == [
        {"key": "paint", "title": "Paint", "amount": 3952.13},
        {"key": "tile", "title": "Tile", "amount": 3688.34},
    ]
    # New rounding rule: totals are sums of the displayed rounded lines.
    assert dec(3952.13) + dec(3688.34) == dec(data["grand_total"])
    assert data["grand_total"] == 7640.47
    assert data["summary"]["grand_total"] == 7640.47


def test_report_numbers_come_from_estimate_result_without_recalculation():
    rates = default_rates()
    estimate = worked_estimate(rates)

    data = build_report_data(
        photo=WORKED_PHOTO,
        design=WORKED_DESIGN,
        rates=rates,
        estimate=estimate,
        before_image_path="before.jpg",
        after_image_path="after.jpg",
        generated_at=GENERATED_AT,
    )

    paint_line = estimate["regions"][0]
    item = data["groups"][0]["items"][0]
    assert item["quantity"] == round(paint_line["quantity"], 2)
    assert item["area_sqm"] == round(paint_line["area_m2"], 2)
    assert item["material_amount"] == round(paint_line["material_cost"], 2)
    assert item["labour_amount"] == round(paint_line["labour_cost"], 2)


def test_lines_add_up_exactly_to_subtotals_and_grand_total_for_many_lines():
    regions = [
        region("r1", "wall", rect(0, 0, 333, 211)),
        region("r2", "wall", rect(400, 0, 777, 199)),
        region("r3", "wall", rect(0, 300, 251, 533)),
        region("r4", "wall", rect(400, 300, 733, 566)),
        region("r5", "wall", rect(800, 0, 991, 287)),
        region("r6", "wall", rect(800, 320, 1030, 501)),
        region("r7", "wall", rect(300, 600, 611, 777)),
    ]
    assignments = {
        "r1": "paint_blue_grey",
        "r2": "paint_sage",
        "r3": "paint_terracotta",
        "r4": "texture_tile",
        "r5": "texture_tile",
        "r6": "texture_stone",
        "r7": "texture_wood",
    }
    rates = default_rates()
    estimate = estimate_design((800, 1100), regions, assignments, 0.005, rates)
    photo = {
        "id": "abcdef1234567890",
        "filename": "many-lines.jpg",
        "regions": regions,
        "scale": {"metres_per_pixel": 0.005, "height_m": 2.1},
    }

    data = build_report_data(
        photo=photo,
        design={"id": "1234abcd00000000", "name": "Many lines"},
        rates=rates,
        estimate=estimate,
        before_image_path="before.jpg",
        after_image_path="after.jpg",
        generated_at=GENERATED_AT,
    )

    assert [group["key"] for group in data["groups"]] == ["paint", "tile", "area"]
    assert [len(group["items"]) for group in data["groups"]] == [3, 2, 2]
    assert [item["item_no"] for item in data["groups"][0]["items"]] == [1, 2, 3]
    assert [item["item_no"] for item in data["groups"][1]["items"]] == [1, 2]
    assert [item["item_no"] for item in data["groups"][2]["items"]] == [1, 2]

    running_grand_total = Decimal("0.00")
    area_total = Decimal("0.00")
    for group in data["groups"]:
        running_subtotal = Decimal("0.00")
        for item in group["items"]:
            assert dec(item["line_total"]) == dec(item["material_amount"]) + dec(item["labour_amount"])
            running_subtotal += dec(item["line_total"])
            area_total += dec(item["area_sqm"])
        assert dec(group["subtotal"]) == running_subtotal
        running_grand_total += dec(group["subtotal"])

    assert [dec(row["amount"]) for row in data["totals"]] == [
        dec(group["subtotal"]) for group in data["groups"]
    ]
    assert dec(data["grand_total"]) == running_grand_total
    assert dec(data["summary"]["grand_total"]) == running_grand_total
    assert dec(data["summary"]["total_area_sqm"]) == area_total
    assert data["summary"]["materials"] == [
        "Blue Grey",
        "Sage Green",
        "Terracotta",
        "Ceramic Tile",
        "Stone Cladding",
        "Wood Panels",
    ]
    assert data["grand_total"] != sum(
        round(line["total"], 2) for line in estimate["regions"]
    )


def test_grouping_and_numbering_follow_region_creation_order():
    regions = [
        region("w1", "wall", rect(0, 0, 200, 200)),
        region("w2", "wall", rect(250, 0, 450, 200)),
        region("win1", "window", rect(500, 0, 600, 150)),
        region("w3", "wall", rect(650, 0, 850, 200)),
    ]
    assignments = {
        "w1": "paint_sage",
        "w2": "paint_sand",
        "w3": "paint_blue_grey",
        "win1": "texture_tile",
    }
    rates = default_rates()
    estimate = estimate_design((800, 1000), regions, assignments, 0.005, rates)
    photo = {
        "id": "1111222233334444",
        "filename": "numbering.jpg",
        "regions": regions,
        "scale": {"metres_per_pixel": 0.005, "height_m": 2.1},
    }

    data = build_report_data(
        photo=photo,
        design={"id": "aaaabbbbccccdddd", "name": "Order test"},
        rates=rates,
        estimate=estimate,
        before_image_path="before.jpg",
        after_image_path="after.jpg",
        generated_at=GENERATED_AT,
    )

    assert region_labels(regions) == {
        "w1": "Wall 1",
        "w2": "Wall 2",
        "win1": "Window 1",
        "w3": "Wall 3",
    }
    paint_group, tile_group = data["groups"]
    assert [item["description"] for item in paint_group["items"]] == [
        "Wall 1 — Sage Green",
        "Wall 2 — Sandstone Beige",
        "Wall 3 — Blue Grey",
    ]
    assert [item["item_no"] for item in paint_group["items"]] == [1, 2, 3]
    assert [item["description"] for item in tile_group["items"]] == [
        "Window 1 — Ceramic Tile"
    ]


def test_empty_design_and_plain_scale_are_handled():
    rates = default_rates()
    estimate = estimate_design((700, 1500), [], {}, 0.005, rates)
    photo = {
        "id": "1c4dc91e00000000",
        "filename": "",
        "regions": [],
        "scale": {"metres_per_pixel": 0.01},
    }

    data = build_report_data(
        photo=photo,
        design={"id": "7a54d6bf00000000", "name": "Empty design"},
        rates=rates,
        estimate=estimate,
        before_image_path="b.jpg",
        after_image_path="a.jpg",
        generated_at=datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc),
    )

    assert data["date"] == "2 January 2026"
    assert data["project"] == "Photo 1c4dc91e"
    assert data["groups"] == []
    assert data["totals"] == []
    assert data["grand_total"] == 0.0
    assert data["summary"] == {
        "grand_total": 0.0,
        "total_area_sqm": 0.0,
        "area_unit": "sq m",
        "materials": [],
    }
    assert data["measurement_basis"]["reference_text"] == "Reference object: door."
    assert data["measurement_basis"]["scale_text"] == "Scale: 1 px = 0.01 m."


def test_render_input_hash_is_order_independent_and_sensitive_to_changes():
    base = render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS)

    reordered = list(reversed(WORKED_ASSIGNMENTS))
    assert render_input_hash(list(reversed(WORKED_REGIONS)), reordered) == base

    changed_material = [
        {"region_id": "wall", "material_id": "paint_sage"},
        {"region_id": "terrace", "material_id": "texture_tile"},
    ]
    assert render_input_hash(WORKED_REGIONS, changed_material) != base

    added_region = WORKED_REGIONS + [region("extra", "other", rect(10, 10, 20, 20))]
    assert render_input_hash(added_region, WORKED_ASSIGNMENTS) != base


def test_render_input_hash_includes_paint_cleanup_strength():
    base = render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS)

    assert render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS, 60) == base
    assert render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS, 0) != base
    assert render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS, 100) != base
    assert render_input_hash(WORKED_REGIONS, WORKED_ASSIGNMENTS, 0) != render_input_hash(
        WORKED_REGIONS, WORKED_ASSIGNMENTS, 100
    )
