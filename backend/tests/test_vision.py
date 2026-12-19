import base64
import io
import json
import logging
import urllib.error
from email.message import Message

import pytest
from PIL import Image

from app import vision
from app.vision import (
    DEFAULT_ASSISTANT_DAILY_CAP,
    DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS,
    DEFAULT_MAX_OUTPUT_TOKENS,
    VISION_MAX_SIDE_PX,
    VISION_PADDING_GREY,
    VISION_TIMEOUT_SECONDS,
    VisionHTTPError,
    VisionNetworkError,
    VisionNotConfiguredError,
    VisionRateLimitError,
    VisionResponseError,
    VisionSettings,
    VisionTimeoutError,
    assistant_daily_cap,
    assistant_max_output_tokens,
    build_payload,
    build_text_payload,
    call_text_model,
    call_vision_model,
    daily_cap,
    max_output_tokens,
    prepare_vision_image,
    resolve_assistant_settings,
    resolve_vision_settings,
)

ENV_NAMES = (
    "VISION_MODEL",
    "LLM_MODEL",
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "LLM_BASE_URL",
    "OPENAI_BASE_URL",
    "DETECT_DAILY_CAP",
    "VISION_MAX_OUTPUT_TOKENS",
    "ASSISTANT_MAX_OUTPUT_TOKENS",
    "ASSISTANT_DAILY_CAP",
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    monkeypatch.setattr(vision, "ENV_PATH", tmp_path / "missing.env")
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def jpeg_bytes(width, height):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 130, 140)).save(buffer, "JPEG")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def chat_reply(content):
    return {"choices": [{"message": {"content": content}}]}


