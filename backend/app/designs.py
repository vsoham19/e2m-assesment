import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cleanup import DEFAULT_PAINT_CLEANUP, MAX_PAINT_CLEANUP, MIN_PAINT_CLEANUP

MAX_DESIGNS = 5
MAX_NAME_LENGTH = 60
DEFAULT_DESIGN_NAME = "Design 1"


class DesignNameError(ValueError):
    pass


def new_design(
    name: str,
    assignments: list[dict[str, Any]] | None = None,
    created_at: str | None = None,
    paint_cleanup: int = DEFAULT_PAINT_CLEANUP,
    owner_id: str | None = None,
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4().hex,
        "name": name,
        "assignments": [dict(item) for item in (assignments or [])],
        "paint_cleanup": int(paint_cleanup),
        "render": None,
        "created_at": created_at or datetime.now(timezone.utc).isoformat(),
        "owner_id": owner_id,
    }


def validate_paint_cleanup(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("Paint cleanup must be an integer between 0 and 100.")
    if value < MIN_PAINT_CLEANUP or value > MAX_PAINT_CLEANUP:
        raise ValueError(
            f"Paint cleanup must be between {MIN_PAINT_CLEANUP} and {MAX_PAINT_CLEANUP}."
        )
    return value


def ensure_design_defaults(photo: dict[str, Any]) -> bool:
    """Backfill new per-design fields on records saved by earlier versions."""
    changed = False
    for design in photo.get("designs", []):
        if "paint_cleanup" not in design:
            design["paint_cleanup"] = DEFAULT_PAINT_CLEANUP
            changed = True
        if "owner_id" not in design and photo.get("owner_id") is not None:
            design["owner_id"] = photo["owner_id"]
            changed = True
    return changed


def migrate_photo(photo: dict[str, Any]) -> bool:
    """Upgrade a legacy single-design photo record to the designs list in place."""
    if "designs" in photo:
        return False
    legacy_assignments = photo.pop("design", None) or []
    legacy_render = photo.pop("render", None)
    design = new_design(
        name=DEFAULT_DESIGN_NAME,
        assignments=legacy_assignments,
        created_at=photo.get("created_at"),
        owner_id=photo.get("owner_id"),
    )
    if legacy_render:
        render = dict(legacy_render)
        render.setdefault("file", f"renders/{photo['id']}.jpg")
        design["render"] = render
    photo["designs"] = [design]
    return True


def find_design(photo: dict[str, Any], design_id: str) -> dict[str, Any] | None:
    for design in photo.get("designs", []):
        if design.get("id") == design_id:
            return design
    return None


def default_design_name(designs: list[dict[str, Any]]) -> str:
    existing = {str(design.get("name", "")).strip().lower() for design in designs}
    number = len(designs) + 1
    while f"design {number}" in existing:
        number += 1
    return f"Design {number}"


def validate_design_name(
    name: Any, designs: list[dict[str, Any]], ignore_design_id: str | None = None
) -> str:
    if not isinstance(name, str):
        raise DesignNameError("Design name must be text.")
    cleaned = name.strip()
    if not cleaned:
        raise DesignNameError("Design name must not be empty.")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise DesignNameError(f"Design name must be at most {MAX_NAME_LENGTH} characters.")
    lowered = cleaned.lower()
    for design in designs:
        if design.get("id") == ignore_design_id:
            continue
        if str(design.get("name", "")).strip().lower() == lowered:
            raise DesignNameError("A design with that name already exists.")
    return cleaned


def render_relative_path(photo_id: str, design_id: str) -> str:
    return f"renders/{photo_id}/{design_id}.jpg"


def render_file_path(storage_dir: Path, photo_id: str, design: dict[str, Any]) -> Path:
    render = design.get("render") or {}
    relative = render.get("file") or render_relative_path(photo_id, design["id"])
    return Path(storage_dir) / relative
