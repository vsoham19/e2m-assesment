"""Minimal OpenAI-compatible vision client (chat completions with json output mode).

Used by "Detect regions". The API key never leaves the backend and is never logged;
image bytes are only base64-encoded into the request body in memory.
"""

import base64
import io
import json
import os
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .config import ENV_PATH

VISION_MAX_SIDE_PX = 1280
VISION_JPEG_QUALITY = 85
VISION_TIMEOUT_SECONDS = 30
VISION_MAX_ATTEMPTS = 2  # first attempt + one retry on network error
DEFAULT_DAILY_CAP = 20
DEFAULT_MAX_OUTPUT_TOKENS = 700
DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS = 500
DEFAULT_ASSISTANT_DAILY_CAP = 50

# Explicit agent: the default "Python-urllib/x.y" agent is blocked by some providers.
USER_AGENT = "house-renovation-visualizer/1.0"
MAX_PROVIDER_ERROR_BYTES = 8192
MAX_PROVIDER_ERROR_CHARS = 200
_RETRY_AFTER_PATTERN = re.compile(r"^[0-9A-Za-z ,:+-]{1,64}$")

# Neutral gray used to pad the downscaled photo to a square (image stays top-left).
VISION_PADDING_GREY = (128, 128, 128)


class VisionError(RuntimeError):
    pass


class VisionNotConfiguredError(VisionError):
    pass


class VisionTimeoutError(VisionError):
    pass


class VisionNetworkError(VisionError):
    pass


class VisionHTTPError(VisionError):
    def __init__(self, status: int, provider_message: str = ""):
        self.status = status
        self.provider_message = provider_message
        super().__init__(f"Vision service returned HTTP {status}.")


class VisionRateLimitError(VisionError):
    """Provider answered HTTP 429 (not retried)."""

    def __init__(self, retry_after: str | None = None):
        self.retry_after = retry_after
        super().__init__("Vision service rate limited the request.")


class VisionResponseError(VisionError):
    pass


class VisionReply(str):
    """Model reply text that also carries the provider's finish_reason (e.g. "length")."""

    finish_reason: str | None

    def __new__(cls, content: str, finish_reason: str | None = None):
        instance = super().__new__(cls, content)
        instance.finish_reason = finish_reason
        return instance


@dataclass(frozen=True)
class VisionSettings:
    base_url: str
    api_key: str
    model: str

    @property
    def configured(self) -> bool:
        return bool(self.base_url.strip() and self.api_key.strip() and self.model.strip())


def _dotenv_values() -> dict[str, str]:
    """Read backend/.env as a dict (environment variables take precedence)."""
    path = Path(ENV_PATH)
    if not path.is_file():
        return {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values: dict[str, str] = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _env(*names: str, dotenv: dict[str, str] | None = None) -> str:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    for name in names:
        value = (dotenv or {}).get(name, "")
        if value and value.strip():
            return value.strip()
    return ""


def resolve_vision_settings() -> VisionSettings:
    dotenv = _dotenv_values()
    return VisionSettings(
        base_url=_env("LLM_BASE_URL", "OPENAI_BASE_URL", dotenv=dotenv),
        api_key=_env("LLM_API_KEY", "OPENAI_API_KEY", dotenv=dotenv),
        model=_env("VISION_MODEL", dotenv=dotenv),
    )


def resolve_assistant_settings() -> VisionSettings:
    """Same endpoint/key as the vision call, but the model comes from LLM_MODEL."""
    dotenv = _dotenv_values()
    return VisionSettings(
        base_url=_env("LLM_BASE_URL", "OPENAI_BASE_URL", dotenv=dotenv),
        api_key=_env("LLM_API_KEY", "OPENAI_API_KEY", dotenv=dotenv),
        model=_env("LLM_MODEL", dotenv=dotenv),
    )


def daily_cap() -> int:
    raw = _env("DETECT_DAILY_CAP", dotenv=_dotenv_values())
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_DAILY_CAP
    return value if value >= 0 else DEFAULT_DAILY_CAP


def max_output_tokens() -> int:
    raw = _env("VISION_MAX_OUTPUT_TOKENS", dotenv=_dotenv_values())
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_OUTPUT_TOKENS
    return value if value > 0 else DEFAULT_MAX_OUTPUT_TOKENS


def assistant_max_output_tokens() -> int:
    raw = _env("ASSISTANT_MAX_OUTPUT_TOKENS", dotenv=_dotenv_values())
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS
    return value if value > 0 else DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS


def assistant_daily_cap() -> int:
    raw = _env("ASSISTANT_DAILY_CAP", dotenv=_dotenv_values())
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_ASSISTANT_DAILY_CAP
    return value if value >= 0 else DEFAULT_ASSISTANT_DAILY_CAP


@dataclass(frozen=True)
class PaddedImage:
    """Downscaled photo padded to a square (top-left) for the vision model."""

    jpeg_bytes: bytes
    size: int  # square side in pixels sent to the model (0-1000 grid spans this on both axes)
    scale: float  # downscale factor applied to the original photo (<= 1.0)
    width: int  # original photo width
    height: int  # original photo height


def prepare_vision_image(
    image_bytes: bytes, max_side: int = VISION_MAX_SIDE_PX
) -> PaddedImage:
    """Downscale (longest side <= max_side), pad to a square with neutral gray.

    The photo is placed at the top-left corner of the square (no centering). Small
    photos are not upscaled: the square side is the downscaled longest side.
    """
    with Image.open(io.BytesIO(image_bytes)) as source:
        image = source.convert("RGB")
        width, height = image.size
        longest = max(width, height)
        scale = min(1.0, float(max_side) / float(longest))
        if scale < 1.0:
            target = (
                max(1, round(width * scale)),
                max(1, round(height * scale)),
            )
            image = image.resize(target, Image.Resampling.LANCZOS)
        down_width, down_height = image.size
        size = max(down_width, down_height)
        canvas = Image.new("RGB", (size, size), VISION_PADDING_GREY)
        canvas.paste(image, (0, 0))
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=VISION_JPEG_QUALITY)
    return PaddedImage(
        jpeg_bytes=buffer.getvalue(),
        size=size,
        scale=scale,
        width=width,
        height=height,
    )


