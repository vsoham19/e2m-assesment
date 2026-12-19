import io
import json

import pytest
from PIL import Image

from app import store
from app.render import render_input_hash


def encode_jpeg(width, height):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 130, 140)).save(buffer, "JPEG")
    return buffer.getvalue()


def create_photo(client, width=1500, height=700):
    response = client.post(
        "/api/photos",
        files={"file": ("house.jpg", encode_jpeg(width, height), "image/jpeg")},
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


def designs_url(photo_id):
    return f"/api/photos/{photo_id}/designs"


def create_design(client, photo_id, **payload):
    return client.post(designs_url(photo_id), json=payload)


def patch_design(client, photo_id, design_id, payload):
    return client.patch(f"{designs_url(photo_id)}/{design_id}", json=payload)


def get_designs(client, photo_id):
    response = client.get(designs_url(photo_id))
    assert response.status_code == 200
    return response.json()


def first_design_id(client, photo_id):
    return get_designs(client, photo_id)[0]["id"]


def render_design(client, photo_id, design_id, json_body=None):
    url = f"{designs_url(photo_id)}/{design_id}/render"
    if json_body is None:
        return client.post(url)
    return client.post(url, json=json_body)


def estimate_for(client, photo_id, design_id):
    return client.get(f"{designs_url(photo_id)}/{design_id}/estimate")


def report_for(client, photo_id, design_id):
    return client.get(f"{designs_url(photo_id)}/{design_id}/report")


def test_new_photo_has_one_default_design(client):
    photo = create_photo(client)
    assert "designs" not in photo
    assert photo["render"] is None

    designs = get_designs(client, photo["id"])

    assert len(designs) == 1
    design = designs[0]
    assert design["id"]
    assert design["name"] == "Design 1"
    assert design["assignments"] == []
    assert design["render"] is None
    assert design["created_at"]
    assert client.get(f"{designs_url(photo['id'])}/{design['id']}").json() == design
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_create_empty_design_and_auto_name(client):
    photo = create_photo(client)

    response = create_design(client, photo["id"])

    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "Design 2"
    assert created["assignments"] == []
    assert created["render"] is None

    named = create_design(client, photo["id"], name="  Evening look  ")
    assert named.status_code == 201
    assert named.json()["name"] == "Evening look"

    designs = get_designs(client, photo["id"])
    assert [design["name"] for design in designs] == ["Design 1", "Design 2", "Evening look"]
    assert len({design["id"] for design in designs}) == 3


def test_create_design_name_validation(client):
    photo = create_photo(client)
    create_design(client, photo["id"])  # Design 2

    duplicate = create_design(client, photo["id"], name="design 2")
    assert duplicate.status_code == 400
    assert "already exists" in duplicate.json()["detail"]

    blank = create_design(client, photo["id"], name="   ")
    assert blank.status_code == 400

    too_long = create_design(client, photo["id"], name="x" * 61)
    assert too_long.status_code == 400
    assert len(get_designs(client, photo["id"])) == 2


def test_copy_design_into_new_design(client):
    photo = create_photo(client)
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    d1 = first_design_id(client, photo["id"])
    source_assignments = [{"region_id": wall["id"], "material_id": "paint_sage"}]
    assert patch_design(client, photo["id"], d1, {"assignments": source_assignments}).status_code == 200
    assert render_design(client, photo["id"], d1).status_code == 200

    response = create_design(client, photo["id"], name="Copy of Design 1", copy_from_design_id=d1)

    assert response.status_code == 201
    copy = response.json()
    assert copy["id"] != d1
    assert copy["name"] == "Copy of Design 1"
    assert copy["assignments"] == source_assignments
    assert copy["assignments"] is not source_assignments
    assert copy["render"] is None

    unknown_source = create_design(client, photo["id"], copy_from_design_id="missing")
    assert unknown_source.status_code == 404

    patched_source = patch_design(
        client, photo["id"], d1, {"assignments": [{"region_id": wall["id"], "material_id": "paint_sand"}]}
    )
    assert patched_source.status_code == 200
    copy_after = client.get(f"{designs_url(photo['id'])}/{copy['id']}").json()
    assert copy_after["assignments"] == source_assignments


def test_design_limit_is_five(client):
    photo = create_photo(client)

    for index in range(4):
        response = create_design(client, photo["id"], name=f"Option {index + 2}")
        assert response.status_code == 201, index

    assert len(get_designs(client, photo["id"])) == 5

    sixth = create_design(client, photo["id"], name="One too many")

    assert sixth.status_code == 400
    assert "at most 5 designs" in sixth.json()["detail"]
    assert len(get_designs(client, photo["id"])) == 5


def test_rename_design(client):
    photo = create_photo(client)
    d1 = first_design_id(client, photo["id"])
    second = create_design(client, photo["id"], name="Side").json()

    renamed = patch_design(client, photo["id"], second["id"], {"name": "  Final option  "})

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Final option"
    assert [design["name"] for design in get_designs(client, photo["id"])] == [
        "Design 1",
        "Final option",
    ]

    same_name_other_case = patch_design(client, photo["id"], second["id"], {"name": "design 1"})
    assert same_name_other_case.status_code == 400
    assert "already exists" in same_name_other_case.json()["detail"]

    own_name = patch_design(client, photo["id"], d1, {"name": "Design 1"})
    assert own_name.status_code == 200

    assert patch_design(client, photo["id"], second["id"], {"name": " "}).status_code == 400
    assert patch_design(client, photo["id"], second["id"], {"name": "x" * 61}).status_code == 400
    assert patch_design(client, photo["id"], "missing", {"name": "Nope"}).status_code == 404


def test_patch_design_assignments_validates_rules(client):
    photo = create_photo(client)
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 500, 400))
    d1 = first_design_id(client, photo["id"])
    assignments = [{"region_id": wall["id"], "material_id": "paint_sage"}]

    saved = patch_design(client, photo["id"], d1, {"assignments": assignments})
    assert saved.status_code == 200
    assert saved.json()["assignments"] == assignments

    bad_material = patch_design(
        client,
        photo["id"],
        d1,
        {"assignments": [{"region_id": wall["id"], "material_id": "paint_neon"}]},
    )
    assert bad_material.status_code == 400
    assert "Unknown material id" in bad_material.json()["detail"]

    bad_region = patch_design(
        client,
        photo["id"],
        d1,
        {"assignments": [{"region_id": "missing", "material_id": "paint_sage"}]},
    )
    assert bad_region.status_code == 400
    assert "Unknown region id" in bad_region.json()["detail"]

    assert get_designs(client, photo["id"])[0]["assignments"] == assignments

    cleared = patch_design(client, photo["id"], d1, {"assignments": []})
    assert cleared.status_code == 200
    assert cleared.json()["assignments"] == []


