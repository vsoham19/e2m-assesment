import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def resolve_storage_dir(raw: str | None = None) -> Path:
    value = os.environ.get("STORAGE_DIR", "") if raw is None else raw
    cleaned = str(value).strip()
    if not cleaned:
        return BASE_DIR / "storage"
    path = Path(cleaned).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def parse_allowed_origins(raw: str | None = None) -> list[str]:
    value = os.environ.get("ALLOWED_ORIGINS", "") if raw is None else raw
    origins: list[str] = []
    for item in str(value or "").split(","):
        origin = item.strip().rstrip("/")
        if origin:
            origins.append(origin)
    return origins


def get_allowed_origins() -> list[str]:
    return parse_allowed_origins()


ENV_PATH = BASE_DIR / ".env"
PROMPTS_DIR = BASE_DIR / "prompts"
PROMPT_PATH = PROMPTS_DIR / "detect_regions.txt"
ASSISTANT_PROMPT_PATH = PROMPTS_DIR / "design_assistant.txt"
STORAGE_DIR = resolve_storage_dir()
ORIGINALS_DIR = STORAGE_DIR / "originals"
RENDERS_DIR = STORAGE_DIR / "renders"
TEXTURES_DIR = STORAGE_DIR / "textures"
RATES_PATH = STORAGE_DIR / "rates.json"
USAGE_PATH = STORAGE_DIR / "usage.json"
DB_PATH = STORAGE_DIR / "db.json"

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_SIDE = 2560

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
