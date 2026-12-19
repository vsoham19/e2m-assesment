import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

_lock = threading.Lock()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _read_state(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        return {}


def _used_for(data: dict, feature: str, day: str) -> int:
    entry = data.get(feature)
    if isinstance(entry, dict) and entry.get("date") == day:
        try:
            return int(entry.get("count", 0))
        except (TypeError, ValueError):
            return 0
    return 0


def _write_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def check_daily(path: Path, feature: str, cap: int, today: str | None = None) -> tuple[bool, int]:
    """Return (allowed, uses_today) without changing the counter."""
    path = Path(path)
    day = today or _today()
    with _lock:
        data = _read_state(path)
        used = _used_for(data, feature, day)
        return used < cap, used


def record_daily(path: Path, feature: str, today: str | None = None) -> int:
    """Increment today's counter for `feature` and return the new count."""
    path = Path(path)
    day = today or _today()
    with _lock:
        data = _read_state(path)
        used = _used_for(data, feature, day) + 1
        data[feature] = {"date": day, "count": used}
        _write_state(path, data)
        return used


def consume_daily(
    path: Path, feature: str, cap: int, today: str | None = None
) -> tuple[bool, int]:
    """Reserve one use of `feature` for today if under `cap`.

    Returns (allowed, uses_today). The counter is stored in a small JSON file so the
    daily cap survives restarts.
    """
    path = Path(path)
    day = today or _today()
    with _lock:
        data = _read_state(path)
        used = _used_for(data, feature, day)
        if used >= cap:
            return False, used
        used += 1
        data[feature] = {"date": day, "count": used}
        _write_state(path, data)
        return True, used
