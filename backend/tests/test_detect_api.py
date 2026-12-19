import io
import json
from datetime import datetime, timezone

import pytest
from PIL import Image

from app import vision
from app.config import PROMPT_PATH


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


def configure_vision(monkeypatch, cap="20"):
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "test-secret-key-123")
    monkeypatch.setenv("VISION_MODEL", "test-vision-model")
    monkeypatch.setenv("DETECT_DAILY_CAP", cap)


def detect(client, photo_id):
    return client.post(f"/api/photos/{photo_id}/detect-regions")


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


# Grid boxes on the padded square for a 1600x900 photo (grid unit = 1.6 original px).
VALID_REPLY = json.dumps(
    {
        "regions": [
            {"label": "window", "bbox_2d": [100, 100, 600, 400]},
            {"label": "facade", "bbox_2d": [0, 0, 1000, 1000]},
            {"label": "roof", "bbox_2d": [0, 0, 500, 200]},
        ]
    }
)


def test_detect_without_configuration_returns_503_and_app_keeps_working(
    client, tmp_path, monkeypatch
):
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "not configured" in detail.lower()
    assert "VISION_MODEL" in detail
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    assert not (tmp_path / "usage.json").exists()

    # Partial configuration (model missing) is still "not configured".
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "some-key")
    response = detect(client, photo["id"])
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"].lower()

    # Manual drawing and the rest of the app still work without a vision model.
    created = client.post(
        f"/api/photos/{photo['id']}/regions", json={"type": "wall", "points": rect(0, 0, 400, 300)}
    )
    assert created.status_code == 201


def test_detect_returns_scaled_proposals_warnings_and_saves_nothing(
    client, tmp_path, monkeypatch
):
    photo = create_photo(client, 1600, 900)
    configure_vision(monkeypatch)
    captured = {}

    def fake_call(settings, prompt, image_bytes):
        captured["settings"] = settings
        captured["prompt"] = prompt
        captured["image_bytes"] = image_bytes
        return VALID_REPLY

    monkeypatch.setattr(vision, "call_vision_model", fake_call)

    response = detect(client, photo["id"])

    assert response.status_code == 200
    body = response.json()
    assert "test-secret-key-123" not in response.text
    assert len(body["proposals"]) == 2
    facade, window = body["proposals"]  # largest first: facade before window
    assert window["label"] == "window" and window["type"] == "window"
    assert window["bbox"] == [160.0, 160.0, 960.0, 640.0]
    assert window["points"] == rect(160.0, 160.0, 960.0, 640.0)
    assert facade["label"] == "facade" and facade["type"] == "wall"
    # The full-square box covers the whole photo area (1600x900) after padding.
    assert facade["bbox"] == [0.0, 0.0, 1600.0, 900.0]
    assert facade["points"] == rect(0.0, 0.0, 1600.0, 900.0)
    assert len(body["warnings"]) == 1
    assert "roof" in body["warnings"][0] and "unsupported label" in body["warnings"][0].lower()

    # The model was called with the backend settings, the versioned prompt and a
    # downscaled (longest side 1280) JPEG copy of the 1600x900 photo.
    assert captured["settings"].base_url == "https://llm.test/v1"
    assert captured["settings"].api_key == "test-secret-key-123"
    assert captured["settings"].model == "test-vision-model"
    assert captured["prompt"] == PROMPT_PATH.read_text(encoding="utf-8")
    with Image.open(io.BytesIO(captured["image_bytes"])) as sent_image:
        assert sent_image.format == "JPEG"
        # 1600x900 photo downscaled to 1280x720 and padded top-left into a 1280 square.
        assert sent_image.size == (1280, 1280)
        rgb = sent_image.convert("RGB")
        photo_pixel = rgb.getpixel((10, 100))
        padding_pixel = rgb.getpixel((10, 1270))
        assert all(abs(channel - 128) <= 6 for channel in padding_pixel)
        assert all(abs(a - b) <= 8 for a, b in zip(photo_pixel, (120, 130, 140)))

    # Nothing was saved by the detect endpoint.
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    designs = client.get(f"/api/photos/{photo['id']}/designs").json()
    assert designs[0]["assignments"] == []
    assert designs[0]["render"] is None
    originals = tmp_path / "originals"
    assert len(list(originals.iterdir())) == 1
    assert not (tmp_path / "renders").exists() or list((tmp_path / "renders").iterdir()) == []
    stored = json.loads((tmp_path / "db.json").read_text(encoding="utf-8"))
    assert stored["photos"][photo["id"]].get("regions", []) == []

    usage = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert usage["detect_regions"]["count"] == 1
    assert usage["detect_regions"]["date"] == datetime.now(timezone.utc).date().isoformat()


