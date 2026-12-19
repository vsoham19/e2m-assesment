import io
import time

import cv2
import numpy as np
import pytest
from PIL import Image

from app import store
from app.materials import get_material, hex_to_lab

WALL_POINTS = [{"x": 50, "y": 50}, {"x": 750, "y": 50}, {"x": 750, "y": 500}, {"x": 50, "y": 500}]
WINDOW_POINTS = [
    {"x": 300, "y": 150},
    {"x": 500, "y": 150},
    {"x": 500, "y": 350},
    {"x": 300, "y": 350},
]


def _uploaded_photo(upload_photo, data=None, filename="house.jpg"):
    response = upload_photo(data=data, filename=filename)
    assert response.status_code == 201
    return response.json()


def _create_region(client, photo_id, region_type="wall", points=WALL_POINTS):
    response = client.post(
        f"/api/photos/{photo_id}/regions",
        json={"type": region_type, "points": points},
    )
    assert response.status_code == 201
    return response.json()


def _put_design(client, photo_id, assignments):
    return client.put(f"/api/photos/{photo_id}/design", json=assignments)


def _render(client, photo_id, json_body=None):
    url = f"/api/photos/{photo_id}/render"
    if json_body is None:
        return client.post(url)
    return client.post(url, json=json_body)


def test_materials_catalog(client):
    response = client.get("/api/materials")

    assert response.status_code == 200
    materials = response.json()
    assert len(materials) == 21
    paints = [item for item in materials if item["category"] == "paint"]
    textures = [item for item in materials if item["category"] == "texture"]
    assert len(paints) == 15
    assert len(textures) == 6
    assert len({item["id"] for item in materials}) == 21
    for item in materials:
        assert item["id"] and item["name"] and item["category"]
        assert item["aliases"]
        assert isinstance(item["allowed_region_types"], list)
    by_id = {item["id"]: item for item in materials}
    assert "wall" in by_id["paint_sage"]["allowed_region_types"]
    assert "window" not in by_id["paint_sage"]["allowed_region_types"]
    assert "window" not in by_id["texture_stone"]["allowed_region_types"]
    assert by_id["texture_wood"]["allowed_region_types"] == ["balcony", "door", "gate"]
    assert by_id["paint_custom"]["custom"] is True
    assert "cream" in by_id["paint_ivory"]["aliases"]
    assert "brick" in by_id["texture_brick"]["aliases"]


def test_texture_endpoint_serves_generated_png_and_paths_are_temp(client, tmp_path):
    response = client.get("/api/materials/texture_stone/texture")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert (tmp_path / "textures" / "texture_stone.png").is_file()
    assert (tmp_path / "textures" / "texture_tile.png").is_file()
    assert (tmp_path / "textures" / "texture_wood.png").is_file()

    assert client.get("/api/materials/paint_sage/texture").status_code == 404
    assert client.get("/api/materials/nope/texture").status_code == 404