def solid_jpeg(width, height, colour=(200, 60, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


def load_rgb(jpeg):
    image = Image.open(io.BytesIO(jpeg))
    image.load()
    return image.convert("RGB")


def assert_colour_close(actual, expected, tolerance=12):
    assert all(abs(a - b) <= tolerance for a, b in zip(actual, expected)), (actual, expected)


def test_prepare_landscape_photo_is_padded_to_square_top_left_with_gray_bottom():
    assert VISION_MAX_SIDE_PX == 1280
    assert VISION_PADDING_GREY == (128, 128, 128)

    prepared = prepare_vision_image(solid_jpeg(1600, 900))

    assert prepared.size == 1280
    assert prepared.scale == pytest.approx(0.8)
    assert (prepared.width, prepared.height) == (1600, 900)
    with Image.open(io.BytesIO(prepared.jpeg_bytes)) as raw:
        assert raw.format == "JPEG"
    image = load_rgb(prepared.jpeg_bytes)
    assert image.size == (1280, 1280)
    # Photo occupies 1280 x 720 at the top-left; the rest is neutral gray.
    assert_colour_close(image.getpixel((10, 10)), (200, 60, 40))
    assert_colour_close(image.getpixel((1270, 700)), (200, 60, 40))
    assert_colour_close(image.getpixel((10, 740)), VISION_PADDING_GREY, 5)
    assert_colour_close(image.getpixel((640, 900)), VISION_PADDING_GREY, 5)
    assert_colour_close(image.getpixel((1270, 1270)), VISION_PADDING_GREY, 5)


def test_prepare_portrait_photo_is_padded_to_square_top_left_with_gray_right():
    prepared = prepare_vision_image(solid_jpeg(900, 1600))

    assert prepared.size == 1280
    assert prepared.scale == pytest.approx(0.8)
    image = load_rgb(prepared.jpeg_bytes)
    assert image.size == (1280, 1280)
    # Photo occupies 720 x 1280 at the top-left; the right side is neutral gray.
    assert_colour_close(image.getpixel((10, 10)), (200, 60, 40))
    assert_colour_close(image.getpixel((700, 600)), (200, 60, 40))
    assert_colour_close(image.getpixel((10, 1270)), (200, 60, 40))
    assert_colour_close(image.getpixel((760, 600)), VISION_PADDING_GREY, 5)
    assert_colour_close(image.getpixel((1270, 1270)), VISION_PADDING_GREY, 5)


def test_prepare_small_photo_is_not_upscaled_and_pads_to_its_longest_side():
    prepared = prepare_vision_image(solid_jpeg(640, 480))

    assert prepared.scale == 1.0
    assert prepared.size == 640
    image = load_rgb(prepared.jpeg_bytes)
    assert image.size == (640, 640)
    assert_colour_close(image.getpixel((10, 10)), (200, 60, 40))
    assert_colour_close(image.getpixel((320, 440)), (200, 60, 40))
    assert_colour_close(image.getpixel((320, 500)), VISION_PADDING_GREY, 5)
    assert_colour_close(image.getpixel((630, 630)), VISION_PADDING_GREY, 5)


def test_missing_settings_report_not_configured(monkeypatch):
    settings = resolve_vision_settings()
    assert settings.configured is False

    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    assert resolve_vision_settings().configured is False  # VISION_MODEL empty

    with pytest.raises(VisionNotConfiguredError):
        call_vision_model(settings, "prompt", b"image")


def test_settings_and_daily_cap_load_from_dotenv_file(monkeypatch, tmp_path):
    env_file = tmp_path / "backend.env"
    env_file.write_text(
        "\n".join(
            [
                "# comment",
                "LLM_BASE_URL='https://dotenv.test/v1'",
                'LLM_API_KEY="file-key"',
                "VISION_MODEL=file-model",
                "DETECT_DAILY_CAP=7",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(vision, "ENV_PATH", env_file)

    settings = resolve_vision_settings()
    assert settings.configured is True
    assert settings.base_url == "https://dotenv.test/v1"
    assert settings.api_key == "file-key"
    assert settings.model == "file-model"
    assert daily_cap() == 7

    # Real environment variables take precedence over the .env file.
    monkeypatch.setenv("VISION_MODEL", "env-model")
    assert resolve_vision_settings().model == "env-model"


def test_openai_style_env_names_are_accepted_as_fallbacks(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.test/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("VISION_MODEL", "vision-model")

    settings = resolve_vision_settings()

    assert settings.configured is True
    assert settings.base_url == "https://openai.test/v1"
    assert settings.api_key == "openai-key"
    assert settings.model == "vision-model"


def test_daily_cap_defaults_and_invalid_values(monkeypatch):
    assert daily_cap() == 20  # default

    monkeypatch.setenv("DETECT_DAILY_CAP", "5")
    assert daily_cap() == 5

    for bad in ("abc", "-3", "2.5"):
        monkeypatch.setenv("DETECT_DAILY_CAP", bad)
        assert daily_cap() == 20


def test_max_output_tokens_env_defaults_and_fallbacks(monkeypatch):
    assert max_output_tokens() == DEFAULT_MAX_OUTPUT_TOKENS == 700

    monkeypatch.setenv("VISION_MAX_OUTPUT_TOKENS", "350")
    assert max_output_tokens() == 350

    for bad in ("abc", "0", "-10", "2.5"):
        monkeypatch.setenv("VISION_MAX_OUTPUT_TOKENS", bad)
        assert max_output_tokens() == 700


def test_provider_request_sends_max_tokens_from_env(provider_server, monkeypatch):
    settings = VisionSettings(provider_server.base_url, "secret-key-tokens", "vision-x")

    call_vision_model(settings, "PROMPT", b"image-bytes")
    monkeypatch.setenv("VISION_MAX_OUTPUT_TOKENS", "350")
    call_vision_model(settings, "PROMPT", b"image-bytes")

    assert len(provider_server.requests) == 2
    first_body = json.loads(provider_server.requests[0]["body"].decode("utf-8"))
    second_body = json.loads(provider_server.requests[1]["body"].decode("utf-8"))
    assert first_body["max_tokens"] == 700
    assert second_body["max_tokens"] == 350


def test_provider_429_raises_rate_limit_error_with_retry_after_and_no_retry(provider_server):
    provider_server.responder = lambda headers, body: (
        429,
        {"Content-Type": "application/json", "Retry-After": "37"},
        json.dumps({"error": {"message": "Rate limit reached for output tokens"}}).encode(),
    )
    settings = VisionSettings(provider_server.base_url, "secret-key-429", "vision-x")

    with pytest.raises(VisionRateLimitError) as excinfo:
        call_vision_model(settings, "PROMPT", b"image-bytes")

    assert excinfo.value.retry_after == "37"
    assert "secret-key-429" not in str(excinfo.value)
    assert len(provider_server.requests) == 1  # 429 is never retried


def test_provider_429_without_retry_after_has_none(provider_server):
    provider_server.responder = lambda headers, body: (
        429,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": "Too many requests"}}).encode(),
    )
    settings = VisionSettings(provider_server.base_url, "k", "vision-x")

    with pytest.raises(VisionRateLimitError) as excinfo:
        call_vision_model(settings, "PROMPT", b"image-bytes")

    assert excinfo.value.retry_after is None
    assert len(provider_server.requests) == 1


def test_retry_after_is_sanitized():
    def http_error(retry_after):
        headers = Message()
        if retry_after is not None:
            headers["Retry-After"] = retry_after
        return urllib.error.HTTPError(
            "https://llm.test/v1/chat/completions", 429, "rate limited", headers, io.BytesIO(b"")
        )

    assert vision._extract_retry_after(http_error("120")) == "120"
    assert vision._extract_retry_after(http_error("Wed, 21 Oct 2026 07:28:00 GMT")) == (
        "Wed, 21 Oct 2026 07:28:00 GMT"
    )
    assert vision._extract_retry_after(http_error(None)) is None
    assert vision._extract_retry_after(http_error("")) is None
    assert vision._extract_retry_after(http_error("x" * 100)) is None
    assert vision._extract_retry_after(http_error("bad\nvalue")) is None


def test_finish_reason_is_carried_on_the_reply(provider_server):
    provider_server.responder = lambda headers, body: (
        200,
        {"Content-Type": "application/json"},
        json.dumps(
            {
                "choices": [
                    {
                        "message": {"content": '{"regions": [{"label": "window"'},
                        "finish_reason": "length",
                    }
                ]
            }
        ).encode(),
    )
    settings = VisionSettings(provider_server.base_url, "k", "vision-x")

    reply = call_vision_model(settings, "PROMPT", b"image-bytes")

    assert isinstance(reply, str)
    assert reply == '{"regions": [{"label": "window"'
    assert reply.finish_reason == "length"

    provider_server.responder = lambda headers, body: (
        200,
        {"Content-Type": "application/json"},
        json.dumps(
            {"choices": [{"message": {"content": '{"regions": []}'}, "finish_reason": "stop"}]}
        ).encode(),
    )
    stopped = call_vision_model(settings, "PROMPT", b"image-bytes")
    assert stopped.finish_reason == "stop"


def test_build_payload_requests_json_output_mode_with_inline_image():
    payload = build_payload("vision-x", "PROMPT", b"image-bytes")

    assert payload["model"] == "vision-x"
    assert payload["temperature"] == 0
    assert payload["max_tokens"] == DEFAULT_MAX_OUTPUT_TOKENS == 700
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["messages"][0] == {"role": "system", "content": "PROMPT"}
    parts = payload["messages"][1]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"] == (
        "data:image/jpeg;base64," + base64.b64encode(b"image-bytes").decode("ascii")
    )


def test_call_vision_model_posts_completion_request_and_returns_content(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append((request, timeout))
        return FakeResponse(chat_reply('{"regions": []}'))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "secret-key-123", "vision-x")

    content = call_vision_model(settings, "PROMPT", b"jpeg-bytes")

    assert content == '{"regions": []}'
    assert len(calls) == 1
    request, timeout = calls[0]
    assert timeout == VISION_TIMEOUT_SECONDS == 30
    assert request.full_url == "https://llm.test/v1/chat/completions"
    headers = {key.lower(): value for key, value in request.headers.items()}
    assert headers["authorization"] == "Bearer secret-key-123"
    assert headers["content-type"] == "application/json"
    body = json.loads(request.data.decode("utf-8"))
    assert body["model"] == "vision-x"
    assert body["response_format"] == {"type": "json_object"}


def test_call_vision_model_accepts_list_content_parts(monkeypatch):
    monkeypatch.setattr(
        vision.urllib.request,
        "urlopen",
        lambda request, timeout=None: FakeResponse(
            {"choices": [{"message": {"content": [{"type": "text", "text": '{"regions": []}'}]}}]}
        ),
    )
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    assert call_vision_model(settings, "p", b"i") == '{"regions": []}'


def test_retries_once_on_network_error_then_succeeds(monkeypatch):
    attempts = {"count": 0}

    def fake_urlopen(request, timeout=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise urllib.error.URLError(ConnectionResetError("reset"))
        return FakeResponse(chat_reply('{"regions": []}'))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    assert call_vision_model(settings, "p", b"i") == '{"regions": []}'
    assert attempts["count"] == 2


def test_network_error_raises_after_one_retry(monkeypatch):
    attempts = {"count": 0}

    def fake_urlopen(request, timeout=None):
        attempts["count"] += 1
        raise urllib.error.URLError(ConnectionResetError("down"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "secret-key-123", "m")

    with pytest.raises(VisionNetworkError) as excinfo:
        call_vision_model(settings, "p", b"i")

    assert attempts["count"] == 2
    assert "secret-key-123" not in str(excinfo.value)


def test_timeout_retries_once_and_raises_timeout(monkeypatch):
    attempts = {"count": 0}

    def fake_urlopen(request, timeout=None):
        attempts["count"] += 1
        raise TimeoutError("timed out")

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    with pytest.raises(VisionTimeoutError):
        call_vision_model(settings, "p", b"i")

    assert attempts["count"] == 2


def test_timeout_inside_url_error_is_reported_as_timeout(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    with pytest.raises(VisionTimeoutError):
        call_vision_model(settings, "p", b"i")


def test_http_error_is_not_retried(monkeypatch):
    attempts = {"count": 0}

    def fake_urlopen(request, timeout=None):
        attempts["count"] += 1
        raise urllib.error.HTTPError(
            "https://llm.test/v1/chat/completions", 500, "server error", Message(), io.BytesIO(b"")
        )

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    with pytest.raises(VisionHTTPError) as excinfo:
        call_vision_model(settings, "p", b"i")

    assert excinfo.value.status == 500
    assert attempts["count"] == 1


def test_invalid_provider_response_raises_response_error(monkeypatch):
    monkeypatch.setattr(
        vision.urllib.request,
        "urlopen",
        lambda request, timeout=None: FakeResponse({"unexpected": True}),
    )
    settings = VisionSettings("https://llm.test/v1", "k", "m")

    with pytest.raises(VisionResponseError):
        call_vision_model(settings, "p", b"i")


def test_explicit_user_agent_header_is_sent_to_a_real_http_server(provider_server):
    settings = VisionSettings(provider_server.base_url, "secret-key-ua", "vision-x")

    content = call_vision_model(settings, "PROMPT", b"image-bytes")

    assert content == '{"regions": []}'
    assert len(provider_server.requests) == 1
    request = provider_server.requests[0]
    headers = request["headers"]
    assert request["path"] == "/v1/chat/completions"
    assert headers["user-agent"] == "house-renovation-visualizer/1.0"
    assert headers["user-agent"] == vision.USER_AGENT
    assert "python-urllib" not in headers["user-agent"].lower()
    assert headers["authorization"] == "Bearer secret-key-ua"
    assert headers["content-type"] == "application/json"


def _json_response(status, payload):
    return (
        status,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode("utf-8"),
    )


def test_http_403_json_error_body_message_is_extracted(provider_server):
    provider_server.responder = lambda headers, body: _json_response(
        403,
        {
            "error": {
                "message": "Invalid API key supplied.",
                "type": "invalid_request_error",
            }
        },
    )
    settings = VisionSettings(provider_server.base_url, "secret-key-403", "vision-x")

    with pytest.raises(VisionHTTPError) as excinfo:
        call_vision_model(settings, "PROMPT", b"image-bytes")

    error = excinfo.value
    assert error.status == 403
    assert error.provider_message == "Invalid API key supplied."
    assert "secret-key-403" not in str(error)
    assert len(provider_server.requests) == 1  # HTTP errors are not retried


def test_provider_error_message_is_redacted_and_truncated(provider_server):
    provider_server.responder = lambda headers, body: _json_response(
        403,
        {
            "error": {
                "message": "Denied for key secret-key-long because " + "x" * 400,
            }
        },
    )
    settings = VisionSettings(provider_server.base_url, "secret-key-long", "vision-x")

    with pytest.raises(VisionHTTPError) as excinfo:
        call_vision_model(settings, "PROMPT", b"image-bytes")

    message = excinfo.value.provider_message
    assert len(message) <= 200
    assert message.endswith("...")
    assert "secret-key-long" not in message
    assert "[redacted]" in message


def test_provider_error_body_variants(provider_server):
    settings = VisionSettings(provider_server.base_url, "secret-key-variants", "vision-x")
    cases = [
        (
            (403, {"Content-Type": "text/html"}, b"<html><body>Forbidden</body></html>"),
            "",
        ),
        (_json_response(403, {"error": "plain string error"}), "plain string error"),
        (
            _json_response(403, {"error": {"type": "x"}, "message": "top level message"}),
            "top level message",
        ),
        (_json_response(403, {"error": {"code": 7}}), ""),
    ]
    for response, expected in cases:
        provider_server.responder = lambda headers, body, response=response: response
        with pytest.raises(VisionHTTPError) as excinfo:
            call_vision_model(settings, "PROMPT", b"image-bytes")
        assert excinfo.value.provider_message == expected


def test_http_error_path_never_logs_key_headers_or_image(provider_server, caplog):
    caplog.set_level(logging.DEBUG)
    secret = "secret-key-log-check"
    provider_server.responder = lambda headers, body: _json_response(
        403, {"error": {"message": f"Blocked request with Bearer {secret}"}}
    )
    settings = VisionSettings(provider_server.base_url, secret, "vision-x")

    with pytest.raises(VisionHTTPError) as excinfo:
        call_vision_model(settings, "PROMPT", b"UNIQUE-IMAGE-789")

    assert secret not in caplog.text
    assert "Bearer " not in caplog.text
    assert "UNIQUE-IMAGE-789" not in caplog.text
    assert "[redacted]" in excinfo.value.provider_message


def test_assistant_settings_use_llm_model_with_the_same_url_and_key(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "shared-key")
    monkeypatch.setenv("VISION_MODEL", "vision-only-model")

    not_configured = resolve_assistant_settings()
    assert not_configured.configured is False  # LLM_MODEL empty, VISION_MODEL ignored

    monkeypatch.setenv("LLM_MODEL", "assistant-text-model")
    settings = resolve_assistant_settings()
    assert settings.configured is True
    assert settings.base_url == "https://llm.test/v1"
    assert settings.api_key == "shared-key"
    assert settings.model == "assistant-text-model"

    env_file = tmp_path / "assistant.env"
    env_file.write_text("LLM_MODEL=dotenv-text-model\n", encoding="utf-8")
    monkeypatch.setattr(vision, "ENV_PATH", env_file)
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "shared-key")
    assert resolve_assistant_settings().model == "dotenv-text-model"


def test_assistant_max_output_tokens_and_daily_cap_defaults(monkeypatch):
    assert assistant_max_output_tokens() == DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS == 500
    assert assistant_daily_cap() == DEFAULT_ASSISTANT_DAILY_CAP == 50

    monkeypatch.setenv("ASSISTANT_MAX_OUTPUT_TOKENS", "222")
    monkeypatch.setenv("ASSISTANT_DAILY_CAP", "7")
    assert assistant_max_output_tokens() == 222
    assert assistant_daily_cap() == 7

    for bad in ("abc", "0", "-5"):
        monkeypatch.setenv("ASSISTANT_MAX_OUTPUT_TOKENS", bad)
        assert assistant_max_output_tokens() == 500
    for bad in ("abc", "-1", "2.5"):
        monkeypatch.setenv("ASSISTANT_DAILY_CAP", bad)
        assert assistant_daily_cap() == 50


def test_build_text_payload_has_text_only_messages_and_optional_json_mode():
    payload = build_text_payload("text-model", "PROMPT", "USER TEXT", 123, json_mode=True)

    assert payload["model"] == "text-model"
    assert payload["temperature"] == 0
    assert payload["max_tokens"] == 123
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["messages"] == [
        {"role": "system", "content": "PROMPT"},
        {"role": "user", "content": "USER TEXT"},
    ]
    assert "image_url" not in json.dumps(payload)
    assert "data:image" not in json.dumps(payload)

    without_json_mode = build_text_payload(
        "text-model", "PROMPT", "USER TEXT", 123, json_mode=False
    )
    assert "response_format" not in without_json_mode


def test_call_text_model_reuses_client_with_user_agent_and_env_max_tokens(
    provider_server, monkeypatch
):
    settings = VisionSettings(provider_server.base_url, "text-secret-key", "text-model")

    reply = call_text_model(settings, "PROMPT", "USER TEXT")
    monkeypatch.setenv("ASSISTANT_MAX_OUTPUT_TOKENS", "222")
    call_text_model(settings, "PROMPT", "USER TEXT")

    assert reply == '{"regions": []}'
    assert len(provider_server.requests) == 2
    for request in provider_server.requests:
        assert request["path"] == "/v1/chat/completions"
        assert request["headers"]["user-agent"] == "house-renovation-visualizer/1.0"
        assert "python-urllib" not in request["headers"]["user-agent"].lower()
        assert request["headers"]["authorization"] == "Bearer text-secret-key"
        assert request["headers"]["content-type"] == "application/json"
    bodies = [json.loads(item["body"].decode("utf-8")) for item in provider_server.requests]
    assert [body["max_tokens"] for body in bodies] == [500, 222]
    assert bodies[0]["model"] == "text-model"
    assert bodies[0]["response_format"] == {"type": "json_object"}
    assert bodies[0]["messages"] == [
        {"role": "system", "content": "PROMPT"},
        {"role": "user", "content": "USER TEXT"},
    ]

    with pytest.raises(VisionNotConfiguredError):
        call_text_model(VisionSettings(provider_server.base_url, "k", ""), "P", "U")


def test_call_text_model_falls_back_once_when_json_mode_is_rejected(provider_server):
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
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {"choices": [{"message": {"content": 'Sure: {"assignments": []}'}, "finish_reason": "stop"}]}
            ).encode(),
        )

    provider_server.responder = responder
    settings = VisionSettings(provider_server.base_url, "secret-text-key", "text-model")

    reply = call_text_model(settings, "PROMPT", "USER TEXT")

    assert reply == 'Sure: {"assignments": []}'
    assert len(provider_server.requests) == 2
    first = json.loads(provider_server.requests[0]["body"].decode("utf-8"))
    second = json.loads(provider_server.requests[1]["body"].decode("utf-8"))
    assert first["response_format"] == {"type": "json_object"}
    assert "response_format" not in second
    assert second["model"] == first["model"] == "text-model"
    assert second["messages"] == first["messages"]
    for request in provider_server.requests:
        assert request["headers"]["user-agent"] == "house-renovation-visualizer/1.0"


def test_call_text_model_does_not_fall_back_on_429_or_auth_errors(provider_server):
    settings = VisionSettings(provider_server.base_url, "secret-text-key", "text-model")

    provider_server.responder = lambda headers, body: (
        429,
        {"Content-Type": "application/json", "Retry-After": "9"},
        json.dumps({"error": {"message": "Too many requests"}}).encode(),
    )
    with pytest.raises(VisionRateLimitError) as excinfo:
        call_text_model(settings, "PROMPT", "USER TEXT")
    assert excinfo.value.retry_after == "9"
    assert len(provider_server.requests) == 1

    provider_server.responder = lambda headers, body: (
        401,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": "invalid api key"}}).encode(),
    )
    with pytest.raises(VisionHTTPError) as excinfo:
        call_text_model(settings, "PROMPT", "USER TEXT")
    assert excinfo.value.status == 401
    assert excinfo.value.provider_message == "invalid api key"
    assert len(provider_server.requests) == 2  # no json-mode fallback on 401

    provider_server.responder = lambda headers, body: (
        500,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": "server error"}}).encode(),
    )
    with pytest.raises(VisionHTTPError) as excinfo:
        call_text_model(settings, "PROMPT", "USER TEXT")
    assert excinfo.value.status == 500
    assert len(provider_server.requests) == 3


def test_call_text_model_raises_when_fallback_also_fails(provider_server):
    provider_server.responder = lambda headers, body: (
        400,
        {"Content-Type": "application/json"},
        json.dumps({"error": {"message": "bad request"}}).encode(),
    )
    settings = VisionSettings(provider_server.base_url, "k", "text-model")

    with pytest.raises(VisionHTTPError) as excinfo:
        call_text_model(settings, "PROMPT", "USER TEXT")

    assert excinfo.value.status == 400
    assert excinfo.value.provider_message == "bad request"
    assert len(provider_server.requests) == 2
    first = json.loads(provider_server.requests[0]["body"].decode("utf-8"))
    second = json.loads(provider_server.requests[1]["body"].decode("utf-8"))
    assert "response_format" in first and "response_format" not in second


def test_key_and_image_are_never_logged(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    secret_key = "sk-secret-do-not-log-123"
    unique_image = b"UNIQUE-IMAGE-BYTES-456"
    unique_b64 = base64.b64encode(unique_image).decode("ascii")
    settings = VisionSettings("https://llm.test/v1", secret_key, "vision-x")

    monkeypatch.setattr(
        vision.urllib.request,
        "urlopen",
        lambda request, timeout=None: FakeResponse(chat_reply('{"regions": []}')),
    )
    call_vision_model(settings, "prompt text", unique_image)

    def failing_urlopen(request, timeout=None):
        raise urllib.error.URLError(ConnectionResetError("down"))

    monkeypatch.setattr(vision.urllib.request, "urlopen", failing_urlopen)
    with pytest.raises(VisionNetworkError) as excinfo:
        call_vision_model(settings, "prompt text", unique_image)

    logs = caplog.text
    assert secret_key not in logs
    assert unique_b64 not in logs
    assert "UNIQUE-IMAGE-BYTES-456" not in logs
    assert secret_key not in str(excinfo.value)
    assert unique_b64 not in str(excinfo.value)