def test_accepting_proposals_reuses_the_create_region_endpoint(client, monkeypatch):
    photo = create_photo(client, 1600, 900)
    configure_vision(monkeypatch)
    monkeypatch.setattr(vision, "call_vision_model", lambda settings, prompt, image: VALID_REPLY)

    proposals = detect(client, photo["id"]).json()["proposals"]

    for proposal in proposals:
        created = client.post(
            f"/api/photos/{photo['id']}/regions",
            json={"type": proposal["type"], "points": proposal["points"]},
        )
        assert created.status_code == 201
        assert created.json()["points"] == proposal["points"]

    regions = client.get(f"/api/photos/{photo['id']}/regions").json()
    # Proposals are accepted in order (largest first, so facade before window).
    assert [region["type"] for region in regions] == ["wall", "window"]
    assert regions[0]["points"] == rect(0.0, 0.0, 1600.0, 900.0)
    assert regions[1]["points"] == rect(160.0, 160.0, 960.0, 640.0)


def test_detect_invalid_reply_returns_502_and_saves_nothing(client, monkeypatch):
    photo = create_photo(client)
    configure_vision(monkeypatch)
    monkeypatch.setattr(vision, "call_vision_model", lambda settings, prompt, image: "not json")

    response = detect(client, photo["id"])

    assert response.status_code == 502
    assert "invalid response" in response.json()["detail"].lower()
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []


@pytest.mark.parametrize(
    ("error", "status", "expected_detail"),
    [
        (vision.VisionTimeoutError("timed out"), 504, "timed out"),
        (vision.VisionNetworkError("down"), 502, "could not reach"),
        (vision.VisionHTTPError(500), 502, "http 500"),
    ],
)
def test_detect_upstream_failures_return_clear_errors_and_save_nothing(
    client, monkeypatch, error, status, expected_detail
):
    photo = create_photo(client)
    configure_vision(monkeypatch)

    def failing_call(settings, prompt, image):
        raise error

    monkeypatch.setattr(vision, "call_vision_model", failing_call)

    response = detect(client, photo["id"])

    assert response.status_code == status
    assert expected_detail in response.json()["detail"].lower()
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    assert "test-secret-key-123" not in response.text


def test_detect_respects_daily_cap(client, tmp_path, monkeypatch):
    photo = create_photo(client)
    configure_vision(monkeypatch, cap="1")
    calls = {"count": 0}

    def fake_call(settings, prompt, image):
        calls["count"] += 1
        return json.dumps({"regions": [{"label": "facade", "bbox_2d": [0, 0, 1000, 1000]}]})

    monkeypatch.setattr(vision, "call_vision_model", fake_call)

    first = detect(client, photo["id"])
    assert first.status_code == 200
    assert len(first.json()["proposals"]) == 1

    second = detect(client, photo["id"])
    assert second.status_code == 429
    assert "daily region detection limit reached" in second.json()["detail"].lower()
    assert calls["count"] == 1
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    usage = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert usage["detect_regions"]["count"] == 1


def test_provider_403_json_error_is_returned_safely_without_key(
    client, monkeypatch, provider_server, caplog
):
    import logging

    caplog.set_level(logging.DEBUG)
    secret = "groq-secret-key-999"
    provider_message = "Access denied: this model is not enabled for your account."
    provider_server.responder = lambda headers, body: (
        403,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": provider_message, "type": "permission_error"}}).encode(),
    )
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("VISION_MODEL", "groq-vision")
    monkeypatch.setenv("DETECT_DAILY_CAP", "5")
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail == (
        "Region detection service returned an error (HTTP 403): " + provider_message
    )
    assert secret not in response.text
    assert secret not in caplog.text
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []

    assert len(provider_server.requests) == 1
    request = provider_server.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["headers"]["user-agent"] == "house-renovation-visualizer/1.0"
    assert "python-urllib" not in request["headers"]["user-agent"].lower()
    assert request["headers"]["authorization"] == f"Bearer {secret}"
    assert request["headers"]["content-type"] == "application/json"