def test_delete_design_and_its_render_file_but_keep_the_last(client, tmp_path):
    photo = create_photo(client)
    d1 = first_design_id(client, photo["id"])
    second = create_design(client, photo["id"], name="Second").json()
    third = create_design(client, photo["id"], name="Third").json()

    assert render_design(client, photo["id"], second["id"]).status_code == 200
    second_file = tmp_path / "renders" / photo["id"] / f"{second['id']}.jpg"
    assert second_file.is_file()

    deleted = client.delete(f"{designs_url(photo['id'])}/{second['id']}")
    assert deleted.status_code == 204
    assert not second_file.exists()
    assert [design["id"] for design in get_designs(client, photo["id"])] == [d1, third["id"]]
    assert client.get(f"{designs_url(photo['id'])}/{second['id']}").status_code == 404
    assert client.get(f"{designs_url(photo['id'])}/{second['id']}/render").status_code == 404

    assert client.delete(f"{designs_url(photo['id'])}/{third['id']}").status_code == 204
    last = client.delete(f"{designs_url(photo['id'])}/{d1}")
    assert last.status_code == 400
    assert "At least one design is required" in last.json()["detail"]
    assert [design["id"] for design in get_designs(client, photo["id"])] == [d1]


def test_deleting_region_removes_it_from_every_design(client):
    photo = create_photo(client)
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 500, 400))
    d1 = first_design_id(client, photo["id"])
    assert (
        patch_design(
            client, photo["id"], d1, {"assignments": [{"region_id": wall["id"], "material_id": "paint_sage"}]}
        ).status_code
        == 200
    )
    second = create_design(client, photo["id"], copy_from_design_id=d1).json()
    assert (
        patch_design(
            client,
            photo["id"],
            second["id"],
            {"assignments": [{"region_id": wall["id"], "material_id": "paint_sand"}]},
        ).status_code
        == 200
    )

    assert client.delete(f"/api/photos/{photo['id']}/regions/{wall['id']}").status_code == 204

    designs = get_designs(client, photo["id"])
    assert all(design["assignments"] == [] for design in designs)


