import io
import json
import re

import pytest
from PIL import Image

from app import assistant, materials as materials_module, vision
from app.config import ASSISTANT_PROMPT_PATH
from app.materials import MATERIALS


def encode_jpeg(width=1600, height=900):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 130, 140)).save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def create_photo(client, width=1600, height=900):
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


def setup_photo_with_regions(client):
    photo = create_photo(client)
    wall1 = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(40, 40, 760, 500)},
    ).json()
    wall2 = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(800, 40, 1560, 500)},
    ).json()
    gate = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "gate", "points": rect(650, 520, 950, 880)},
    ).json()
    window = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "window", "points": rect(200, 150, 360, 320)},
    ).json()
    return photo, wall1, wall2, gate, window


def configure_assistant(monkeypatch, provider_server, cap="10"):
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", "assistant-secret-key-123")
    monkeypatch.setenv("LLM_MODEL", "assistant-text-model")
    monkeypatch.setenv("ASSISTANT_DAILY_CAP", cap)


def ask(client, photo_id, text="warm white walls, charcoal gate, stone tiles on the boundary wall"):
    return client.post(f"/api/photos/{photo_id}/assistant", json={"text": text})


def completion(content, finish_reason="stop"):
    payload = {
        "choices": [{"message": {"content": content}, "finish_reason": finish_reason}]
    }
    return 200, {"Content-Type": "application/json"}, json.dumps(payload).encode()


def json_ask_reply(assignments, unmatched=None):
    return completion(json.dumps({"assignments": assignments, "unmatched": unmatched or []}))


def test_assistant_without_model_returns_503_and_app_keeps_working(
    client, tmp_path, monkeypatch, provider_server
):
    photo, wall1, *_ = setup_photo_with_regions(client)
    usage_path = tmp_path / "usage.json"

    response = ask(client, photo["id"])

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "Design assistant is not configured" in detail
    assert "LLM_MODEL" in detail
    assert not usage_path.exists()
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []

    # Key + base URL present but LLM_MODEL empty -> still not configured (VISION_MODEL
    # does not enable the assistant).
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", "some-key")
    monkeypatch.setenv("VISION_MODEL", "vision-model-only")
    response = ask(client, photo["id"])
    assert response.status_code == 503
    assert "Design assistant is not configured" in response.json()["detail"]

    # The rest of the app keeps working in manual mode.
    saved = client.put(
        f"/api/photos/{photo['id']}/design",
        json=[{"region_id": wall1["id"], "material_id": "paint_sage"}],
    )
    assert saved.status_code == 200
    assert len(provider_server.requests) == 0


