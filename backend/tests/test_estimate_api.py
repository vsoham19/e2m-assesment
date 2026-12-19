import copy
import io

import pytest
from PIL import Image

from app import store
from app.rates import default_rates, round_for_display


def create_photo(client):
    buffer = io.BytesIO()
    Image.new("RGB", (1500, 700), (120, 130, 140)).save(buffer, "JPEG")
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
    response = client.put(
        f"/api/photos/{photo_id}/scale",
        json={"top": {"x": 100, "y": 100}, "bottom": {"x": 100, "y": 520}, "height_m": 2.1},
    )
    assert response.status_code == 200
    return response.json()


def rates_payload(rates=None):
    rates = copy.deepcopy(rates or default_rates())
    return {
        "currency": rates["currency"],
        "label": rates["label"],
        "materials": rates["materials"],
    }


def setup_worked_example(client):
    photo = create_photo(client)
    assert set_scale(client, photo["id"])["scale"]["metres_per_pixel"] == pytest.approx(0.005)
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    window = add_region(client, photo["id"], "window", rect(300, 300, 600, 500))
    terrace = add_region(client, photo["id"], "wall", rect(1050, 100, 1450, 500))
    design = [
        {"region_id": wall["id"], "material_id": "paint_blue_grey"},
        {"region_id": terrace["id"], "material_id": "texture_tile"},
    ]
    assert client.put(f"/api/photos/{photo['id']}/design", json=design).status_code == 200
    return photo, wall, window, terrace


def test_estimate_without_scale_returns_400(client):
    photo = create_photo(client)

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 400
    assert "set the scale first" in response.json()["detail"].lower()


def test_estimate_for_unknown_photo_returns_404(client):
    response = client.get("/api/photos/does-not-exist/estimate")

    assert response.status_code == 404


def test_estimate_with_no_regions_returns_empty_totals(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 200
    body = response.json()
    assert body["regions"] == []
    assert body["grand_total"] == {"material_cost": 0.0, "labour_cost": 0.0, "total": 0.0}
    assert body["totals_by_category"]["paint"]["total"] == 0
    assert body["rates_version"] == 2
    assert body["currency"] == "INR"


def test_estimate_matches_worked_example(client):
    photo, wall, window, terrace = setup_worked_example(client)

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 200
    body = response.json()
    assert body["photo_id"] == photo["id"]
    assert body["currency"] == "INR"
    assert body["rates_version"] == 2
    assert "placeholder" in body["rates_label"].lower()
    assert body["metres_per_pixel"] == pytest.approx(0.005)

    assert [line["region_id"] for line in body["regions"]] == [wall["id"], terrace["id"]]
    paint, tile = body["regions"]

    assert set(paint) == {
        "region_id",
        "type",
        "material",
        "material_name",
        "category",
        "area_m2",
        "area_sq_ft",
        "quantity",
        "unit",
        "material_cost",
        "labour_cost",
        "total",
    }
    assert paint["type"] == "wall"
    assert paint["material"] == "paint_blue_grey"
    assert paint["area_m2"] == pytest.approx(13.5)
    assert paint["area_sq_ft"] == pytest.approx(145.31265)
    assert paint["quantity"] == pytest.approx(2.97)
    assert paint["unit"] == "litres"
    assert paint["material_cost"] == pytest.approx(1336.5)
    assert paint["labour_cost"] == pytest.approx(2615.6277)
    assert paint["total"] == pytest.approx(3952.1277)

    assert tile["material"] == "texture_tile"
    assert tile["area_m2"] == pytest.approx(4.0)
    assert tile["quantity"] == 13
    assert tile["unit"] == "tiles"
    assert tile["material_cost"] == pytest.approx(1105.0)
    assert tile["labour_cost"] == pytest.approx(2583.336)
    assert tile["total"] == pytest.approx(3688.336)

    assert body["totals_by_category"]["paint"]["total"] == pytest.approx(3952.1277)
    assert body["totals_by_category"]["tile"]["total"] == pytest.approx(3688.336)
    assert body["totals_by_category"]["area"]["total"] == 0
    assert body["grand_total"]["total"] == pytest.approx(7640.4637)
    assert round_for_display(body["grand_total"]["total"]) == 7640.46


def test_estimate_cuts_non_wall_regions_out_of_wall_and_counts_their_own_material(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 400, 300))
    gate = add_region(client, photo["id"], "gate", rect(100, 100, 200, 200))
    pillar = add_region(client, photo["id"], "pillar", rect(300, 50, 340, 250))
    design = [
        {"region_id": wall["id"], "material_id": "paint_blue_grey"},
        {"region_id": gate["id"], "material_id": "texture_wood"},
    ]
    assert client.put(f"/api/photos/{photo['id']}/design", json=design).status_code == 200

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 200
    lines = {line["region_id"]: line for line in response.json()["regions"]}
    assert set(lines) == {wall["id"], gate["id"]}
    wall_pixels = 400 * 300 - 100 * 100 - 40 * 200
    assert lines[wall["id"]]["area_m2"] == pytest.approx(wall_pixels * 0.005 ** 2)
    assert lines[gate["id"]]["area_m2"] == pytest.approx(100 * 100 * 0.005 ** 2)
    assert lines[gate["id"]]["material"] == "texture_wood"