def test_design_paint_cleanup_defaults_patch_copy_and_validation(client):
    photo = create_photo(client)
    d1 = first_design_id(client, photo["id"])
    assert get_designs(client, photo["id"])[0]["paint_cleanup"] == 60

    patched = patch_design(client, photo["id"], d1, {"paint_cleanup": 0})
    assert patched.status_code == 200
    assert patched.json()["paint_cleanup"] == 0
    assert get_designs(client, photo["id"])[0]["paint_cleanup"] == 0

    full = patch_design(client, photo["id"], d1, {"paint_cleanup": 100})
    assert full.status_code == 200 and full.json()["paint_cleanup"] == 100

    copy = create_design(client, photo["id"], name="Copy", copy_from_design_id=d1)
    assert copy.status_code == 201 and copy.json()["paint_cleanup"] == 100
    fresh = create_design(client, photo["id"], name="Fresh")
    assert fresh.status_code == 201 and fresh.json()["paint_cleanup"] == 60

    for bad in (-1, 101):
        response = patch_design(client, photo["id"], d1, {"paint_cleanup": bad})
        assert response.status_code == 400
        assert "between 0 and 100" in response.json()["detail"]
    for malformed in (60.5, "60", True):
        response = patch_design(client, photo["id"], d1, {"paint_cleanup": malformed})
        assert response.status_code == 422
    assert client.get(f"{designs_url(photo['id'])}/{d1}").json()["paint_cleanup"] == 100


def test_paint_cleanup_is_part_of_render_staleness(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 500, 400))
    d1 = first_design_id(client, photo["id"])
    assert (
        patch_design(
            client,
            photo["id"],
            d1,
            {"assignments": [{"region_id": wall["id"], "material_id": "paint_sage"}]},
        ).status_code
        == 200
    )
    rendered = render_design(client, photo["id"], d1)
    assert rendered.status_code == 200
    assert rendered.json()["render"]["stale"] is False

    changed = patch_design(client, photo["id"], d1, {"paint_cleanup": 100})
    assert changed.status_code == 200
    assert changed.json()["paint_cleanup"] == 100
    assert changed.json()["render"]["stale"] is True
    assert report_for(client, photo["id"], d1).status_code == 409

    reverted = patch_design(client, photo["id"], d1, {"paint_cleanup": 60})
    assert reverted.status_code == 200
    assert reverted.json()["render"]["stale"] is False
    assert report_for(client, photo["id"], d1).status_code == 200

    zero = patch_design(client, photo["id"], d1, {"paint_cleanup": 0})
    assert zero.status_code == 200
    assert zero.json()["render"]["stale"] is True
    assert render_design(client, photo["id"], d1).status_code == 200
    fresh = client.get(f"{designs_url(photo['id'])}/{d1}").json()
    assert fresh["paint_cleanup"] == 0
    assert fresh["render"]["stale"] is False
    assert report_for(client, photo["id"], d1).status_code == 200


def test_existing_designs_without_paint_cleanup_get_default_60_on_load(
    client, tmp_path, monkeypatch
):
    photo_id = "olddesignphoto"
    design_id = "olddesign1"
    record = {
        "id": photo_id,
        "filename": "old.jpg",
        "width": 1500,
        "height": 700,
        "content_type": "image/jpeg",
        "size_bytes": 100,
        "storage_path": f"originals/{photo_id}.jpg",
        "created_at": "2026-01-01T00:00:00+00:00",
        "regions": [],
        "designs": [
            {
                "id": design_id,
                "name": "Design 1",
                "assignments": [],
                "render": None,
                "created_at": "2026-01-01T00:00:00+00:00",
            }
        ],
    }
    (tmp_path / "db.json").write_text(json.dumps({"photos": {photo_id: record}}), encoding="utf-8")
    monkeypatch.setattr(store, "_cache", None)

    designs = get_designs(client, photo_id)

    assert designs[0]["paint_cleanup"] == 60
    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    assert stored["photos"][photo_id]["designs"][0]["paint_cleanup"] == 60


