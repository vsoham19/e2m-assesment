import io

import pytest
from PIL import Image

from app.materials import (
    MATERIAL_REGION_RULES,
    MATERIALS,
    allowed_region_types,
    material_allowed_on_region,
)
from app.rates import default_rates
from app.regions import REGION_TYPES

PHOTO_W, PHOTO_H = 800, 600
SQUARE_FEET_PER_SQUARE_METRE = 10.7639


def create_photo(client, width=PHOTO_W, height=PHOTO_H):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 130, 140)).save(buffer, "JPEG")
    response = client.post(
        "/api/photos", files={"file": ("house.jpg", buffer.getvalue(), "image/jpeg")}
    )
    assert response.status_code == 201
    return response.json()


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def add_region(client, photo_id, region_type, points):
    response = client.post(
        f"/api/photos/{photo_id}/regions", json={"type": region_type, "points": points}
    )
    assert response.status_code == 201
    return response.json()


def set_scale(client, photo_id):
    # 400 px = 2.0 m -> 0.005 m/px, so 160,000 px (400x400) = 4.0 m2.
    response = client.put(
        f"/api/photos/{photo_id}/scale",
        json={"top": {"x": 100, "y": 100}, "bottom": {"x": 100, "y": 500}, "height_m": 2.0},
    )
    assert response.status_code == 200
    assert response.json()["scale"]["metres_per_pixel"] == pytest.approx(0.005)
    return response.json()


def put_design(client, photo_id, design):
    return client.put(f"/api/photos/{photo_id}/design", json=design)


def test_catalog_and_default_rates_cover_every_material_with_coverage_and_aliases():
    rates = default_rates()

    assert rates["version"] == 2
    assert len(MATERIALS) == 21
    ids = [material["id"] for material in MATERIALS]
    assert len(set(ids)) == 21
    paints = [material["id"] for material in MATERIALS if material["category"] == "paint"]
    textures = [
        material["id"] for material in MATERIALS if material["category"] == "texture"
    ]
    assert len(paints) == 15
    assert len(textures) == 6
    assert {
        "paint_ivory",
        "paint_light_grey",
        "paint_beige",
        "paint_mustard",
        "paint_brick_red",
        "paint_navy_blue",
        "paint_olive_green",
        "paint_peach",
    } <= set(paints)
    assert {"texture_brick", "texture_concrete", "texture_slate"} <= set(textures)
    assert "paint_custom" in paints

    assert set(rates["materials"]) == set(ids)
    for material in MATERIALS:
        assert material["name"].strip()
        assert material["aliases"]
        assert all(isinstance(alias, str) and alias.strip() for alias in material["aliases"])
        rate = rates["materials"][material["id"]]
        expected_category = (
            "paint"
            if material["category"] == "paint"
            else "tile"
            if material["id"] == "texture_tile"
            else "area"
        )
        assert rate["category"] == expected_category
        assert rate["wastage"] >= 0
        assert rate["labour_per_sq_ft"] > 0
        if expected_category == "paint":
            assert rate["coverage_m2_per_litre"] > 0
            assert rate["coats"] > 0
            assert rate["price_per_litre"] > 0
        elif expected_category == "tile":
            assert rate["tile_width_mm"] > 0
            assert rate["tile_height_mm"] > 0
            assert rate["price_per_piece"] > 0
        else:
            assert rate["price_per_sq_ft"] > 0

    assert rates["materials"]["paint_ivory"] == {
        "category": "paint",
        "coverage_m2_per_litre": 11,
        "coats": 2,
        "wastage": 0.1,
        "price_per_litre": 440,
        "labour_per_sq_ft": 16,
    }
    assert rates["materials"]["paint_light_grey"] == {
        "category": "paint",
        "coverage_m2_per_litre": 10,
        "coats": 2,
        "wastage": 0.1,
        "price_per_litre": 430,
        "labour_per_sq_ft": 17,
    }
    assert rates["materials"]["paint_beige"] == {
        "category": "paint",
        "coverage_m2_per_litre": 10,
        "coats": 2,
        "wastage": 0.1,
        "price_per_litre": 455,
        "labour_per_sq_ft": 18,
    }
    assert rates["materials"]["paint_mustard"] == {
        "category": "paint",
        "coverage_m2_per_litre": 9,
        "coats": 2,
        "wastage": 0.12,
        "price_per_litre": 510,
        "labour_per_sq_ft": 20,
    }
    assert rates["materials"]["paint_brick_red"] == {
        "category": "paint",
        "coverage_m2_per_litre": 9,
        "coats": 2,
        "wastage": 0.12,
        "price_per_litre": 530,
        "labour_per_sq_ft": 20,
    }
    assert rates["materials"]["paint_navy_blue"] == {
        "category": "paint",
        "coverage_m2_per_litre": 9,
        "coats": 2,
        "wastage": 0.12,
        "price_per_litre": 560,
        "labour_per_sq_ft": 20,
    }
    assert rates["materials"]["paint_olive_green"] == {
        "category": "paint",
        "coverage_m2_per_litre": 9,
        "coats": 2,
        "wastage": 0.12,
        "price_per_litre": 500,
        "labour_per_sq_ft": 19,
    }
    assert rates["materials"]["paint_peach"] == {
        "category": "paint",
        "coverage_m2_per_litre": 10,
        "coats": 2,
        "wastage": 0.1,
        "price_per_litre": 470,
        "labour_per_sq_ft": 18,
    }
    assert rates["materials"]["paint_custom"] == {
        "category": "paint",
        "coverage_m2_per_litre": 10,
        "coats": 2,
        "wastage": 0.1,
        "price_per_litre": 470,
        "labour_per_sq_ft": 18,
    }
    assert rates["materials"]["texture_brick"] == {
        "category": "area",
        "wastage": 0.1,
        "price_per_sq_ft": 165,
        "labour_per_sq_ft": 70,
    }
    assert rates["materials"]["texture_concrete"] == {
        "category": "area",
        "wastage": 0.08,
        "price_per_sq_ft": 140,
        "labour_per_sq_ft": 62,
    }
    assert rates["materials"]["texture_slate"] == {
        "category": "area",
        "wastage": 0.1,
        "price_per_sq_ft": 210,
        "labour_per_sq_ft": 75,
    }


