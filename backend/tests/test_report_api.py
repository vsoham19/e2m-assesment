import copy
import io
import re

import pytest
from PIL import Image

from app.rates import default_rates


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


def put_design(client, photo_id, design):
    response = client.put(f"/api/photos/{photo_id}/design", json=design)
    assert response.status_code == 200
    return response.json()


def render(client, photo_id):
    response = client.post(f"/api/photos/{photo_id}/render")
    assert response.status_code == 200
    return response.json()


def get_report(client, photo_id):
    return client.get(f"/api/photos/{photo_id}/report")


def setup_worked_example(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    window = add_region(client, photo["id"], "window", rect(300, 300, 600, 500))
    terrace = add_region(client, photo["id"], "wall", rect(1050, 100, 1450, 500))
    design = [
        {"region_id": wall["id"], "material_id": "paint_blue_grey"},
        {"region_id": terrace["id"], "material_id": "texture_tile"},
    ]
    put_design(client, photo["id"], design)
    return photo, wall, window, terrace, design


def pdf_page_count(pdf_bytes):
    return len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))


def test_report_for_unknown_photo_returns_404(client):
    response = get_report(client, "does-not-exist")

    assert response.status_code == 404


def test_report_without_render_returns_400(client):
    photo, *_ = setup_worked_example(client)

    response = get_report(client, photo["id"])

    assert response.status_code == 400
    assert "render the design first" in response.json()["detail"].lower()


def test_report_without_scale_returns_400(client):
    photo = create_photo(client)
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    put_design(client, photo["id"], [{"region_id": wall["id"], "material_id": "paint_blue_grey"}])
    render(client, photo["id"])

    response = get_report(client, photo["id"])

    assert response.status_code == 400
    assert "set the scale first" in response.json()["detail"].lower()


def test_report_returns_pdf_for_worked_example(client):
    photo, *_ = setup_worked_example(client)
    rendered = render(client, photo["id"])
    assert rendered["render"]["stale"] is False
    assert rendered["render"]["input_hash"]
    assert client.get(f"/api/photos/{photo['id']}").json()["render"]["stale"] is False

    response = get_report(client, photo["id"])

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert "attachment" in response.headers["content-disposition"]
    assert ".pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 2000
    pages = pdf_page_count(response.content)
    assert 1 <= pages <= 2


def test_report_returns_409_after_design_changes(client):
    photo, wall, _window, _terrace, design = setup_worked_example(client)
    render(client, photo["id"])
    assert get_report(client, photo["id"]).status_code == 200

    changed_design = copy.deepcopy(design)
    changed_design[0]["material_id"] = "paint_sage"
    put_design(client, photo["id"], changed_design)

    stale_photo = client.get(f"/api/photos/{photo['id']}").json()
    assert stale_photo["render"]["stale"] is True

    response = get_report(client, photo["id"])
    assert response.status_code == 409
    assert response.json()["detail"] == "Render again before downloading the report."

    render(client, photo["id"])
    assert get_report(client, photo["id"]).status_code == 200


def test_report_returns_409_after_region_is_added(client):
    photo, *_ = setup_worked_example(client)
    render(client, photo["id"])

    add_region(client, photo["id"], "gate", rect(50, 50, 150, 250))

    response = get_report(client, photo["id"])
    assert response.status_code == 409
    assert response.json()["detail"] == "Render again before downloading the report."


def test_report_returns_409_after_region_is_deleted(client):
    photo, wall, _window, terrace, _design = setup_worked_example(client)
    render(client, photo["id"])

    assert client.delete(f"/api/photos/{photo['id']}/regions/{terrace['id']}").status_code == 204

    response = get_report(client, photo["id"])
    assert response.status_code == 409
    assert response.json()["detail"] == "Render again before downloading the report."


def test_rates_edit_does_not_make_the_render_stale(client):
    photo, *_ = setup_worked_example(client)
    render(client, photo["id"])

    rates = copy.deepcopy(default_rates())
    rates["materials"]["paint_blue_grey"]["price_per_litre"] = 500
    payload = {
        "currency": rates["currency"],
        "label": rates["label"],
        "materials": rates["materials"],
    }
    assert client.put("/api/rates", json=payload).status_code == 200

    response = get_report(client, photo["id"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