def test_save_and_read_design(client, upload_photo, monkeypatch):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"], "wall", WALL_POINTS)
    door = _create_region(client, photo["id"], "door", WINDOW_POINTS)
    design = [
        {"region_id": wall["id"], "material_id": "paint_sage"},
        {"region_id": door["id"], "material_id": "texture_wood"},
    ]

    assert client.get(f"/api/photos/{photo['id']}/design").json() == []

    saved = _put_design(client, photo["id"], design)
    assert saved.status_code == 200
    assert saved.json() == design

    fetched = client.get(f"/api/photos/{photo['id']}/design")
    assert fetched.status_code == 200
    assert fetched.json() == design

    monkeypatch.setattr(store, "_cache", None)
    assert client.get(f"/api/photos/{photo['id']}/design").json() == design

    cleared = _put_design(client, photo["id"], [])
    assert cleared.status_code == 200
    assert cleared.json() == []
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_design_rejects_unknown_material(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"])

    response = _put_design(
        client,
        photo["id"],
        [{"region_id": wall["id"], "material_id": "paint_neon"}],
    )

    assert response.status_code == 400
    assert "Unknown material id" in response.json()["detail"]
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_design_rejects_unknown_region_and_duplicates(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"])

    unknown = _put_design(
        client,
        photo["id"],
        [{"region_id": "missing-region", "material_id": "paint_sage"}],
    )
    assert unknown.status_code == 400
    assert "Unknown region id" in unknown.json()["detail"]

    duplicate = _put_design(
        client,
        photo["id"],
        [
            {"region_id": wall["id"], "material_id": "paint_sage"},
            {"region_id": wall["id"], "material_id": "paint_sand"},
        ],
    )
    assert duplicate.status_code == 400
    assert "one material" in duplicate.json()["detail"]


def test_design_rejects_region_from_another_photo(client, upload_photo):
    first = _uploaded_photo(upload_photo)
    second = _uploaded_photo(upload_photo)
    foreign_region = _create_region(client, second["id"])

    response = _put_design(
        client,
        first["id"],
        [{"region_id": foreign_region["id"], "material_id": "paint_sage"}],
    )

    assert response.status_code == 400
    assert "Unknown region id" in response.json()["detail"]


def test_design_on_unknown_photo_returns_404(client):
    assert client.get("/api/photos/does-not-exist/design").status_code == 404
    assert _put_design(client, "does-not-exist", []).status_code == 404


def test_deleting_region_removes_its_design_entry(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"], "wall", WALL_POINTS)
    door = _create_region(client, photo["id"], "door", WINDOW_POINTS)
    design = [
        {"region_id": wall["id"], "material_id": "paint_sage"},
        {"region_id": door["id"], "material_id": "paint_warm_white"},
    ]
    assert _put_design(client, photo["id"], design).status_code == 200

    assert client.delete(f"/api/photos/{photo['id']}/regions/{wall['id']}").status_code == 204

    assert client.get(f"/api/photos/{photo['id']}/design").json() == [
        {"region_id": door["id"], "material_id": "paint_warm_white"}
    ]


def test_render_with_no_assignments(client, upload_photo, tmp_path):
    photo = _uploaded_photo(upload_photo)

    response = _render(client, photo["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["render"]["updated_at"]
    assert body["render"]["duration_ms"] > 0
    design_id = client.get(f"/api/photos/{photo['id']}/designs").json()[0]["id"]
    assert (tmp_path / "renders" / photo["id"] / f"{design_id}.jpg").is_file()

    image = client.get(f"/api/photos/{photo['id']}/render")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    decoded = cv2.imdecode(np.frombuffer(image.content, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape == (600, 800, 3)


def test_render_image_missing_before_first_render_returns_404(client, upload_photo):
    photo = _uploaded_photo(upload_photo)

    assert client.get(f"/api/photos/{photo['id']}/render").status_code == 404
    assert client.get("/api/photos/does-not-exist/render").status_code == 404
    assert _render(client, "does-not-exist").status_code == 404


def test_render_applies_saved_paint_material(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"], "wall", WALL_POINTS)
    assert _put_design(
        client,
        photo["id"],
        [{"region_id": wall["id"], "material_id": "paint_terracotta"}],
    ).status_code == 200

    rendered_response = _render(client, photo["id"])
    assert rendered_response.status_code == 200

    rendered_bytes = client.get(f"/api/photos/{photo['id']}/render").content
    original_bytes = client.get(photo["image_url"]).content
    rendered = cv2.imdecode(np.frombuffer(rendered_bytes, np.uint8), cv2.IMREAD_COLOR)
    original = cv2.imdecode(np.frombuffer(original_bytes, np.uint8), cv2.IMREAD_COLOR)

    rendered_lab = cv2.cvtColor(rendered.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    original_lab = cv2.cvtColor(original.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    _, target_a, target_b = hex_to_lab(get_material("paint_terracotta")["hex"])

    centre = rendered_lab[200:350, 150:650]
    assert abs(centre[..., 1].mean() - target_a) < 5.0
    assert abs(centre[..., 2].mean() - target_b) < 5.0
    assert abs(centre[..., 0].mean() - original_lab[200:350, 150:650, 0].mean()) < 4.0

    corner = rendered_lab[0:30, 0:30]
    assert abs(corner[..., 1].mean() - original_lab[0:30, 0:30, 1].mean()) < 2.0
    assert abs(corner[..., 2].mean() - original_lab[0:30, 0:30, 2].mean()) < 2.0


def test_render_leaves_gate_inside_wall_unpainted(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"], "wall", WALL_POINTS)
    gate_points = [
        {"x": 200, "y": 200},
        {"x": 350, "y": 200},
        {"x": 350, "y": 450},
        {"x": 200, "y": 450},
    ]
    _create_region(client, photo["id"], "gate", gate_points)
    assert (
        _put_design(
            client, photo["id"], [{"region_id": wall["id"], "material_id": "paint_terracotta"}]
        ).status_code
        == 200
    )
    assert _render(client, photo["id"]).status_code == 200

    rendered = cv2.imdecode(
        np.frombuffer(client.get(f"/api/photos/{photo['id']}/render").content, np.uint8),
        cv2.IMREAD_COLOR,
    )
    original = cv2.imdecode(
        np.frombuffer(client.get(photo["image_url"]).content, np.uint8), cv2.IMREAD_COLOR
    )
    rendered_lab = cv2.cvtColor(rendered.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    original_lab = cv2.cvtColor(original.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    _, target_a, target_b = hex_to_lab(get_material("paint_terracotta")["hex"])

    gate_inside = rendered_lab[230:420, 230:320]
    assert abs(gate_inside[..., 1].mean() - original_lab[230:420, 230:320, 1].mean()) < 2.0
    assert abs(gate_inside[..., 2].mean() - original_lab[230:420, 230:320, 2].mean()) < 2.0

    wall_sample = rendered_lab[100:420, 80:160]
    assert abs(wall_sample[..., 1].mean() - target_a) < 5.0
    assert abs(wall_sample[..., 2].mean() - target_b) < 5.0


def test_render_rejects_unknown_material_in_body(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"])

    response = _render(
        client,
        photo["id"],
        [{"region_id": wall["id"], "material_id": "paint_neon"}],
    )

    assert response.status_code == 400
    assert "Unknown material id" in response.json()["detail"]


def test_render_rejects_unknown_region_in_body(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    _create_region(client, photo["id"])

    response = _render(
        client,
        photo["id"],
        [{"region_id": "missing-region", "material_id": "paint_sage"}],
    )

    assert response.status_code == 400
    assert "Unknown region id" in response.json()["detail"]


def test_render_rejects_corrupt_saved_design(client, upload_photo):
    photo = _uploaded_photo(upload_photo)
    wall = _create_region(client, photo["id"])
    store.modify_photo(
        photo["id"],
        lambda stored: stored["designs"][0].__setitem__(
            "assignments", [{"region_id": wall["id"], "material_id": "paint_neon"}]
        ),
    )

    response = _render(client, photo["id"])

    assert response.status_code == 400
    assert "Unknown material id" in response.json()["detail"]


def test_render_2560px_photo_under_three_seconds(client, upload_photo):
    buffer = io.BytesIO()
    Image.new("RGB", (2560, 1920), (118, 132, 146)).save(buffer, "JPEG", quality=85)
    photo = _uploaded_photo(upload_photo, data=buffer.getvalue(), filename="large.jpg")
    assert (photo["width"], photo["height"]) == (2560, 1920)

    wall = _create_region(
        client,
        photo["id"],
        "wall",
        [
            {"x": 100, "y": 100},
            {"x": 2460, "y": 100},
            {"x": 2460, "y": 1820},
            {"x": 100, "y": 1820},
        ],
    )
    door = _create_region(
        client,
        photo["id"],
        "door",
        [
            {"x": 800, "y": 500},
            {"x": 1600, "y": 500},
            {"x": 1600, "y": 1200},
            {"x": 800, "y": 1200},
        ],
    )
    design = [
        {"region_id": wall["id"], "material_id": "texture_stone"},
        {"region_id": door["id"], "material_id": "paint_warm_white"},
    ]
    assert _put_design(client, photo["id"], design).status_code == 200

    started = time.perf_counter()
    response = _render(client, photo["id"])
    elapsed = time.perf_counter() - started

    assert response.status_code == 200
    duration_ms = response.json()["render"]["duration_ms"]
    assert elapsed < 3.0, f"render took {elapsed:.3f}s"
    assert duration_ms < 3000.0, f"render took {duration_ms}ms"

    image = client.get(f"/api/photos/{photo['id']}/render")
    assert image.status_code == 200
    decoded = cv2.imdecode(np.frombuffer(image.content, np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape == (1920, 2560, 3)
    print(f"\n2560px render: request {elapsed * 1000:.0f} ms, backend render {duration_ms} ms")