def test_unknown_photo_returns_404_for_design_endpoints(client):
    assert client.get("/api/photos/missing/designs").status_code == 404
    assert create_design(client, "missing").status_code == 404
    assert patch_design(client, "missing", "d1", {"name": "x"}).status_code == 404
    assert client.delete("/api/photos/missing/designs/d1").status_code == 404


def test_migration_of_legacy_photo_keeps_design_and_render(client, tmp_path, monkeypatch):
    legacy_id = "legacyphoto1"
    wall_id = "legacywall1"
    regions = [
        {
            "id": wall_id,
            "type": "wall",
            "points": rect(0, 0, 600, 400),
        }
    ]
    assignments = [{"region_id": wall_id, "material_id": "paint_blue_grey"}]
    legacy_render = {
        "updated_at": "2026-01-02T03:04:05+00:00",
        "duration_ms": 123.4,
        "input_hash": render_input_hash(regions, assignments),
    }
    scale = {
        "top": {"x": 10, "y": 10},
        "bottom": {"x": 10, "y": 430},
        "height_m": 2.1,
        "metres_per_pixel": 0.005,
        "updated_at": "2026-01-02T03:04:00+00:00",
    }
    original_bytes = encode_jpeg(700, 500)
    legacy_image_bytes = encode_jpeg(700, 500)
    (tmp_path / "originals").mkdir(parents=True, exist_ok=True)
    (tmp_path / "originals" / f"{legacy_id}.jpg").write_bytes(original_bytes)
    (tmp_path / "renders").mkdir(parents=True, exist_ok=True)
    (tmp_path / "renders" / f"{legacy_id}.jpg").write_bytes(legacy_image_bytes)

    legacy_db = {
        "photos": {
            legacy_id: {
                "id": legacy_id,
                "filename": "old-house.jpg",
                "width": 700,
                "height": 500,
                "content_type": "image/jpeg",
                "size_bytes": len(original_bytes),
                "storage_path": f"originals/{legacy_id}.jpg",
                "created_at": "2026-01-01T00:00:00+00:00",
                "scale": scale,
                "regions": regions,
                "design": assignments,
                "render": legacy_render,
            },
            "emptyoldphoto": {
                "id": "emptyoldphoto",
                "filename": "empty.jpg",
                "width": 100,
                "height": 100,
                "content_type": "image/jpeg",
                "size_bytes": 10,
                "storage_path": "originals/empty.jpg",
                "created_at": "2026-01-01T00:00:00+00:00",
                "scale": None,
            },
        }
    }
    (tmp_path / "db.json").write_text(json.dumps(legacy_db), encoding="utf-8")
    monkeypatch.setattr(store, "_cache", None)

    designs = get_designs(client, legacy_id)

    assert len(designs) == 1
    design = designs[0]
    assert design["name"] == "Design 1"
    assert design["assignments"] == assignments
    assert design["paint_cleanup"] == 60
    assert design["render"]["updated_at"] == legacy_render["updated_at"]
    assert design["render"]["duration_ms"] == 123.4
    assert design["render"]["stale"] is False
    assert design["render"]["input_hash"] == legacy_render["input_hash"]

    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    stored_photo = stored["photos"][legacy_id]
    assert "design" not in stored_photo
    assert "render" not in stored_photo
    assert stored_photo["designs"][0]["id"] == design["id"]
    assert stored_photo["designs"][0]["render"]["file"] == f"renders/{legacy_id}.jpg"

    assert client.get(f"/api/photos/{legacy_id}/design").json() == assignments
    legacy_image = client.get(f"/api/photos/{legacy_id}/render")
    assert legacy_image.status_code == 200
    assert legacy_image.content == legacy_image_bytes
    new_image = client.get(f"{designs_url(legacy_id)}/{design['id']}/render")
    assert new_image.status_code == 200
    assert new_image.content == legacy_image_bytes
    assert client.get(f"/api/photos/{legacy_id}/estimate").json()["regions"][0]["material"] == "paint_blue_grey"
    report = client.get(f"/api/photos/{legacy_id}/report")
    assert report.status_code == 200
    assert report.content.startswith(b"%PDF")

    empty_designs = get_designs(client, "emptyoldphoto")
    assert len(empty_designs) == 1
    assert empty_designs[0]["name"] == "Design 1"
    assert empty_designs[0]["assignments"] == []
    assert empty_designs[0]["render"] is None


