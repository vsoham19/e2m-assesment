import json
import os
import subprocess
import sys
from pathlib import Path

from app import config


BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_allowed_origins_parsing_handles_commas_whitespace_and_trailing_slashes():
    assert config.parse_allowed_origins("") == []
    assert config.parse_allowed_origins("   ") == []
    assert config.parse_allowed_origins(
        " https://app.example.com/ , https://second.example.com ,, "
    ) == ["https://app.example.com", "https://second.example.com"]


def test_storage_dir_defaults_to_backend_storage_and_accepts_env_override(tmp_path):
    assert config.resolve_storage_dir("") == config.BASE_DIR / "storage"
    assert config.resolve_storage_dir("   ") == config.BASE_DIR / "storage"
    override = tmp_path / "persistent-storage"
    assert config.resolve_storage_dir(str(override)) == override

    script = (
        "import json, os;"
        "from app import config, main, store, images;"
        "print(json.dumps({"
        "'storage': str(config.STORAGE_DIR),"
        "'originals': str(config.ORIGINALS_DIR),"
        "'renders': str(config.RENDERS_DIR),"
        "'textures': str(config.TEXTURES_DIR),"
        "'rates': str(config.RATES_PATH),"
        "'usage': str(config.USAGE_PATH),"
        "'db': str(config.DB_PATH),"
        "'main_storage': str(main.STORAGE_DIR),"
        "'main_renders': str(main.RENDERS_DIR),"
        "'main_usage': str(main.USAGE_PATH),"
        "'store_storage': str(store.STORAGE_DIR),"
        "'store_db': str(store.DB_PATH),"
        "'images_originals': str(images.ORIGINALS_DIR)"
        "}))"
    )
    env = os.environ.copy()
    env["STORAGE_DIR"] = str(override)
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    paths = json.loads(completed.stdout.strip().splitlines()[-1])
    expected = {
        "storage": override,
        "originals": override / "originals",
        "renders": override / "renders",
        "textures": override / "textures",
        "rates": override / "rates.json",
        "usage": override / "usage.json",
        "db": override / "db.json",
        "main_storage": override,
        "main_renders": override / "renders",
        "main_usage": override / "usage.json",
        "store_storage": override,
        "store_db": override / "db.json",
        "images_originals": override / "originals",
    }
    for key, value in expected.items():
        assert Path(paths[key]) == value, key


def test_health_returns_ok(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_allows_localhost_by_default(client, monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)

    preflight = client.options(
        "/api/photos",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-user-id",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "x-user-id" in preflight.headers["access-control-allow-headers"].lower()

    simple = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert simple.status_code == 200
    assert simple.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "retry-after" in simple.headers["access-control-expose-headers"].lower()


def test_cors_uses_allowed_origins_env_and_refuses_other_origins(client, monkeypatch):
    monkeypatch.setenv(
        "ALLOWED_ORIGINS",
        "https://app.example.com/, https://second.example.com",
    )

    for origin in ("https://app.example.com", "https://second.example.com"):
        preflight = client.options(
            "/api/photos/p1/designs/d1/render",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-user-id, content-type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin
        allowed_headers = preflight.headers["access-control-allow-headers"].lower()
        assert "x-user-id" in allowed_headers
        assert "content-type" in allowed_headers

        simple = client.get("/api/materials", headers={"Origin": origin})
        assert simple.status_code == 200
        assert simple.headers["access-control-allow-origin"] == origin
        assert "retry-after" in simple.headers["access-control-expose-headers"].lower()

    blocked_preflight = client.options(
        "/api/photos",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-user-id",
        },
    )
    assert blocked_preflight.status_code == 400
    assert "origin" in blocked_preflight.text.lower()
    assert "access-control-allow-origin" not in blocked_preflight.headers

    blocked_simple = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert blocked_simple.status_code == 200
    assert "access-control-allow-origin" not in blocked_simple.headers
    assert "access-control-allow-origin" not in client.get(
        "/api/health", headers={"Origin": "http://localhost:5173"}
    ).headers