def test_material_region_rule_table_matches_documented_rules():
    no_window = set(REGION_TYPES) - {"window"}
    stone_tile = {"wall", "pillar", "parapet", "balcony", "roof_edge"}
    brick_like = {"wall", "pillar", "parapet", "roof_edge"}
    expected = {
        material["id"]: no_window
        for material in MATERIALS
        if material["category"] == "paint"
    }
    expected.update(
        {
            "texture_stone": stone_tile,
            "texture_tile": stone_tile,
            "texture_wood": {"door", "gate", "balcony"},
            "texture_brick": brick_like,
            "texture_concrete": brick_like,
            "texture_slate": brick_like,
        }
    )

    assert len(expected) == 21
    assert set(MATERIAL_REGION_RULES) == set(expected)
    for material_id, allowed in expected.items():
        assert set(allowed_region_types(material_id)) == allowed
        for region_type in REGION_TYPES:
            assert material_allowed_on_region(material_id, region_type) is (
                region_type in allowed
            )
    assert all("window" not in allowed_region_types(item["id"]) for item in MATERIALS)


def test_materials_endpoint_exposes_the_shared_rule_table(client):
    response = client.get("/api/materials")

    assert response.status_code == 200
    materials = response.json()
    assert len(materials) == 21
    by_id = {item["id"]: item for item in materials}
    assert set(by_id) == set(MATERIAL_REGION_RULES)
    for material_id, allowed in MATERIAL_REGION_RULES.items():
        assert by_id[material_id]["allowed_region_types"] == sorted(allowed)
    assert by_id["paint_custom"]["custom"] is True
    assert "hex" not in by_id["paint_custom"]
    assert "allowed_region_types" not in MATERIALS[0]