def setup_two_designs(client):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    terrace = add_region(client, photo["id"], "wall", rect(1050, 100, 1450, 500))
    d1 = first_design_id(client, photo["id"])
    d1_assignments = [
        {"region_id": wall["id"], "material_id": "paint_blue_grey"},
        {"region_id": terrace["id"], "material_id": "texture_tile"},
    ]
    assert patch_design(client, photo["id"], d1, {"assignments": d1_assignments}).status_code == 200
    d2 = create_design(client, photo["id"], name="Charcoal option", copy_from_design_id=d1).json()
    d2_assignments = [
        {"region_id": wall["id"], "material_id": "paint_charcoal"},
        {"region_id": terrace["id"], "material_id": "texture_brick"},
    ]
    assert patch_design(client, photo["id"], d2["id"], {"assignments": d2_assignments}).status_code == 200
    return photo, wall, terrace, d1, d2["id"], d1_assignments, d2_assignments


def test_each_design_renders_estimates_and_reports_independently(client, tmp_path):
    photo, wall, terrace, d1, d2, _d1_assignments, _d2_assignments = setup_two_designs(client)

    rendered_d1 = render_design(client, photo["id"], d1)
    assert rendered_d1.status_code == 200
    assert rendered_d1.json()["render"]["stale"] is False
    assert rendered_d1.json()["render"]["input_hash"]

    rendered_d2 = render_design(client, photo["id"], d2)
    assert rendered_d2.status_code == 200
    assert rendered_d2.json()["render"]["stale"] is False

    file_d1 = tmp_path / "renders" / photo["id"] / f"{d1}.jpg"
    file_d2 = tmp_path / "renders" / photo["id"] / f"{d2}.jpg"
    assert file_d1.is_file() and file_d2.is_file()
    image_d1 = client.get(f"{designs_url(photo['id'])}/{d1}/render")
    image_d2 = client.get(f"{designs_url(photo['id'])}/{d2}/render")
    assert image_d1.status_code == 200
    assert image_d2.status_code == 200
    assert image_d1.content != image_d2.content

    designs = {design["id"]: design for design in get_designs(client, photo["id"])}
    assert designs[d1]["render"]["stale"] is False
    assert designs[d2]["render"]["stale"] is False

    estimate_d1 = estimate_for(client, photo["id"], d1)
    estimate_d2 = estimate_for(client, photo["id"], d2)
    assert estimate_d1.status_code == 200
    assert estimate_d2.status_code == 200
    body_d1 = estimate_d1.json()
    body_d2 = estimate_d2.json()
    assert body_d1["design_id"] == d1
    assert body_d1["design_name"] == "Design 1"
    assert body_d2["design_id"] == d2
    assert body_d2["design_name"] == "Charcoal option"
    assert [line["material"] for line in body_d1["regions"]] == ["paint_blue_grey", "texture_tile"]
    assert [line["material"] for line in body_d2["regions"]] == ["paint_charcoal", "texture_brick"]
    assert body_d1["regions"][0]["material_cost"] == pytest.approx(1485.0)
    assert body_d2["regions"][0]["material_cost"] == pytest.approx(1980.0)
    assert body_d1["grand_total"]["total"] != body_d2["grand_total"]["total"]

    legacy_estimate = client.get(f"/api/photos/{photo['id']}/estimate").json()
    assert legacy_estimate["design_id"] == d1
    assert legacy_estimate["grand_total"] == body_d1["grand_total"]

    report_d1 = report_for(client, photo["id"], d1)
    report_d2 = report_for(client, photo["id"], d2)
    assert report_d1.status_code == 200
    assert report_d2.status_code == 200
    assert report_d1.content.startswith(b"%PDF")
    assert report_d2.content.startswith(b"%PDF")
    assert report_d1.content != report_d2.content
    assert d1[:8] in report_d1.headers["content-disposition"]
    assert d2[:8] in report_d2.headers["content-disposition"]

    # Editing design 2 makes only design 2 stale and blocks only its report.
    edited_d2 = patch_design(
        client,
        photo["id"],
        d2,
        {
            "assignments": [
                {"region_id": wall["id"], "material_id": "paint_warm_white"},
                {"region_id": terrace["id"], "material_id": "texture_brick"},
            ]
        },
    )
    assert edited_d2.status_code == 200
    assert edited_d2.json()["render"]["stale"] is True

    designs = {design["id"]: design for design in get_designs(client, photo["id"])}
    assert designs[d1]["render"]["stale"] is False
    assert designs[d2]["render"]["stale"] is True

    stale_report = report_for(client, photo["id"], d2)
    assert stale_report.status_code == 409
    assert stale_report.json()["detail"] == "Render again before downloading the report."
    assert report_for(client, photo["id"], d1).status_code == 200

    estimate_d2_edited = estimate_for(client, photo["id"], d2).json()
    assert estimate_d2_edited["regions"][0]["material"] == "paint_warm_white"
    assert estimate_d2_edited["grand_total"]["total"] != body_d2["grand_total"]["total"]

    assert render_design(client, photo["id"], d2).status_code == 200
    assert report_for(client, photo["id"], d2).status_code == 200


