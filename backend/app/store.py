import copy
import json
import os
import threading
from collections.abc import Callable
from typing import Any

from . import designs as design_utils
from .config import DB_PATH, STORAGE_DIR

_UNSET = object()
_lock = threading.Lock()
_cache: dict[str, Any] | None = None


def _owned(photo: dict[str, Any], owner_id: Any) -> bool:
    if owner_id is _UNSET:
        return True
    return photo.get("owner_id") == owner_id


def _read() -> dict[str, Any]:
    global _cache
    if _cache is None:
        if DB_PATH.exists():
            _cache = json.loads(DB_PATH.read_text(encoding="utf-8"))
        else:
            _cache = {"photos": {}}
        changed = False
        for photo in _cache.get("photos", {}).values():
            if design_utils.migrate_photo(photo):
                changed = True
            elif design_utils.ensure_design_defaults(photo):
                changed = True
        if changed:
            _write(_cache)
    return _cache


def _write(data: dict[str, Any]) -> None:
    global _cache
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, DB_PATH)
    _cache = data


def list_photos(owner_id: Any = _UNSET) -> list[dict[str, Any]]:
    with _lock:
        photos = [
            copy.deepcopy(photo)
            for photo in _read()["photos"].values()
            if _owned(photo, owner_id)
        ]
    return sorted(photos, key=lambda photo: photo["created_at"], reverse=True)


def get_photo(photo_id: str, owner_id: Any = _UNSET) -> dict[str, Any] | None:
    with _lock:
        photo = _read()["photos"].get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return None
        return copy.deepcopy(photo)


def add_photo(photo: dict[str, Any]) -> dict[str, Any]:
    record = copy.deepcopy(photo)
    design_utils.migrate_photo(record)
    with _lock:
        data = _read()
        data.setdefault("photos", {})[record["id"]] = record
        _write(data)
    return copy.deepcopy(record)


def update_photo(
    photo_id: str, changes: dict[str, Any], owner_id: Any = _UNSET
) -> dict[str, Any] | None:
    with _lock:
        data = _read()
        photo = data.get("photos", {}).get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return None
        photo.update(changes)
        _write(data)
        return copy.deepcopy(photo)


def modify_photo(
    photo_id: str,
    mutator: Callable[[dict[str, Any]], Any],
    owner_id: Any = _UNSET,
) -> tuple[bool, Any]:
    with _lock:
        data = _read()
        photo = data.get("photos", {}).get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return False, None
        result = mutator(photo)
        _write(data)
        return True, result


def list_regions(photo_id: str, owner_id: Any = _UNSET) -> list[dict[str, Any]] | None:
    with _lock:
        photo = _read()["photos"].get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return None
        return [dict(region) for region in photo.get("regions", [])]


def add_region(
    photo_id: str, region: dict[str, Any], owner_id: Any = _UNSET
) -> dict[str, Any] | None:
    with _lock:
        data = _read()
        photo = data.get("photos", {}).get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return None
        photo.setdefault("regions", []).append(dict(region))
        _write(data)
        return dict(region)


def delete_region(
    photo_id: str, region_id: str, owner_id: Any = _UNSET
) -> bool | None:
    with _lock:
        data = _read()
        photo = data.get("photos", {}).get(photo_id)
        if photo is None or not _owned(photo, owner_id):
            return None
        regions = photo.get("regions", [])
        remaining = [region for region in regions if region.get("id") != region_id]
        if len(remaining) == len(regions):
            return False
        photo["regions"] = remaining
        for design in photo.get("designs", []):
            design["assignments"] = [
                item
                for item in design.get("assignments", [])
                if item.get("region_id") != region_id
            ]
        if "design" in photo:
            photo["design"] = [
                item for item in photo["design"] if item.get("region_id") != region_id
            ]
        _write(data)
        return True