def test_every_material_renders_and_estimates(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 400, 400))
    door = add_region(client, photo["id"], "door", rect(450, 200, 650, 450))

    expected_area = {
        wall["id"]: 4.0,
        door["id"]: 200 * 250 * 0.000025,
    }
    for material in MATERIALS:
        material_id = material["id"]
        target = door if material_id == "texture_wood" else wall
        entry = {"region_id": target["id"], "material_id": material_id}
        if material_id == "paint_custom":
            entry["color"] = "#336699"

        saved = put_design(client, photo["id"], [entry])
        assert saved.status_code == 200, material_id
        assert saved.json() == [entry]

        rendered = client.post(f"/api/photos/{photo['id']}/render")
        assert rendered.status_code == 200, material_id
        assert rendered.json()["render"]["duration_ms"] > 0, material_id
        image = client.get(f"/api/photos/{photo['id']}/render")
        assert image.status_code == 200, material_id
        assert image.headers["content-type"] == "image/jpeg"
        assert image.content[:2] == b"\xff\xd8"

        estimate = client.get(f"/api/photos/{photo['id']}/estimate")
        assert estimate.status_code == 200, material_id
        lines = estimate.json()["regions"]
        assert len(lines) == 1, material_id
        line = lines[0]
        assert line["region_id"] == target["id"]
        assert line["material"] == material_id
        assert line["material_name"] == material["name"]
        assert line["area_m2"] == pytest.approx(expected_area[target["id"]])
        assert line["quantity"] > 0
        assert line["unit"] in {"litres", "tiles", "sq ft"}
        assert line["material_cost"] > 0, material_id
        assert line["labour_cost"] == pytest.approx(line["area_sq_ft"] * (
            default_rates()["materials"][material_id]["labour_per_sq_ft"]
        ))
        assert line["total"] == pytest.approx(line["material_cost"] + line["labour_cost"])


def test_new_texture_brick_estimate_matches_hand_calculation(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 400, 400))
    assert (
        put_design(client, photo["id"], [{"region_id": wall["id"], "material_id": "texture_brick"}])
        .status_code
        == 200
    )

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 200
    body = response.json()
    line = body["regions"][0]
    # 4.0 m2 wall: 4.0 * 10.7639 = 43.0556 sq ft
    # Brick rate: 165/sq ft, +10 % wastage, 70/sq ft labour.
    area_sq_ft = 4.0 * SQUARE_FEET_PER_SQUARE_METRE
    quantity = area_sq_ft * 1.1
    material_cost = quantity * 165
    labour_cost = area_sq_ft * 70
    total = material_cost + labour_cost

    assert line["material"] == "texture_brick"
    assert line["material_name"] == "Brick"
    assert line["category"] == "area"
    assert line["area_m2"] == pytest.approx(4.0)
    assert line["area_sq_ft"] == pytest.approx(43.0556)
    assert line["quantity"] == pytest.approx(47.36116)
    assert line["unit"] == "sq ft"
    assert line["material_cost"] == pytest.approx(7814.5914)
    assert line["labour_cost"] == pytest.approx(3013.892)
    assert line["total"] == pytest.approx(10828.4834)
    assert line["total"] == pytest.approx(total)
    assert body["grand_total"]["total"] == pytest.approx(10828.4834)
    assert body["totals_by_category"]["area"]["total"] == pytest.approx(10828.4834)
    assert body["rates_version"] == 2