def test_reverting_a_design_to_its_rendered_state_clears_staleness(client):
    photo, wall, _terrace, _d1, d2, _a1, d2_assignments = setup_two_designs(client)
    assert render_design(client, photo["id"], d2).status_code == 200

    changed = patch_design(
        client, photo["id"], d2, {"assignments": [{"region_id": wall["id"], "material_id": "paint_sand"}]}
    )
    assert changed.json()["render"]["stale"] is True

    reverted = patch_design(client, photo["id"], d2, {"assignments": d2_assignments})
    assert reverted.status_code == 200
    assert reverted.json()["render"]["stale"] is False
    assert report_for(client, photo["id"], d2).status_code == 200


def test_render_override_body_does_not_match_saved_design(client):
    photo, wall, _terrace, d1, _d2, _a1, _a2 = setup_two_designs(client)
    override = [{"region_id": wall["id"], "material_id": "paint_sand"}]

    response = render_design(client, photo["id"], d1, json_body=override)

    assert response.status_code == 200
    assert response.json()["render"]["stale"] is True
    assert report_for(client, photo["id"], d1).status_code == 409


def test_unknown_design_returns_404_for_render_estimate_and_report(client):
    photo = create_photo(client)

    assert render_design(client, photo["id"], "missing").status_code == 404
    assert client.get(f"{designs_url(photo['id'])}/missing/render").status_code == 404
    assert estimate_for(client, photo["id"], "missing").status_code == 404
    assert report_for(client, photo["id"], "missing").status_code == 404
    assert client.get("/api/photos/missing/designs/missing/render").status_code == 404
    assert estimate_for(client, "missing", "missing").status_code == 404
    assert report_for(client, "missing", "missing").status_code == 404
    assert render_design(client, "missing", "missing").status_code == 404


def test_legacy_endpoints_keep_working_against_the_first_design(client, tmp_path):
    photo = create_photo(client)
    set_scale(client, photo["id"])
    wall = add_region(client, photo["id"], "wall", rect(0, 0, 1000, 600))
    assignments = [{"region_id": wall["id"], "material_id": "paint_blue_grey"}]

    assert client.put(f"/api/photos/{photo['id']}/design", json=assignments).status_code == 200
    d1 = first_design_id(client, photo["id"])
    assert get_designs(client, photo["id"])[0]["assignments"] == assignments

    rendered = client.post(f"/api/photos/{photo['id']}/render")
    assert rendered.status_code == 200
    assert rendered.json()["render"]["stale"] is False
    assert (tmp_path / "renders" / photo["id"] / f"{d1}.jpg").is_file()
    assert client.get(f"/api/photos/{photo['id']}/render").status_code == 200
    assert client.get(f"/api/photos/{photo['id']}/estimate").status_code == 200
    assert client.get(f"/api/photos/{photo['id']}/report").status_code == 200

    changed = [{"region_id": wall["id"], "material_id": "paint_sage"}]
    assert client.put(f"/api/photos/{photo['id']}/design", json=changed).status_code == 200
    assert client.get(f"/api/photos/{photo['id']}/report").status_code == 409
    assert report_for(client, photo["id"], d1).status_code == 409