def test_rates_get_returns_placeholders_without_writing_a_file(client, tmp_path):
    response = client.get("/api/rates")

    assert response.status_code == 200
    rates = response.json()
    assert rates["version"] == 2
    assert rates["currency"] == "INR"
    assert "placeholder" in rates["label"].lower()
    assert len(rates["materials"]) == 21
    assert not (tmp_path / "rates.json").exists()


def test_rates_put_validates_updates_and_increments_version(client, tmp_path):
    payload = rates_payload()
    payload["materials"]["paint_blue_grey"]["price_per_litre"] = 500

    response = client.put("/api/rates", json=payload)

    assert response.status_code == 200
    saved = response.json()
    assert saved["version"] == 3
    assert saved["materials"]["paint_blue_grey"]["price_per_litre"] == 500.0
    assert (tmp_path / "rates.json").is_file()
    assert client.get("/api/rates").json() == saved

    second = client.put("/api/rates", json=payload)
    assert second.status_code == 200
    assert second.json()["version"] == 4


def test_rates_put_rejects_invalid_rates(client):
    invalid_payloads = []

    negative = rates_payload()
    negative["materials"]["paint_sage"]["labour_per_sq_ft"] = -5
    invalid_payloads.append(negative)

    non_number = rates_payload()
    non_number["materials"]["paint_sage"]["price_per_litre"] = "450"
    invalid_payloads.append(non_number)

    unknown = rates_payload()
    unknown["materials"]["paint_gold"] = copy.deepcopy(unknown["materials"]["paint_sand"])
    invalid_payloads.append(unknown)

    missing = rates_payload()
    del missing["materials"]["texture_wood"]
    invalid_payloads.append(missing)

    wrong_category = rates_payload()
    wrong_category["materials"]["paint_sage"]["category"] = "area"
    invalid_payloads.append(wrong_category)

    zero_coverage = rates_payload()
    zero_coverage["materials"]["paint_sage"]["coverage_m2_per_litre"] = 0
    invalid_payloads.append(zero_coverage)

    for payload in invalid_payloads:
        response = client.put("/api/rates", json=payload)
        assert response.status_code == 400, payload
        assert isinstance(response.json()["detail"], str)

    array_response = client.put("/api/rates", json=[])
    assert array_response.status_code == 400

    assert client.get("/api/rates").json()["version"] == 2


def test_estimate_reflects_updated_rates(client):
    photo, _, _, _ = setup_worked_example(client)
    before = client.get(f"/api/photos/{photo['id']}/estimate").json()
    assert before["rates_version"] == 2
    assert before["grand_total"]["total"] == pytest.approx(7640.4637)

    payload = rates_payload()
    payload["materials"]["paint_blue_grey"]["price_per_litre"] = 500
    updated = client.put("/api/rates", json=payload)
    assert updated.status_code == 200
    assert updated.json()["version"] == 3

    after = client.get(f"/api/photos/{photo['id']}/estimate").json()

    assert after["rates_version"] == 3
    paint, tile = after["regions"]
    assert paint["quantity"] == pytest.approx(2.97)
    assert paint["material_cost"] == pytest.approx(2.97 * 500)
    assert paint["labour_cost"] == pytest.approx(2615.6277)
    assert tile["material_cost"] == pytest.approx(1105.0)
    assert after["totals_by_category"]["paint"]["total"] == pytest.approx(
        2.97 * 500 + 2615.6277
    )
    assert after["grand_total"]["total"] == pytest.approx(7640.4637 + 2.97 * 50)


def test_estimate_rejects_corrupt_saved_design(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 200, 200))
    store.modify_photo(
        photo["id"],
        lambda stored: stored["designs"][0].__setitem__(
            "assignments", [{"region_id": wall["id"], "material_id": "paint_neon"}]
        ),
    )

    response = client.get(f"/api/photos/{photo['id']}/estimate")

    assert response.status_code == 400
    assert "Unknown material id" in response.json()["detail"]
