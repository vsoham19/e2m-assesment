import pytest

SCALE_PAYLOAD = {
    "top": {"x": 100.0, "y": 200.0},
    "bottom": {"x": 100.0, "y": 620.0},
    "height_m": 2.1,
}


def _uploaded_photo(upload_photo):
    response = upload_photo()
    assert response.status_code == 201
    return response.json()


def test_save_and_read_scale(client, upload_photo):
    photo = _uploaded_photo(upload_photo)

    response = client.put(f"/api/photos/{photo['id']}/scale", json=SCALE_PAYLOAD)

    assert response.status_code == 200
    saved = response.json()["scale"]
    assert saved["top"] == {"x": 100.0, "y": 200.0}
    assert saved["bottom"] == {"x": 100.0, "y": 620.0}
    assert saved["height_m"] == 2.1
    assert saved["metres_per_pixel"] == pytest.approx(0.005)
    assert saved["updated_at"]

    fetched = client.get(f"/api/photos/{photo['id']}").json()
    assert fetched["scale"] == saved

    listed = client.get("/api/photos").json()
    assert listed[0]["scale"] == saved


def test_saving_scale_twice_replaces_it(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    first = client.put(f"/api/photos/{photo['id']}/scale", json=SCALE_PAYLOAD)
    assert first.status_code == 200

    second_payload = {
        "top": {"x": 50.0, "y": 50.0},
        "bottom": {"x": 50.0, "y": 190.0},
        "height_m": 2.1,
    }
    second = client.put(f"/api/photos/{photo['id']}/scale", json=second_payload)

    assert second.status_code == 200
    assert second.json()["scale"]["metres_per_pixel"] == pytest.approx(0.015)
    fetched = client.get(f"/api/photos/{photo['id']}").json()
    assert fetched["scale"] == second.json()["scale"]


def test_rejects_identical_points(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    payload = {
        "top": {"x": 120.0, "y": 300.0},
        "bottom": {"x": 120.0, "y": 300.0},
        "height_m": 2.1,
    }

    response = client.put(f"/api/photos/{photo['id']}/scale", json=payload)

    assert response.status_code == 400
    assert "must be different" in response.json()["detail"]
    assert client.get(f"/api/photos/{photo['id']}").json()["scale"] is None


@pytest.mark.parametrize("height", [0, -2.1])
def test_rejects_non_positive_height(client, upload_photo, height):
    photo = _uploaded_photo(upload_photo)
    payload = {**SCALE_PAYLOAD, "height_m": height}

    response = client.put(f"/api/photos/{photo['id']}/scale", json=payload)

    assert response.status_code == 400
    assert "greater than 0" in response.json()["detail"]
    assert client.get(f"/api/photos/{photo['id']}").json()["scale"] is None


def test_scale_for_unknown_photo_returns_404(client):
    response = client.put("/api/photos/does-not-exist/scale", json=SCALE_PAYLOAD)

    assert response.status_code == 404