def test_provider_403_message_echoing_key_is_redacted_and_truncated(
    client, monkeypatch, provider_server
):
    secret = "groq-secret-key-echo"
    provider_server.responder = lambda headers, body: (
        403,
        {"Content-Type": "application/json"},
        json.dumps(
            {"error": {"message": f"Forbidden: invalid key {secret} " + "z" * 500}}
        ).encode(),
    )
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("VISION_MODEL", "groq-vision")
    monkeypatch.setenv("DETECT_DAILY_CAP", "5")
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 502
    detail = response.json()["detail"]
    prefix = "Region detection service returned an error (HTTP 403): "
    assert detail.startswith(prefix)
    provider_part = detail[len(prefix):]
    assert len(provider_part) <= 200
    assert provider_part.endswith("...")
    assert "[redacted]" in provider_part
    assert secret not in response.text
    assert "groq-secret-key-echo" not in detail


def test_provider_403_without_json_error_shows_only_status(
    client, monkeypatch, provider_server
):
    provider_server.responder = lambda headers, body: (
        403,
        {"Content-Type": "text/html"},
        b"<html><body>Forbidden by edge</body></html>",
    )
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", "some-key")
    monkeypatch.setenv("VISION_MODEL", "groq-vision")
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 502
    assert (
        response.json()["detail"]
        == "Region detection service returned an error (HTTP 403)."
    )
    assert "Forbidden by edge" not in response.text


def test_detect_unknown_photo_returns_404(client):
    response = detect(client, "does-not-exist")

    assert response.status_code == 404


def _json_reply(status, payload, extra_headers=None):
    headers = {"Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    return status, headers, json.dumps(payload).encode("utf-8")


def _completion(content, finish_reason="stop"):
    return _json_reply(
        200,
        {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]},
    )


def configure_provider(monkeypatch, provider_server, cap="5"):
    monkeypatch.setenv("LLM_BASE_URL", provider_server.base_url)
    monkeypatch.setenv("LLM_API_KEY", "groq-secret-key-999")
    monkeypatch.setenv("VISION_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("DETECT_DAILY_CAP", cap)


def test_max_tokens_from_env_reaches_provider_and_defaults_to_700(
    client, monkeypatch, provider_server
):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _completion(
        json.dumps({"regions": [{"label": "facade", "bbox_2d": [0, 0, 1000, 1000]}]})
    )
    photo = create_photo(client)

    monkeypatch.setenv("VISION_MAX_OUTPUT_TOKENS", "350")
    assert detect(client, photo["id"]).status_code == 200
    monkeypatch.delenv("VISION_MAX_OUTPUT_TOKENS")
    assert detect(client, photo["id"]).status_code == 200

    bodies = [json.loads(item["body"].decode("utf-8")) for item in provider_server.requests]
    assert [body["max_tokens"] for body in bodies] == [350, 700]
    assert "groq-secret-key-999" not in provider_server.requests[0]["body"].decode("utf-8")


def test_provider_429_returns_friendly_message_and_retry_after(
    client, tmp_path, monkeypatch, provider_server
):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _json_reply(
        429,
        {
            "error": {
                "message": (
                    "Rate limit reached for model qwen/qwen3.8-27b: output tokens per "
                    "minute limit is 1000, requested 2048"
                )
            }
        },
        {"Retry-After": "42"},
    )
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 429
    assert (
        response.json()["detail"]
        == "Detection is rate limited, wait about a minute and try again."
    )
    assert response.headers.get("retry-after") == "42"
    assert len(provider_server.requests) == 1  # provider 429 is not retried
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    assert not (tmp_path / "usage.json").exists()


def test_provider_429_without_retry_after_omits_header(client, monkeypatch, provider_server):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _json_reply(
        429, {"error": {"message": "Too many requests"}}
    )
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 429
    assert (
        response.json()["detail"]
        == "Detection is rate limited, wait about a minute and try again."
    )
    assert "retry-after" not in response.headers
    assert len(provider_server.requests) == 1


def test_provider_429_with_invalid_retry_after_is_ignored(client, monkeypatch, provider_server):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _json_reply(
        429, {"error": {"message": "Too many requests"}}, {"Retry-After": "9" * 100}
    )
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 429
    assert "retry-after" not in response.headers


def test_failed_provider_calls_do_not_use_daily_cap(client, tmp_path, monkeypatch, provider_server):
    configure_provider(monkeypatch, provider_server, cap="1")
    photo = create_photo(client)
    usage_path = tmp_path / "usage.json"

    provider_server.responder = lambda headers, body: _json_reply(
        429, {"error": {"message": "slow down"}}, {"Retry-After": "5"}
    )
    assert detect(client, photo["id"]).status_code == 429
    assert not usage_path.exists()

    provider_server.responder = lambda headers, body: _json_reply(
        500, {"error": {"message": "server error"}}
    )
    assert detect(client, photo["id"]).status_code == 502
    assert not usage_path.exists()

    provider_server.responder = lambda headers, body: _completion(
        '{"regions": [{"label": "window", "bbox_2d": [10, 10', finish_reason="length"
    )
    assert detect(client, photo["id"]).status_code == 502
    assert not usage_path.exists()
    assert len(provider_server.requests) == 3

    provider_server.responder = lambda headers, body: _completion(
        json.dumps({"regions": [{"label": "facade", "bbox_2d": [0, 0, 1000, 1000]}]})
    )
    ok = detect(client, photo["id"])
    assert ok.status_code == 200
    usage = json.loads(usage_path.read_text(encoding="utf-8"))
    assert usage["detect_regions"]["count"] == 1

    blocked = detect(client, photo["id"])
    assert blocked.status_code == 429
    assert "daily region detection limit reached" in blocked.json()["detail"].lower()
    assert len(provider_server.requests) == 4  # blocked by the cap before calling the provider


def test_truncated_reply_returns_invalid_response_with_try_again_hint(
    client, tmp_path, monkeypatch, provider_server
):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _completion(
        '{"regions": [{"label": "window", "bbox_2d": [10, 10', finish_reason="length"
    )
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Region detection returned an invalid response (the reply was cut off). "
        "Please try again."
    )
    assert client.get(f"/api/photos/{photo['id']}/regions").json() == []
    assert not (tmp_path / "usage.json").exists()