def test_assistant_proposes_assignments_verifies_request_and_saves_nothing(
    client, tmp_path, monkeypatch, provider_server
):
    photo, wall1, wall2, gate, window = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    content = json.dumps(
        {
            "assignments": [
                {
                    "region_id": wall1["id"],
                    "material_id": "paint_warm_white",
                    "area_m2": 12.5,
                    "price": 450,
                },
                {"region_id": wall2["id"], "material_id": "texture_tile"},
                {"region_id": gate["id"], "material_id": "paint_charcoal"},
                {"region_id": "made-up-region", "material_id": "paint_sage"},
                {"region_id": window["id"], "material_id": "made-up-material"},
                {"region_id": gate["id"], "material_id": "paint_sand"},
            ],
            "unmatched": ["stone tiles on the roof"],
            "grand_total": 9999,
        }
    )
    provider_server.responder = lambda headers, body: completion(content)

    response = ask(client, photo["id"])

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"assignments", "warnings", "unmatched"}
    assert body["assignments"] == [
        {"region_id": wall1["id"], "material_id": "paint_warm_white"},
        {"region_id": wall2["id"], "material_id": "texture_tile"},
        {"region_id": gate["id"], "material_id": "paint_charcoal"},
    ]
    assert body["warnings"] == [
        assistant.WARNING_UNKNOWN_REGION,
        assistant.WARNING_UNKNOWN_MATERIAL,
        "Not applied: Sandstone Beige for Gate 1",
    ]
    assert body["unmatched"] == ["stone tiles on the roof"]
    assert "assistant-secret-key-123" not in response.text
    assert "made-up-region" not in response.text
    assert "made-up-material" not in response.text
    assert "paint_sand" not in response.text
    assert "Gate 1" in body["warnings"][2]
    blob = json.dumps(body)
    for forbidden in ("area_m2", "price", "grand_total", "9999", "12.5"):
        assert forbidden not in blob

    # The model was asked with text only, the versioned prompt, regions and materials.
    assert len(provider_server.requests) == 1
    request = provider_server.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["headers"]["user-agent"] == "house-renovation-visualizer/1.0"
    assert request["headers"]["authorization"] == "Bearer assistant-secret-key-123"
    sent = json.loads(request["body"].decode("utf-8"))
    assert sent["model"] == "assistant-text-model"
    assert sent["max_tokens"] == 500
    assert sent["temperature"] == 0
    assert sent["response_format"] == {"type": "json_object"}
    assert len(sent["messages"]) == 2
    assert sent["messages"][0] == {
        "role": "system",
        "content": ASSISTANT_PROMPT_PATH.read_text(encoding="utf-8"),
    }
    assert sent["messages"][1]["role"] == "user"
    assert isinstance(sent["messages"][1]["content"], str)
    user_message = sent["messages"][1]["content"]
    assert "warm white walls, charcoal gate, stone tiles on the boundary wall" in user_message
    for region in (wall1, wall2, gate, window):
        assert region["id"] in user_message
    for name in ("Wall 1", "Wall 2", "Gate 1", "Window 1"):
        assert name in user_message
    assert "Wall 1 (wall, top, left, large)" in user_message
    assert "Wall 2 (wall, top, right, large)" in user_message
    assert "Gate 1 (gate, bottom, centre, medium)" in user_message
    assert "Window 1 (window, top, left, small)" in user_message
    for material in MATERIALS:
        assert material["id"] in user_message
    assert '"aliases"' in user_message and '"allowed_on"' in user_message
    assert "cream" in user_message and "off-white" in user_message and "brick" in user_message
    assert '"points"' not in user_message and '"bbox"' not in user_message
    assert '"x"' not in user_message and '"y"' not in user_message
    assert "px" not in user_message.lower()
    assert "sq ft" not in user_message and "m2" not in user_message and "m²" not in user_message
    assert re.search(r"\d+\.\d+", user_message) is None
    assert "data:image" not in request["body"].decode("utf-8")

    # Nothing was saved: no design change, no regions created/removed.
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []
    designs = client.get(f"/api/photos/{photo['id']}/designs").json()
    assert designs[0]["assignments"] == []
    assert len(client.get(f"/api/photos/{photo['id']}/regions").json()) == 4
    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    assert stored["photos"][photo["id"]]["designs"][0]["assignments"] == []
    usage = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert usage["design_assistant"]["count"] == 1


def test_assistant_text_validation(client, tmp_path, monkeypatch, provider_server):
    photo, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)

    too_long = ask(client, photo["id"], "a" * 301)
    assert too_long.status_code == 400
    assert "300" in too_long.json()["detail"]

    blank = ask(client, photo["id"], "   ")
    assert blank.status_code == 400

    assert provider_server.requests == []
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []
    assert not (tmp_path / "usage.json").exists()


def test_assistant_invalid_and_cut_off_replies_return_clear_errors(
    client, tmp_path, monkeypatch, provider_server
):
    photo, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    usage_path = tmp_path / "usage.json"

    provider_server.responder = lambda headers, body: completion("not json")
    invalid = ask(client, photo["id"])
    assert invalid.status_code == 502
    assert invalid.json()["detail"] == (
        "Design assistant returned an invalid response. Please try again."
    )
    assert not usage_path.exists()

    provider_server.responder = lambda headers, body: completion(
        '{"assignments": [{"region_id": "wall-1"', finish_reason="length"
    )
    cut_off = ask(client, photo["id"])
    assert cut_off.status_code == 502
    assert cut_off.json()["detail"] == (
        "Design assistant returned an invalid response (the reply was cut off). "
        "Please try again."
    )
    assert not usage_path.exists()

    provider_server.responder = lambda headers, body: completion(
        json.dumps({"assignments": "nope"})
    )
    bad_shape = ask(client, photo["id"])
    assert bad_shape.status_code == 502
    assert "invalid response" in bad_shape.json()["detail"].lower()
    assert not usage_path.exists()

    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_assistant_provider_429_uses_friendly_message_and_retry_after(
    client, tmp_path, monkeypatch, provider_server
):
    photo, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: (
        429,
        {"Content-Type": "application/json", "Retry-After": "23"},
        json.dumps({"error": {"message": "Rate limit reached"}}).encode(),
    )

    response = ask(client, photo["id"])

    assert response.status_code == 429
    assert (
        response.json()["detail"]
        == "Design assistant is rate limited, wait about a minute and try again."
    )
    assert response.headers.get("retry-after") == "23"
    assert len(provider_server.requests) == 1
    assert not (tmp_path / "usage.json").exists()
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_assistant_daily_cap_counts_only_usable_replies(
    client, tmp_path, monkeypatch, provider_server
):
    photo, wall1, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server, cap="1")
    usage_path = tmp_path / "usage.json"

    provider_server.responder = lambda headers, body: (
        500,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": "server error"}}).encode(),
    )
    failed = ask(client, photo["id"])
    assert failed.status_code == 502
    assert "HTTP 500" in failed.json()["detail"]
    assert not usage_path.exists()

    provider_server.responder = lambda headers, body: json_ask_reply(
        [{"region_id": wall1["id"], "material_id": "paint_sage"}]
    )
    ok = ask(client, photo["id"])
    assert ok.status_code == 200
    usage = json.loads(usage_path.read_text(encoding="utf-8"))
    assert usage["design_assistant"]["count"] == 1

    blocked = ask(client, photo["id"])
    assert blocked.status_code == 429
    assert "daily design assistant limit reached" in blocked.json()["detail"].lower()
    assert len(provider_server.requests) == 2  # blocked before calling the provider


