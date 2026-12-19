import hashlib
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .cleanup import DEFAULT_PAINT_CLEANUP, clean_lightness
from .geometry import build_region_masks
from .materials import (
    CUSTOM_PAINT_ID,
    ensure_textures,
    get_material,
    hex_to_lab,
    material_allowed_on_region,
    normalize_hex_color,
    texture_path,
)

TEXTURE_DETAIL_STRENGTH = 0.55


class DesignError(ValueError):
    pass


def render_input_hash(
    regions: Sequence[dict[str, Any]],
    assignments: Sequence[dict[str, Any]],
    paint_cleanup: float = DEFAULT_PAINT_CLEANUP,
) -> str:
    canonical = {
        "regions": sorted(
            (
                {
                    "id": region["id"],
                    "type": region["type"],
                    "points": [
                        {"x": float(point["x"]), "y": float(point["y"])}
                        for point in region["points"]
                    ],
                }
                for region in regions
            ),
            key=lambda region: region["id"],
        ),
        "design": sorted(
            (
                {
                    "region_id": item["region_id"],
                    "material_id": item["material_id"],
                    **(
                        {"color": str(item["color"]).strip().lower()}
                        if item.get("color") is not None
                        else {}
                    ),
                }
                for item in assignments
            ),
            key=lambda item: (item["region_id"], item["material_id"]),
        ),
        "paint_cleanup": int(paint_cleanup),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_assignments(
    assignments: Sequence[dict[str, Any]], regions: Sequence[dict[str, Any]]
) -> dict[str, str]:
    region_by_id = {region["id"]: region for region in regions}
    resolved: dict[str, str] = {}
    for item in assignments:
        region_id = item.get("region_id")
        material_id = item.get("material_id")
        color = item.get("color")
        if not isinstance(material_id, str) or get_material(material_id) is None:
            raise DesignError(f"Unknown material id: {material_id}")
        if region_id not in region_by_id:
            raise DesignError(f"Unknown region id: {region_id}")
        region_type = region_by_id[region_id].get("type", "other")
        if not material_allowed_on_region(material_id, region_type):
            raise DesignError(
                f"Material '{material_id}' is not allowed on a '{region_type}' region."
            )
        if material_id == CUSTOM_PAINT_ID:
            if color is None:
                raise DesignError("Custom paint needs a #RRGGBB colour value.")
            if normalize_hex_color(color) is None:
                raise DesignError("Invalid colour. Use a #RRGGBB hex value.")
        elif color is not None:
            raise DesignError("Colour is only allowed for the custom paint option.")
        if region_id in resolved:
            raise DesignError("Each region can only have one material.")
        resolved[region_id] = material_id
    return resolved


def normalized_design_assignments(
    assignments: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return the canonical saved form of assignments (lower-case colour for custom paint)."""
    normalized: list[dict[str, Any]] = []
    for item in assignments:
        material_id = item.get("material_id")
        entry: dict[str, Any] = {
            "region_id": item.get("region_id"),
            "material_id": material_id,
        }
        if material_id == CUSTOM_PAINT_ID:
            color = normalize_hex_color(item.get("color"))
            if color is None:
                raise DesignError("Invalid colour. Use a #RRGGBB hex value.")
            entry["color"] = color
        normalized.append(entry)
    return normalized


def paint_colors_for(
    assignments: Sequence[dict[str, Any]], resolved: dict[str, str]
) -> dict[str, str]:
    colors: dict[str, str] = {}
    for item in assignments:
        region_id = item.get("region_id")
        if resolved.get(region_id) == CUSTOM_PAINT_ID:
            color = normalize_hex_color(item.get("color"))
            if color is None:
                raise DesignError("Invalid colour. Use a #RRGGBB hex value.")
            colors[region_id] = color
    return colors


def _feather(mask: np.ndarray) -> np.ndarray:
    coverage = mask.astype(np.float32)
    blurred = cv2.GaussianBlur(coverage, (5, 5), 1.0)
    return blurred * coverage


def _load_texture_lab(textures_dir: Path, material_id: str) -> np.ndarray:
    path = texture_path(textures_dir, material_id)
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise DesignError(f"Texture file is missing for material: {material_id}")
    return cv2.cvtColor(image.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)


def render_design(
    original_bgr: np.ndarray,
    regions: Sequence[dict[str, Any]],
    assignments: dict[str, str],
    textures_dir: Path,
    paint_cleanup: float = DEFAULT_PAINT_CLEANUP,
    paint_colors: dict[str, str] | None = None,
) -> np.ndarray:
    if (
        not isinstance(original_bgr, np.ndarray)
        or original_bgr.ndim != 3
        or original_bgr.shape[2] != 3
        or original_bgr.dtype != np.uint8
    ):
        raise ValueError("original_bgr must be an HxWx3 uint8 image.")

    regions = list(regions)
    height, width = original_bgr.shape[:2]
    masks = build_region_masks((height, width), regions)

    base_lab = cv2.cvtColor(original_bgr.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    result_lab = base_lab.copy()
    any_mask = np.zeros((height, width), dtype=bool)

    colors = paint_colors or {}
    paint_cache: dict[str, tuple[float, float]] = {}
    texture_cache: dict[str, np.ndarray] = {}

    for region in regions:
        material_id = assignments.get(region["id"])
        if material_id is None:
            continue
        material = get_material(material_id)
        if material is None:
            raise DesignError(f"Unknown material id: {material_id}")

        mask = masks[region["id"]]
        if not mask.any():
            continue
        any_mask |= mask
        alpha = _feather(mask)

        ys, xs = np.nonzero(mask)
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        x0, x1 = int(xs.min()), int(xs.max()) + 1

        alpha3 = alpha[y0:y1, x0:x1, None]
        current = result_lab[y0:y1, x0:x1]

        if material["category"] == "paint":
            if material_id == CUSTOM_PAINT_ID:
                color_hex = normalize_hex_color(colors.get(region["id"]))
                if color_hex is None:
                    raise DesignError("Custom colour paint needs a #RRGGBB colour.")
            else:
                color_hex = material.get("hex")
                if not color_hex:
                    raise DesignError(f"Material has no colour: {material_id}")
            if color_hex not in paint_cache:
                _, a, b = hex_to_lab(color_hex)
                paint_cache[color_hex] = (a, b)
            target_a, target_b = paint_cache[color_hex]
            target = np.empty_like(current)
            if paint_cleanup > 0:
                target[..., 0] = clean_lightness(
                    np.ascontiguousarray(current[..., 0]), paint_cleanup
                )
            else:
                target[..., 0] = current[..., 0]
            target[..., 1] = target_a
            target[..., 2] = target_b
        else:
            if material_id not in texture_cache:
                texture_cache[material_id] = _load_texture_lab(textures_dir, material_id)
            texture_lab = texture_cache[material_id]
            tile_height, tile_width = texture_lab.shape[:2]
            rows = np.arange(y0, y1) % tile_height
            cols = np.arange(x0, x1) % tile_width
            tile = texture_lab[np.ix_(rows, cols)]

            original_lightness = base_lab[y0:y1, x0:x1, 0]
            texture_mean = max(float(texture_lab[..., 0].mean()), 1e-3)
            detail = (tile[..., 0] - texture_mean) / texture_mean
            factor = np.clip(1.0 + TEXTURE_DETAIL_STRENGTH * detail, 0.35, 1.6)

            masked_lightness = original_lightness[mask[y0:y1, x0:x1]]
            reference = max(float(masked_lightness.mean()), 1e-3)
            shade = np.clip(original_lightness / reference, 0.3, 1.7)

            target = np.empty_like(current)
            target[..., 0] = np.clip(original_lightness * factor, 0.0, 100.0)
            target[..., 1] = np.clip(tile[..., 1] * shade, -127.0, 127.0)
            target[..., 2] = np.clip(tile[..., 2] * shade, -127.0, 127.0)

        result_lab[y0:y1, x0:x1] = current * (1.0 - alpha3) + target * alpha3

    rendered_bgr = cv2.cvtColor(result_lab, cv2.COLOR_LAB2BGR)
    converted = np.clip(np.rint(rendered_bgr * 255.0), 0.0, 255.0).astype(np.uint8)
    output = original_bgr.copy()
    output[any_mask] = converted[any_mask]
    return output


def render_photo(
    original_path: Path,
    output_path: Path,
    regions: Sequence[dict[str, Any]],
    assignments: dict[str, str],
    textures_dir: Path,
    paint_cleanup: float = DEFAULT_PAINT_CLEANUP,
    paint_colors: dict[str, str] | None = None,
) -> float:
    ensure_textures(textures_dir)
    started = time.perf_counter()
    image = cv2.imread(str(original_path), cv2.IMREAD_COLOR)
    if image is None:
        raise DesignError("Could not read the original image.")
    rendered = render_design(
        image,
        regions,
        assignments,
        textures_dir,
        paint_cleanup=paint_cleanup,
        paint_colors=paint_colors,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), rendered, [cv2.IMWRITE_JPEG_QUALITY, 92]):
        raise OSError(f"Could not write rendered image: {output_path}")
    return (time.perf_counter() - started) * 1000.0