def test_custom_colour_design_validation_estimate_and_render_hash(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 400, 400))
    window = add_region(client, photo["id"], "window", rect(500, 50, 650, 200))
    design_url = f"/api/photos/{photo['id']}/design"
    valid = [{"region_id": wall["id"], "material_id": "paint_custom", "color": "#A1B2C3"}]
    normalized = [
        {"region_id": wall["id"], "material_id": "paint_custom", "color": "#a1b2c3"}
    ]

    saved = put_design(client, photo["id"], valid)
    assert saved.status_code == 200
    assert saved.json() == normalized
    assert client.get(design_url).json() == normalized
    designs = client.get(f"/api/photos/{photo['id']}/designs").json()
    assert designs[0]["assignments"] == normalized

    invalid_cases = [
        (
            [{"region_id": wall["id"], "material_id": "paint_custom", "color": "#12345"}],
            "Invalid colour",
        ),
        (
            [{"region_id": wall["id"], "material_id": "paint_custom", "color": "red"}],
            "Invalid colour",
        ),
        (
            [{"region_id": wall["id"], "material_id": "paint_sage", "color": "#a1b2c3"}],
            "only allowed for the custom paint",
        ),
        (
            [{"region_id": wall["id"], "material_id": "paint_sage", "color": "#abc"}],
            "only allowed for the custom paint",
        ),
        (
            [{"region_id": window["id"], "material_id": "paint_custom", "color": "#a1b2c3"}],
            "not allowed",
        ),
    ]
    for design, message in invalid_cases:
        rejected = put_design(client, photo["id"], design)
        assert rejected.status_code == 400
        assert message in rejected.json()["detail"]
        assert client.get(design_url).json() == normalized

    missing_colour = put_design(
        client, photo["id"], [{"region_id": wall["id"], "material_id": "paint_custom"}]
    )
    assert missing_colour.status_code == 400
    assert "Custom paint needs a #RRGGBB colour value." in missing_colour.json()["detail"]
    assert client.get(design_url).json() == normalized

    design_id = designs[0]["id"]
    patch_url = f"/api/photos/{photo['id']}/designs/{design_id}"
    bad_patch = client.patch(
        patch_url,
        json={
            "assignments": [
                {"region_id": wall["id"], "material_id": "paint_custom", "color": "zzz"}
            ]
        },
    )
    assert bad_patch.status_code == 400
    assert "hex" in bad_patch.json()["detail"].lower()
    assert client.get(design_url).json() == normalized

    good_patch = client.patch(
        patch_url,
        json={
            "assignments": [
                {"region_id": wall["id"], "material_id": "paint_custom", "color": "#00FF00"}
            ]
        },
    )
    assert good_patch.status_code == 200
    assert good_patch.json()["assignments"] == [
        {"region_id": wall["id"], "material_id": "paint_custom", "color": "#00ff00"}
    ]
    stored = client.get(f"/api/photos/{photo['id']}/designs").json()[0]
    assert stored["assignments"] == [
        {"region_id": wall["id"], "material_id": "paint_custom", "color": "#00ff00"}
    ]

    # Custom colour is priced with the generic custom paint rate.
    estimate = client.get(f"/api/photos/{photo['id']}/estimate").json()
    line = estimate["regions"][0]
    area_sq_ft = 4.0 * SQUARE_FEET_PER_SQUARE_METRE
    quantity = 4.0 / 10 * 2 * 1.1
    assert line["material"] == "paint_custom"
    assert line["material_name"] == "Custom colour"
    assert line["category"] == "paint"
    assert line["area_m2"] == pytest.approx(4.0)
    assert line["quantity"] == pytest.approx(0.88)
    assert line["unit"] == "litres"
    assert line["material_cost"] == pytest.approx(0.88 * 470)
    assert line["labour_cost"] == pytest.approx(area_sq_ft * 18)
    assert line["total"] == pytest.approx(0.88 * 470 + area_sq_ft * 18)

    # Rendering is deterministic for the same colour, stale when the colour changes,
    # and the colour is part of the render input hash.
    first = client.post(f"/api/photos/{photo['id']}/render")
    assert first.status_code == 200
    hash_one = first.json()["render"]["input_hash"]
    assert hash_one
    assert client.get(f"/api/photos/{photo['id']}/designs").json()[0]["render"]["stale"] is False
    again = client.post(f"/api/photos/{photo['id']}/render")
    assert again.status_code == 200
    assert again.json()["render"]["input_hash"] == hash_one

    recoloured = client.patch(
        patch_url,
        json={
            "assignments": [
                {"region_id": wall["id"], "material_id": "paint_custom", "color": "#0000FF"}
            ]
        },
    )
    assert recoloured.status_code == 200
    assert recoloured.json()["render"]["stale"] is True
    second = client.post(f"/api/photos/{photo['id']}/render")
    assert second.status_code == 200
    hash_two = second.json()["render"]["input_hash"]
    assert hash_two != hash_one
    final = client.get(f"/api/photos/{photo['id']}/designs").json()[0]
    assert final["render"]["input_hash"] == hash_two
    assert final["render"]["stale"] is False


