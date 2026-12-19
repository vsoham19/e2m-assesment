import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import images, main, store, vision


def _completion_reply(content='{"regions": []}'):
    return (200, {"Content-Type": "application/json"}, json.dumps(
        {"choices": [{"message": {"content": content}}]}
    ).encode("utf-8"))


class _FakeProvider:
    """Local OpenAI-compatible HTTP server for vision-client tests (no real network)."""

    def __init__(self):
        self.requests = []
        self.responder = lambda headers, body: _completion_reply()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                headers = {key.lower(): value for key, value in self.headers.items()}
                provider.requests.append(
                    {"path": self.path, "headers": headers, "body": body}
                )
                status, response_headers, payload = provider.responder(headers, body)
                self.send_response(status)
                for key, value in response_headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


@pytest.fixture()
def provider_server():
    provider = _FakeProvider()
    yield provider
    provider.close()


def encode_image(width=800, height=600, fmt="JPEG"):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (96, 128, 160)).save(buffer, fmt)
    return buffer.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    originals = tmp_path / "originals"
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "db.json")
    monkeypatch.setattr(store, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(store, "_cache", None)
    monkeypatch.setattr(images, "ORIGINALS_DIR", originals)
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(main, "ORIGINALS_DIR", originals)
    monkeypatch.setattr(main, "RENDERS_DIR", tmp_path / "renders")
    monkeypatch.setattr(main, "TEXTURES_DIR", tmp_path / "textures")
    monkeypatch.setattr(main, "RATES_PATH", tmp_path / "rates.json")
    monkeypatch.setattr(main, "USAGE_PATH", tmp_path / "usage.json")
    monkeypatch.setattr(vision, "ENV_PATH", tmp_path / "missing.env")
    for name in (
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
    ):
        monkeypatch.delenv(name, raising=False)
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture()
def upload_photo(client):
    def _upload(data=None, filename="house.jpg", content_type="image/jpeg"):
        payload = data if data is not None else encode_image()
        return client.post(
            "/api/photos",
            files={"file": (filename, payload, content_type)},
        )

    return _upload