def test_assistant_max_output_tokens_from_env(
    client, monkeypatch, provider_server
):
    photo, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: json_ask_reply([], ["nothing"])

    monkeypatch.setenv("ASSISTANT_MAX_OUTPUT_TOKENS", "222")
    assert ask(client, photo["id"]).status_code == 200
    monkeypatch.delenv("ASSISTANT_MAX_OUTPUT_TOKENS")
    assert ask(client, photo["id"]).status_code == 200

    bodies = [json.loads(item["body"].decode("utf-8")) for item in provider_server.requests]
    assert [body["max_tokens"] for body in bodies] == [222, 500]


def test_assistant_falls_back_to_plain_text_when_json_mode_is_rejected(
    client, tmp_path, monkeypatch, provider_server
):
    photo, wall1, *_ = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    usage_path = tmp_path / "usage.json"

    def responder(headers, body):
        sent = json.loads(body.decode("utf-8"))
        if "response_format" in sent:
            return (
                400,
                {"Content-Type": "application/json"},
                json.dumps(
                    {"error": {"message": "response_format json_object is not supported"}}
                ).encode(),
            )
        return completion(
            'Here is your result: {"assignments": [{"region_id": "'
            + wall1["id"]
            + '", "material_id": "paint_warm_white"}], "unmatched": []} — enjoy!'
        )

    provider_server.responder = responder

    response = ask(client, photo["id"])

    assert response.status_code == 200
    assert response.json()["assignments"] == [
        {"region_id": wall1["id"], "material_id": "paint_warm_white"}
    ]
    assert response.json()["warnings"] == []
    assert len(provider_server.requests) == 2
    first = json.loads(provider_server.requests[0]["body"].decode("utf-8"))
    second = json.loads(provider_server.requests[1]["body"].decode("utf-8"))
    assert first.get("response_format") == {"type": "json_object"}
    assert "response_format" not in second
    assert second["model"] == "assistant-text-model"
    assert second["max_tokens"] == 500
    assert usage_path.is_file()
    assert json.loads(usage_path.read_text(encoding="utf-8"))["design_assistant"]["count"] == 1
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_assistant_enforces_shared_material_region_rules(
    client, monkeypatch, provider_server
):
    photo, wall1, _wall2, _gate, window = setup_photo_with_regions(client)
    configure_assistant(monkeypatch, provider_server)
    monkeypatch.setattr(
        materials_module,
        "MATERIAL_REGION_RULES",
        {"texture_stone": frozenset({"wall", "pillar"})},
    )
    provider_server.responder = lambda headers, body: json_ask_reply(
        [
            {"region_id": window["id"], "material_id": "texture_stone"},
            {"region_id": wall1["id"], "material_id": "texture_stone"},
        ]
    )

    response = ask(client, photo["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["assignments"] == [
        {"region_id": wall1["id"], "material_id": "texture_stone"}
    ]
    assert len(body["warnings"]) == 1
    assert "not allowed" in body["warnings"][0].lower()
    # The design endpoint shares the same rule.
    rejected = client.put(
        f"/api/photos/{photo['id']}/design",
        json=[{"region_id": window["id"], "material_id": "texture_stone"}],
    )
    assert rejected.status_code == 400
    assert "not allowed" in rejected.json()["detail"].lower()


def test_assistant_position_hints_distinguish_boundary_wall_and_resolve_aliases(
    client, tmp_path, monkeypatch, provider_server
):
    photo = create_photo(client, 1600, 900)
    upper_left = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(40, 40, 760, 300)},
    ).json()
    boundary = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(0, 620, 700, 900)},
    ).json()
    gate = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "gate", "points": rect(760, 560, 960, 860)},
    ).json()
    window = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "window", "points": rect(800, 120, 960, 260)},
    ).json()
    configure_assistant(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: json_ask_reply(
        [
            {"region_id": boundary["id"], "material_id": "brick"},
            {"region_id": upper_left["id"], "material_id": "cream"},
        ]
    )

    response = ask(client, photo["id"], "cream walls and brick on the boundary wall")

    assert response.status_code == 200
    assert response.json() == {
        "assignments": [
            {"region_id": boundary["id"], "material_id": "texture_brick"},
            {"region_id": upper_left["id"], "material_id": "paint_ivory"},
        ],
        "warnings": [],
        "unmatched": [],
    }
    sent = json.loads(provider_server.requests[0]["body"].decode("utf-8"))
    system_prompt = sent["messages"][0]["content"]
    user_message = sent["messages"][1]["content"]
    assert "cream walls and brick on the boundary wall" in user_message
    assert f"- {upper_left['id']}: Wall 1 (wall, top, left, large)" in user_message
    assert f"- {boundary['id']}: Wall 2 (wall, bottom, left, large)" in user_message
    assert f"- {gate['id']}: Gate 1 (gate, bottom, centre, medium)" in user_message
    assert f"- {window['id']}: Window 1 (window, top, centre, small)" in user_message
    assert "boundary wall" in system_prompt.lower()
    assert "#RRGGBB" in system_prompt
    assert '"id": "paint_custom"' in user_message
    assert '"paint_custom"' in user_message and '"allowed_on"' in user_message
    paint_custom_row = next(line for line in user_message.splitlines() if '"paint_custom"' in line)
    assert '"window"' not in paint_custom_row
    assert "aliases" in paint_custom_row
    for forbidden in ("points", "bbox", '"x"', '"y"', "area_m2", "sq ft"):
        assert forbidden not in user_message
    assert re.search(r"\d+\.\d+", user_message) is None
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []
    designs = client.get(f"/api/photos/{photo['id']}/designs").json()
    assert designs[0]["assignments"] == []


def test_assistant_custom_colour_hex_rules_and_friendly_warnings(
    client, monkeypatch, provider_server
):
    photo = create_photo(client)
    wall1 = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(40, 40, 760, 300)},
    ).json()
    wall2 = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "wall", "points": rect(40, 620, 760, 880)},
    ).json()
    gate = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "gate", "points": rect(800, 560, 960, 860)},
    ).json()
    window = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "window", "points": rect(800, 120, 960, 260)},
    ).json()
    configure_assistant(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: json_ask_reply(
        [
            {"region_id": wall1["id"], "material_id": "paint_custom", "color": "#A1B2C3"},
            {"region_id": wall2["id"], "material_id": "paint_custom", "color": "#12345"},
            {"region_id": gate["id"], "material_id": "paint_custom"},
            {"region_id": window["id"], "material_id": "paint_custom", "color": "#ffffff"},
        ]
    )

    response = ask(client, photo["id"], "custom colours on the walls and gate")

    assert response.status_code == 200
    body = response.json()
    assert body["assignments"] == [
        {"region_id": wall1["id"], "material_id": "paint_custom", "color": "#a1b2c3"}
    ]
    assert body["warnings"] == [
        "Not applied: invalid colour for Wall 2; only #RRGGBB hex values are allowed.",
        "Not applied: custom colour for Gate 1 needs a #RRGGBB hex value.",
        "Not applied: Custom colour is not allowed on Window 1 (window).",
    ]
    assert "#12345" not in response.text and "#A1B2C3" not in response.text
    assert "invalid colour" in body["warnings"][0] and "Wall 2" in body["warnings"][0]
    assert client.get(f"/api/photos/{photo['id']}/design").json() == []


def test_assistant_unknown_photo_returns_404(client):
    response = ask(client, "does-not-exist")

    assert response.status_code == 404