def test_design_endpoints_enforce_material_region_rules(client):
    photo = create_photo(client)
    regions = {
        region_type: add_region(client, photo["id"], region_type, rect(10, 10, 200, 150))
        for region_type in REGION_TYPES
    }
    allowed_pairs = [
        ("paint_ivory", "wall"),
        ("paint_navy_blue", "pillar"),
        ("paint_peach", "parapet"),
        ("paint_mustard", "balcony"),
        ("paint_sage", "roof_edge"),
        ("paint_sage", "door"),
        ("paint_sage", "gate"),
        ("paint_sage", "other"),
        ("texture_stone", "wall"),
        ("texture_stone", "pillar"),
        ("texture_stone", "parapet"),
        ("texture_stone", "balcony"),
        ("texture_stone", "roof_edge"),
        ("texture_tile", "wall"),
        ("texture_tile", "balcony"),
        ("texture_wood", "door"),
        ("texture_wood", "gate"),
        ("texture_wood", "balcony"),
        ("texture_brick", "wall"),
        ("texture_concrete", "pillar"),
        ("texture_slate", "parapet"),
        ("texture_slate", "roof_edge"),
    ]
    rejected_pairs = [
        ("paint_ivory", "window"),
        ("paint_custom", "window"),
        ("paint_sage", "window"),
        ("texture_stone", "window"),
        ("texture_stone", "door"),
        ("texture_stone", "gate"),
        ("texture_stone", "other"),
        ("texture_tile", "window"),
        ("texture_tile", "door"),
        ("texture_tile", "gate"),
        ("texture_tile", "other"),
        ("texture_wood", "wall"),
        ("texture_wood", "window"),
        ("texture_wood", "pillar"),
        ("texture_wood", "parapet"),
        ("texture_wood", "roof_edge"),
        ("texture_wood", "other"),
        ("texture_brick", "window"),
        ("texture_brick", "door"),
        ("texture_brick", "gate"),
        ("texture_brick", "balcony"),
        ("texture_concrete", "window"),
        ("texture_concrete", "door"),
        ("texture_concrete", "gate"),
        ("texture_concrete", "balcony"),
        ("texture_concrete", "other"),
        ("texture_slate", "window"),
        ("texture_slate", "door"),
        ("texture_slate", "gate"),
        ("texture_slate", "balcony"),
        ("texture_slate", "other"),
    ]

    last_accepted = None
    for material_id, region_type in allowed_pairs:
        entry = {"region_id": regions[region_type]["id"], "material_id": material_id}
        if material_id == "paint_custom":
            entry["color"] = "#a1b2c3"
        response = put_design(client, photo["id"], [entry])
        assert response.status_code == 200, (material_id, region_type)
        assert response.json() == [entry]
        last_accepted = [entry]

    for material_id, region_type in rejected_pairs:
        entry = {"region_id": regions[region_type]["id"], "material_id": material_id}
        if material_id == "paint_custom":
            entry["color"] = "#a1b2c3"
        response = put_design(client, photo["id"], [entry])
        assert response.status_code == 400, (material_id, region_type)
        assert "not allowed" in response.json()["detail"].lower()
        assert f"'{region_type}'" in response.json()["detail"]
        assert client.get(f"/api/photos/{photo['id']}/design").json() == last_accepted

    design_id = client.get(f"/api/photos/{photo['id']}/designs").json()[0]["id"]
    patch = client.patch(
        f"/api/photos/{photo['id']}/designs/{design_id}",
        json={
            "assignments": [
                {"region_id": regions["wall"]["id"], "material_id": "texture_wood"}
            ]
        },
    )
    assert patch.status_code == 400
    assert "not allowed" in patch.json()["detail"].lower()
    assert client.get(f"/api/photos/{photo['id']}/design").json() == last_accepted