def test_invalid_json_reply_without_truncation_keeps_existing_error(
    client, tmp_path, monkeypatch, provider_server
):
    configure_provider(monkeypatch, provider_server)
    provider_server.responder = lambda headers, body: _completion(
        "not json", finish_reason="stop"
    )
    photo = create_photo(client)

    response = detect(client, photo["id"])

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Region detection returned an invalid response. Please try again."
    )
    assert not (tmp_path / "usage.json").exists()


def test_patch_region_updates_points_and_validates(client):
    photo = create_photo(client)
    created = client.post(
        f"/api/photos/{photo['id']}/regions",
        json={"type": "gate", "points": rect(100, 100, 500, 400)},
    ).json()

    new_points = rect(150, 120, 700, 500)
    updated = client.patch(
        f"/api/photos/{photo['id']}/regions/{created['id']}",
        json={"points": new_points},
    )

    assert updated.status_code == 200
    assert updated.json()["id"] == created["id"]
    assert updated.json()["type"] == "gate"
    assert updated.json()["points"] == new_points
    assert client.get(f"/api/photos/{photo['id']}/regions").json()[0]["points"] == new_points

    invalid_payloads = [
        [{"x": 10, "y": 10}, {"x": 100, "y": 10}],  # fewer than 3 points
        [{"x": 10, "y": 10}, {"x": 100, "y": 10}, {"x": 99999, "y": 50}],  # outside image
        [{"x": 10, "y": 10}, {"x": 20, "y": 20}, {"x": 30, "y": 30}],  # zero area
    ]
    for points in invalid_payloads:
        bad = client.patch(
            f"/api/photos/{photo['id']}/regions/{created['id']}", json={"points": points}
        )
        assert bad.status_code == 400
    assert client.get(f"/api/photos/{photo['id']}/regions").json()[0]["points"] == new_points

    assert (
        client.patch(
            f"/api/photos/{photo['id']}/regions/missing", json={"points": new_points}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/api/photos/missing/regions/missing", json={"points": new_points}
        ).status_code
        == 404
    )
