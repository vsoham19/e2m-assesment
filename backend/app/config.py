from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
PROMPTS_DIR = BASE_DIR / "prompts"
PROMPT_PATH = PROMPTS_DIR / "detect_regions.txt"
ASSISTANT_PROMPT_PATH = PROMPTS_DIR / "design_assistant.txt"
STORAGE_DIR = BASE_DIR / "storage"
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
