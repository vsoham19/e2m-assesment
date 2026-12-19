import json

import pytest

from app import store
from app.regions import REGION_TYPES

WALL = {
    "type": "wall",
    "points": [
        {"x": 10, "y": 10},
        {"x": 310, "y": 10},
        {"x": 310, "y": 210},
        {"x": 10, "y": 210},
    ],
}

WINDOW = {
    "type": "window",
    "points": [
        {"x": 100, "y": 100},
        {"x": 160, "y": 100},
        {"x": 160, "y": 200},
        {"x": 100, "y": 200},
    ],
}


def _uploaded_photo(upload_photo):
    response = upload_photo()
    assert response.status_code == 201
    return response.json()


def _regions_url(photo_id):
    return f"/api/photos/{photo_id}/regions"


def test_create_list_and_delete_regions(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    url = _regions_url(photo["id"])

    assert client.get(url).json() == []

    created = client.post(url, json=WALL)
    assert created.status_code == 201
    region = created.json()
    assert region["id"]
    assert region["type"] == "wall"
    assert region["points"] == WALL["points"]
    assert set(region) == {"id", "type", "points"}

    second = client.post(url, json=WINDOW)
    assert second.status_code == 201
    assert second.json()["id"] != region["id"]

    listed = client.get(url)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [region["id"], second.json()["id"]]

    deleted = client.delete(f"{url}/{region['id']}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert [item["id"] for item in client.get(url).json()] == [second.json()["id"]]


def test_regions_are_stored_with_the_photo_on_disk(client, upload_photo, monkeypatch):
    photo = _uploaded_photo(upload_photo)
    url = _regions_url(photo["id"])
    created = client.post(url, json=WALL).json()

    monkeypatch.setattr(store, "_cache", None)

    listed = client.get(url)
    assert listed.status_code == 200
    assert listed.json() == [created]


def test_all_region_types_can_be_created(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    url = _regions_url(photo["id"])

    for region_type in REGION_TYPES:
        payload = {**WALL, "type": region_type}
        response = client.post(url, json=payload)
        assert response.status_code == 201, region_type
        assert response.json()["type"] == region_type

    assert len(client.get(url).json()) == len(REGION_TYPES)


def test_delete_unknown_region_returns_404(client, upload_photo):
    photo = _uploaded_photo(upload_photo)

    response = client.delete(f"{_regions_url(photo['id'])}/does-not-exist")

    assert response.status_code == 404
    assert response.json()["detail"] == "Region not found."


def test_unknown_photo_returns_404_for_region_endpoints(client):
    url = _regions_url("does-not-exist")

    assert client.get(url).status_code == 404
    assert client.post(url, json=WALL).status_code == 404
    assert client.delete(f"{url}/some-region").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "wall", "points": [{"x": 10, "y": 10}, {"x": 110, "y": 10}]},
        {"type": "chimney", "points": WALL["points"]},
        {
            "type": "wall",
            "points": [
                {"x": 10, "y": 10},
                {"x": 110, "y": 10},
                {"x": 110, "y": 60},
                {"x": 900, "y": 60},
            ],
        },
        {
            "type": "wall",
            "points": [
                {"x": 10, "y": -5},
                {"x": 110, "y": 10},
                {"x": 110, "y": 60},
            ],
        },
        {
            "type": "wall",
            "points": [
                {"x": 10, "y": 10},
                {"x": 20, "y": 20},
                {"x": 30, "y": 30},
            ],
        },
    ],
)
def test_invalid_regions_are_rejected(client, upload_photo, payload):
    photo = _uploaded_photo(upload_photo)
    url = _regions_url(photo["id"])

    response = client.post(url, json=payload)

    assert response.status_code == 400
    assert client.get(url).json() == []


def test_non_finite_points_are_rejected(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    url = _regions_url(photo["id"])
    body = json.dumps(
        {
            "type": "wall",
            "points": [
                {"x": 10, "y": 10},
                {"x": float("nan"), "y": 10},
                {"x": 110, "y": 60},
            ],
        }
    )

    response = client.post(
        url, content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert "finite" in response.json()["detail"]
    assert client.get(url).json() == []