def build_payload(
    model: str,
    prompt: str,
    image_bytes: bytes,
    max_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> dict:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": int(max_tokens),
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Detect the regions in this photo and return JSON only.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                    },
                ],
            },
        ],
    }


def build_text_payload(
    model: str,
    prompt: str,
    user_text: str,
    max_tokens: int = DEFAULT_ASSISTANT_MAX_OUTPUT_TOKENS,
    json_mode: bool = True,
) -> dict:
    payload: dict = {
        "model": model,
        "temperature": 0,
        "max_tokens": int(max_tokens),
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_text},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload


def _extract_reply(response_body: dict) -> tuple[str, str | None]:
    try:
        choice = response_body["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise VisionResponseError("Vision service returned an unexpected response.") from exc
    finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
    if not isinstance(finish_reason, str) or not finish_reason.strip():
        finish_reason = None
    if isinstance(content, str):
        return content, finish_reason
    if isinstance(content, list):
        parts = [
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        if parts:
            return "\n".join(parts), finish_reason
    raise VisionResponseError("Vision service returned an unexpected response.")


def _read_error_body(exc: urllib.error.HTTPError) -> bytes:
    try:
        return exc.read(MAX_PROVIDER_ERROR_BYTES) or b""
    except Exception:
        return b""


def _extract_provider_message(raw: bytes) -> str:
    """Return the JSON "error" message from a provider error body, or ""."""
    if not raw:
        return ""
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    message = ""
    if isinstance(error, dict):
        candidate = error.get("message")
        if isinstance(candidate, str):
            message = candidate
    elif isinstance(error, str):
        message = error
    if not message:
        candidate = payload.get("message")
        if isinstance(candidate, str):
            message = candidate
    return message


def _sanitize_provider_message(message: str, secret: str = "") -> str:
    """Make a provider error message safe and short for API error details."""
    text = "".join(ch if ch.isprintable() else " " for ch in message)
    if secret:
        text = text.replace(secret, "[redacted]")
    text = " ".join(text.split())
    if len(text) > MAX_PROVIDER_ERROR_CHARS:
        text = text[: MAX_PROVIDER_ERROR_CHARS - 3].rstrip() + "..."
    return text


def _extract_retry_after(exc: urllib.error.HTTPError) -> str | None:
    try:
        raw = exc.headers.get("Retry-After") if exc.headers is not None else None
    except Exception:
        return None
    if not raw:
        return None
    value = str(raw).strip()
    if not value or not _RETRY_AFTER_PATTERN.match(value):
        return None
    return value


def _post_chat_completion(settings: VisionSettings, payload: dict) -> VisionReply:
    """Shared OpenAI-compatible chat completion call (vision and text models).

    Explicit User-Agent, 30s timeout, one retry on network error/timeout, 429 and
    HTTP error handling are identical for every caller.
    """
    url = settings.base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {settings.api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }

    last_timeout = False
    last_error: Exception | None = None
    for _attempt in range(VISION_MAX_ATTEMPTS):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=VISION_TIMEOUT_SECONDS) as response:
                raw = response.read()
            try:
                response_body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise VisionResponseError(
                    "Vision service returned an unexpected response."
                ) from exc
            content, finish_reason = _extract_reply(response_body)
            return VisionReply(content, finish_reason)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise VisionRateLimitError(_extract_retry_after(exc)) from exc
            provider_message = _sanitize_provider_message(
                _extract_provider_message(_read_error_body(exc)), settings.api_key
            )
            raise VisionHTTPError(exc.code, provider_message) from exc
        except (TimeoutError, socket.timeout) as exc:
            last_timeout = True
            last_error = exc
        except urllib.error.URLError as exc:
            last_timeout = isinstance(exc.reason, (TimeoutError, socket.timeout))
            last_error = exc
        except OSError as exc:
            last_timeout = False
            last_error = exc

    if last_timeout:
        raise VisionTimeoutError("Vision request timed out.") from last_error
    raise VisionNetworkError("Could not reach the vision service.") from last_error


def call_vision_model(settings: VisionSettings, prompt: str, image_bytes: bytes) -> VisionReply:
    if not settings.configured:
        raise VisionNotConfiguredError("Vision model is not configured.")
    payload = build_payload(
        settings.model, prompt, image_bytes, max_tokens=max_output_tokens()
    )
    return _post_chat_completion(settings, payload)


# Provider errors that mean "response_format json_object is not supported here".
_JSON_MODE_FALLBACK_STATUSES = (400, 422)


def call_text_model(
    settings: VisionSettings,
    prompt: str,
    user_text: str,
    max_tokens: int | None = None,
) -> VisionReply:
    """Text-only chat completion on the same client; tries json mode, falls back once."""
    if not settings.configured:
        raise VisionNotConfiguredError("Text model is not configured.")
    tokens = assistant_max_output_tokens() if max_tokens is None else int(max_tokens)
    payload = build_text_payload(settings.model, prompt, user_text, tokens, json_mode=True)
    try:
        return _post_chat_completion(settings, payload)
    except VisionHTTPError as exc:
        if exc.status not in _JSON_MODE_FALLBACK_STATUSES:
            raise
    fallback_payload = build_text_payload(
        settings.model, prompt, user_text, tokens, json_mode=False
    )
    return _post_chat_completion(settings, fallback_payload)
