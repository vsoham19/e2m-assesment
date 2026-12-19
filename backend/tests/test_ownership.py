import io
import json

from PIL import Image

HEADER = "X-User-Id"
USER_A = "user-alice"
USER_B = "user-bob"
A = {HEADER: USER_A}
B = {HEADER: USER_B}


def encode_image(width=800, height=600):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 130, 140)).save(buffer, "JPEG")
    return buffer.getvalue()


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def upload(client, headers=None):
    response = client.post(
        "/api/photos",
        files={"file": ("house.jpg", encode_image(), "image/jpeg")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def set_scale(client, photo_id, headers, height_m=2.0):
    response = client.put(
        f"/api/photos/{photo_id}/scale",
        json={
            "top": {"x": 100, "y": 100},
            "bottom": {"x": 100, "y": 500},
            "height_m": height_m,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def setup_owned_photo(client, headers):
    photo = upload(client, headers)
    set_scale(client, photo["id"], headers, height_m=2.0)
    region = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(0, 0, 400, 300)},
        headers=headers,
    )
    assert region.status_code == 201, region.text
    region = region.json()
    designs = client.get(f"/api/photos/{photo['id']}/designs", headers=headers).json()
    design = designs[0]
    patched = client.patch(
        f"/api/photos/{photo['id']}/designs/{design['id']}",
        json={
            "assignments": [
                {"region_id": region["id"], "material_id": "paint_sage"}
            ]
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    rendered = client.post(
        f"/api/photos/{photo['id']}/designs/{design['id']}/render", headers=headers
    )
    assert rendered.status_code == 200, rendered.text
    return {"photo": photo, "region": region, "design": design}


def test_two_users_only_see_their_own_photos(client):
    photo_a = upload(client, A)
    photo_b = upload(client, B)
    legacy = upload(client)

    assert [p["id"] for p in client.get("/api/photos", headers=A).json()] == [photo_a["id"]]
    assert [p["id"] for p in client.get("/api/photos", headers=B).json()] == [photo_b["id"]]
    assert [p["id"] for p in client.get("/api/photos").json()] == [legacy["id"]]
    assert [p["id"] for p in client.get("/api/photos", headers=B).json()] != [photo_a["id"]]


def test_legacy_unowned_photos_stay_visible_only_without_header_and_are_not_claimed(
    client, tmp_path
):
    legacy = upload(client)
    owned = upload(client, A)

    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    assert stored["photos"][legacy["id"]]["owner_id"] is None
    assert stored["photos"][owned["id"]]["owner_id"] == USER_A

    # Identified users never see or claim the unowned legacy photo.
    assert [p["id"] for p in client.get("/api/photos", headers=A).json()] == [owned["id"]]
    assert client.get(f"/api/photos/{legacy['id']}", headers=A).status_code == 404
    assert client.get(f"/api/photos/{legacy['id']}", headers=B).status_code == 404
    assert client.get(f"/api/photos/{owned['id']}", headers=A).status_code == 200

    # Requests without a user id act as the legacy owner.
    assert [p["id"] for p in client.get("/api/photos").json()] == [legacy["id"]]
    assert client.get(f"/api/photos/{legacy['id']}").status_code == 200
    assert client.get(f"/api/photos/{owned['id']}").status_code == 404
    assert client.get(f"/api/photos/{legacy['id']}/image").status_code == 200
    assert client.get(
        f"/api/photos/{legacy['id']}", headers={HEADER: "   "}
    ).status_code == 200

    # Still not claimed after the identified user listed their own photos again.
    assert [p["id"] for p in client.get("/api/photos", headers=A).json()] == [owned["id"]]
    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    assert stored["photos"][legacy["id"]]["owner_id"] is None


def test_wrong_user_gets_not_found_for_reads_edits_renders_estimates_and_reports(client):
    owned = setup_owned_photo(client, A)
    photo = owned["photo"]
    region = owned["region"]
    design = owned["design"]
    photo_id = photo["id"]
    region_id = region["id"]
    design_id = design["id"]

    # The owner can read, render, estimate and download the report.
    assert client.get(f"/api/photos/{photo_id}", headers=A).status_code == 200
    image = client.get(f"/api/photos/{photo_id}/image", headers=A)
    assert image.status_code == 200 and image.content[:3] == b"\xff\xd8\xff"
    assert client.get(f"/api/photos/{photo_id}/render", headers=A).status_code == 200
    assert (
        client.get(
            f"/api/photos/{photo_id}/designs/{design_id}/render", headers=A
        ).status_code
        == 200
    )
    assert client.get(f"/api/photos/{photo_id}/estimate", headers=A).status_code == 200
    assert (
        client.get(
            f"/api/photos/{photo_id}/designs/{design_id}/estimate", headers=A
        ).status_code
        == 200
    )
    report = client.get(f"/api/photos/{photo_id}/report", headers=A)
    assert report.status_code == 200 and report.content.startswith(b"%PDF")
    design_report = client.get(
        f"/api/photos/{photo_id}/designs/{design_id}/report", headers=A
    )
    assert design_report.status_code == 200 and design_report.content.startswith(b"%PDF")

    scale_body = {
        "top": {"x": 100, "y": 100},
        "bottom": {"x": 100, "y": 500},
        "height_m": 1.8,
    }
    requests = [
        ("get", f"/api/photos/{photo_id}", {}),
        ("get", f"/api/photos/{photo_id}/image", {}),
        ("put", f"/api/photos/{photo_id}/scale", {"json": scale_body}),
        ("get", f"/api/photos/{photo_id}/regions", {}),
        (
            "post",
            f"/api/photos/{photo_id}/regions",
            {"json": {"type": "wall", "points": rect(0, 0, 100, 100)}},
        ),
        (
            "patch",
            f"/api/photos/{photo_id}/regions/{region_id}",
            {"json": {"points": rect(0, 0, 100, 100)}},
        ),
        ("delete", f"/api/photos/{photo_id}/regions/{region_id}", {}),
        ("post", f"/api/photos/{photo_id}/detect-regions", {}),
        (
            "post",
            f"/api/photos/{photo_id}/assistant",
            {"json": {"text": "warm white walls"}},
        ),
        ("get", f"/api/photos/{photo_id}/designs", {}),
        ("post", f"/api/photos/{photo_id}/designs", {"json": {}}),
        ("get", f"/api/photos/{photo_id}/designs/{design_id}", {}),
        (
            "patch",
            f"/api/photos/{photo_id}/designs/{design_id}",
            {"json": {"name": "Taken over"}},
        ),
        ("delete", f"/api/photos/{photo_id}/designs/{design_id}", {}),
        ("get", f"/api/photos/{photo_id}/design", {}),
        ("put", f"/api/photos/{photo_id}/design", {"json": []}),
        ("post", f"/api/photos/{photo_id}/designs/{design_id}/render", {}),
        ("get", f"/api/photos/{photo_id}/designs/{design_id}/render", {}),
        ("post", f"/api/photos/{photo_id}/render", {}),
        ("get", f"/api/photos/{photo_id}/render", {}),
        ("get", f"/api/photos/{photo_id}/designs/{design_id}/estimate", {}),
        ("get", f"/api/photos/{photo_id}/estimate", {}),
        ("get", f"/api/photos/{photo_id}/designs/{design_id}/report", {}),
        ("get", f"/api/photos/{photo_id}/report", {}),
    ]
    for method, url, kwargs in requests:
        for headers in (B, {}):
            response = getattr(client, method)(url, headers=headers, **kwargs)
            assert response.status_code == 404, (
                method,
                url,
                headers,
                response.status_code,
                response.text,
            )
            assert response.json().get("detail") == "Photo not found.", (method, url, headers)

    # Bob's failed attempts did not change Alice's photo, scale, regions or designs.
    detail = client.get(f"/api/photos/{photo_id}", headers=A).json()
    assert detail["scale"]["height_m"] == 2.0
    regions = client.get(f"/api/photos/{photo_id}/regions", headers=A).json()
    assert [item["id"] for item in regions] == [region_id]
    designs = client.get(f"/api/photos/{photo_id}/designs", headers=A).json()
    assert [item["id"] for item in designs] == [design_id]
    assert designs[0]["name"] == "Design 1"
    assert designs[0]["assignments"] == [
        {"region_id": region_id, "material_id": "paint_sage"}
    ]


def test_photos_and_designs_store_owner_id_and_hide_it_from_api(client, tmp_path):
    photo = upload(client, A)
    assert "owner_id" not in photo
    designs = client.get(f"/api/photos/{photo['id']}/designs", headers=A).json()
    assert len(designs) == 1
    assert "owner_id" not in designs[0]

    copied = client.post(
        f"/api/photos/{photo['id']}/designs",
        json={"copy_from_design_id": designs[0]["id"]},
        headers=A,
    )
    assert copied.status_code == 201, copied.text
    assert "owner_id" not in copied.json()

    fetched = client.get(f"/api/photos/{photo['id']}", headers=A).json()
    assert "owner_id" not in fetched

    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    record = stored["photos"][photo["id"]]
    assert record["owner_id"] == USER_A
    assert [item["owner_id"] for item in record["designs"]] == [USER_A, USER_A]


def test_daily_caps_stay_global_across_users(client, monkeypatch, provider_server):
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", "assistant-secret-key-123")
    monkeypatch.setenv("LLM_MODEL", "assistant-text-model")
    monkeypatch.setenv("ASSISTANT_DAILY_CAP", "1")
    content = json.dumps({"assignments": [], "unmatched": []})
    provider_server.responder = lambda headers, body: (
        200,
        {"Content-Type": "application/json"},
        json.dumps(
            {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        ).encode(),
    )
    photo_a = upload(client, A)
    photo_b = upload(client, B)

    first = client.post(
        f"/api/photos/{photo_a['id']}/assistant",
        json={"text": "warm white walls"},
        headers=A,
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"/api/photos/{photo_b['id']}/assistant",
        json={"text": "charcoal gate"},
        headers=B,
    )
    assert second.status_code == 429
    assert "daily design assistant limit reached" in second.json()["detail"].lower()
    assert len(provider_server.requests) == 1
