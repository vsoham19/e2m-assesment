import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .regions import REGION_TYPES

TEXTURE_SIZE = 256

CUSTOM_PAINT_ID = "paint_custom"
HEX_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")

PAINT_COLOURS = (
    {
        "id": "paint_warm_white",
        "name": "Warm White",
        "category": "paint",
        "hex": "#ede6da",
        "aliases": ["white", "warm white", "bright white"],
    },
    {
        "id": "paint_sand",
        "name": "Sandstone Beige",
        "category": "paint",
        "hex": "#d6c3a1",
        "aliases": ["sand", "sandstone", "tan"],
    },
    {
        "id": "paint_sage",
        "name": "Sage Green",
        "category": "paint",
        "hex": "#9bae8c",
        "aliases": ["sage", "sage green", "mint"],
    },
    {
        "id": "paint_terracotta",
        "name": "Terracotta",
        "category": "paint",
        "hex": "#c46a4f",
        "aliases": ["terracotta", "rust", "orange brown"],
    },
    {
        "id": "paint_blue_grey",
        "name": "Blue Grey",
        "category": "paint",
        "hex": "#7d97a6",
        "aliases": ["blue grey", "blue gray", "grey blue"],
    },
    {
        "id": "paint_charcoal",
        "name": "Charcoal",
        "category": "paint",
        "hex": "#3e4348",
        "aliases": ["charcoal", "dark grey", "black"],
    },
    {
        "id": "paint_ivory",
        "name": "Ivory",
        "category": "paint",
        "hex": "#f3ead3",
        "aliases": ["cream", "off-white", "off white"],
    },
    {
        "id": "paint_light_grey",
        "name": "Light Grey",
        "category": "paint",
        "hex": "#cfd3d6",
        "aliases": ["light grey", "light gray", "grey", "silver"],
    },
    {
        "id": "paint_beige",
        "name": "Beige",
        "category": "paint",
        "hex": "#d8c3a5",
        "aliases": ["beige", "taupe"],
    },
    {
        "id": "paint_mustard",
        "name": "Mustard",
        "category": "paint",
        "hex": "#d4a017",
        "aliases": ["mustard", "yellow", "ochre"],
    },
    {
        "id": "paint_brick_red",
        "name": "Brick Red",
        "category": "paint",
        "hex": "#a6402d",
        "aliases": ["brick red", "red"],
    },
    {
        "id": "paint_navy_blue",
        "name": "Navy Blue",
        "category": "paint",
        "hex": "#1f3a5f",
        "aliases": ["navy", "navy blue", "dark blue"],
    },
    {
        "id": "paint_olive_green",
        "name": "Olive Green",
        "category": "paint",
        "hex": "#6b7a3a",
        "aliases": ["olive", "olive green", "green"],
    },
    {
        "id": "paint_peach",
        "name": "Peach",
        "category": "paint",
        "hex": "#f2b48c",
        "aliases": ["peach", "salmon", "apricot"],
    },
    {
        "id": "paint_custom",
        "name": "Custom colour",
        "category": "paint",
        "custom": True,
        "aliases": ["custom colour", "custom color", "colour picker", "any colour"],
    },
)

TEXTURE_MATERIALS = (
    {
        "id": "texture_stone",
        "name": "Stone Cladding",
        "category": "texture",
        "aliases": ["stone", "stone cladding", "stone wall"],
    },
    {
        "id": "texture_tile",
        "name": "Ceramic Tile",
        "category": "texture",
        "aliases": ["tile", "tiles", "ceramic tile", "ceramic tiles"],
    },
    {
        "id": "texture_wood",
        "name": "Wood Panels",
        "category": "texture",
        "aliases": ["wood", "wood panel", "wood panels", "timber"],
    },
    {
        "id": "texture_brick",
        "name": "Brick",
        "category": "texture",
        "aliases": ["brick", "bricks", "brick wall", "brick cladding"],
    },
    {
        "id": "texture_concrete",
        "name": "Concrete",
        "category": "texture",
        "aliases": ["concrete", "cement", "concrete finish"],
    },
    {
        "id": "texture_slate",
        "name": "Dark Slate",
        "category": "texture",
        "aliases": ["dark slate", "slate", "slate stone"],
    },
)

MATERIALS = PAINT_COLOURS + TEXTURE_MATERIALS
_MATERIALS_BY_ID = {material["id"]: material for material in MATERIALS}

# Compatibility rules between materials and region types. The design endpoints,
# the renderer/estimator validation and the design assistant all read this table.
_PAINT_REGION_TYPES = frozenset(t for t in REGION_TYPES if t != "window")
_STONE_TILE_REGION_TYPES = frozenset({"wall", "pillar", "parapet", "balcony", "roof_edge"})
_WOOD_REGION_TYPES = frozenset({"door", "gate", "balcony"})
_BRICK_CONCRETE_SLATE_REGION_TYPES = frozenset({"wall", "pillar", "parapet", "roof_edge"})

MATERIAL_REGION_RULES: dict[str, frozenset[str]] = {
    **{material["id"]: _PAINT_REGION_TYPES for material in MATERIALS if material["category"] == "paint"},
    "texture_stone": _STONE_TILE_REGION_TYPES,
    "texture_tile": _STONE_TILE_REGION_TYPES,
    "texture_wood": _WOOD_REGION_TYPES,
    "texture_brick": _BRICK_CONCRETE_SLATE_REGION_TYPES,
    "texture_concrete": _BRICK_CONCRETE_SLATE_REGION_TYPES,
    "texture_slate": _BRICK_CONCRETE_SLATE_REGION_TYPES,
}


def get_material(material_id: str) -> dict | None:
    return _MATERIALS_BY_ID.get(material_id)


def allowed_region_types(material_id: str) -> frozenset[str]:
    return MATERIAL_REGION_RULES.get(material_id, frozenset())


def material_allowed_on_region(material_id: str, region_type: str) -> bool:
    return region_type in allowed_region_types(material_id)


def normalize_hex_color(value: Any) -> str | None:
    """Return a lower-case #rrggbb string for valid hex colours, else None."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not HEX_COLOR_PATTERN.fullmatch(stripped):
        return None
    return stripped.lower()


def resolve_material_reference(reference: Any) -> dict | None:
    """Resolve a material id, name or alias (case-insensitive) to a catalog entry."""
    if not isinstance(reference, str):
        return None
    key = " ".join(reference.strip().lower().split())
    if not key:
        return None
    for material in MATERIALS:
        if material["id"].lower() == key:
            return material
    for material in MATERIALS:
        if material["name"].lower() == key:
            return material
    for material in MATERIALS:
        if key in (alias.lower() for alias in material.get("aliases", ())):
            return material
    return None


def hex_to_lab(hex_colour: str) -> tuple[float, float, float]:
    value = hex_colour.lstrip("#")
    red, green, blue = (int(value[index : index + 2], 16) / 255.0 for index in (0, 2, 4))
    pixel = np.array([[[blue, green, red]]], dtype=np.float32)
    lightness, a, b = cv2.cvtColor(pixel, cv2.COLOR_BGR2LAB)[0, 0]
    return float(lightness), float(a), float(b)


def _periodic_noise(
    rng: np.random.Generator, size: int, sigma_x: float, sigma_y: float | None = None
) -> np.ndarray:
    if sigma_y is None:
        sigma_y = sigma_x
    noise = rng.standard_normal((size, size)).astype(np.float32)
    tiled = np.tile(noise, (3, 3))
    blurred = cv2.GaussianBlur(tiled, (0, 0), sigmaX=sigma_x, sigmaY=sigma_y)
    return blurred[size : 2 * size, size : 2 * size]


def _fill_rect_wrapped(canvas: np.ndarray, x: int, y: int, width: int, height: int, colour) -> None:
    size = canvas.shape[1]
    fill = tuple(float(channel) for channel in colour)
    for shift in (-size, 0, size):
        x0 = x + shift
        if x0 + width <= 0 or x0 >= size:
            continue
        cv2.rectangle(canvas, (x0, y), (x0 + width - 1, y + height - 1), fill, thickness=-1)


def _generate_stone() -> np.ndarray:
    rng = np.random.default_rng(1201)
    size = TEXTURE_SIZE
    rows, cols = 4, 4
    row_height = size // rows
    col_width = size // cols

    canvas = np.empty((size, size, 3), dtype=np.float32)
    canvas[:] = (66.0, 70.0, 76.0)

    for row in range(rows):
        offset = col_width // 2 if row % 2 else 0
        for col in range(cols):
            x = (col * col_width + offset) % size
            y = row * row_height
            tone = float(rng.integers(-16, 17))
            warmth = float(rng.integers(-4, 5))
            base = (150.0 + tone - warmth, 156.0 + tone, 160.0 + tone + warmth)
            _fill_rect_wrapped(canvas, x + 3, y + 3, col_width - 6, row_height - 6, base)
            highlight = tuple(min(255.0, channel + 18.0) for channel in base)
            shadow = tuple(max(0.0, channel - 18.0) for channel in base)
            _fill_rect_wrapped(canvas, x + 3, y + 3, col_width - 6, 2, highlight)
            _fill_rect_wrapped(canvas, x + 3, y + row_height - 5, col_width - 6, 2, shadow)

    grain = _periodic_noise(rng, size, 1.6)
    grain = np.clip(grain / (grain.std() + 1e-6), -2.5, 2.5)
    canvas += grain[..., None] * 6.0

    mottling = _periodic_noise(rng, size, 10.0)
    mottling = mottling / (np.abs(mottling).max() + 1e-6)
    canvas += mottling[..., None] * np.array([5.0, 4.0, 3.0], dtype=np.float32)

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


def _generate_tile() -> np.ndarray:
    rng = np.random.default_rng(1202)
    size = TEXTURE_SIZE
    cols, rows = 8, 8
    tile_width = size // cols
    tile_height = size // rows

    canvas = np.empty((size, size, 3), dtype=np.float32)
    canvas[:] = (176.0, 182.0, 188.0)

    for row in range(rows):
        for col in range(cols):
            x = col * tile_width
            y = row * tile_height
            tone = float(rng.integers(-12, 13))
            warmth = float(rng.integers(-5, 6))
            base = (78.0 + tone - warmth, 108.0 + tone, 164.0 + tone + warmth)
            cv2.rectangle(
                canvas,
                (x + 2, y + 2),
                (x + tile_width - 3, y + tile_height - 3),
                base,
                thickness=-1,
            )
            highlight = tuple(min(255.0, channel + 20.0) for channel in base)
            shadow = tuple(max(0.0, channel - 16.0) for channel in base)
            cv2.rectangle(canvas, (x + 2, y + 2), (x + tile_width - 3, y + 3), highlight, -1)
            cv2.rectangle(
                canvas,
                (x + 2, y + tile_height - 4),
                (x + tile_width - 3, y + tile_height - 3),
                shadow,
                -1,
            )

    grain = _periodic_noise(rng, size, 0.9)
    grain = np.clip(grain / (grain.std() + 1e-6), -2.5, 2.5)
    canvas += grain[..., None] * 3.0

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


def _generate_wood() -> np.ndarray:
    rng = np.random.default_rng(1203)
    size = TEXTURE_SIZE
    planks = 4
    plank_width = size // planks

    xs = np.arange(size, dtype=np.float32)
    plank_index = (xs // plank_width).astype(np.int32)
    plank_tone = rng.uniform(0.88, 1.12, planks).astype(np.float32)[plank_index]

    grain = _periodic_noise(rng, size, 1.2, 14.0)
    grain = grain / (grain.std() + 1e-6)
    wave = _periodic_noise(rng, size, 6.0, 22.0)
    wave = wave / (wave.std() + 1e-6)

    stripes = np.sin(
        xs[None, :] / size * 2.0 * np.pi * 14.0 + wave * 1.4 + grain * 0.3
    )
    shade = 0.82 + 0.20 * stripes + 0.08 * np.clip(grain, -2.0, 2.0)

    base_bgr = np.array([62.0, 104.0, 150.0], dtype=np.float32)
    canvas = base_bgr[None, None, :] * (shade * plank_tone[None, :])[..., None]

    position_in_plank = xs % plank_width
    dark_edge = position_in_plank < 1.0
    light_edge = (position_in_plank >= 1.0) & (position_in_plank < 2.0)
    canvas[:, dark_edge, :] = canvas[:, dark_edge, :] * 0.45
    canvas[:, light_edge, :] = canvas[:, light_edge, :] * 1.12

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


def _generate_brick() -> np.ndarray:
    rng = np.random.default_rng(1204)
    size = TEXTURE_SIZE
    rows, cols = 8, 4
    row_height = size // rows
    brick_width = size // cols

    canvas = np.empty((size, size, 3), dtype=np.float32)
    canvas[:] = (168.0, 170.0, 172.0)

    for row in range(rows):
        offset = brick_width // 2 if row % 2 else 0
        for col in range(cols):
            x = (col * brick_width + offset) % size
            y = row * row_height
            tone = float(rng.integers(-16, 17))
            warmth = float(rng.integers(-6, 7))
            base = (64.0 + tone - warmth, 86.0 + tone, 150.0 + tone + warmth)
            _fill_rect_wrapped(canvas, x + 2, y + 2, brick_width - 4, row_height - 4, base)
            highlight = tuple(min(255.0, channel + 14.0) for channel in base)
            shadow = tuple(max(0.0, channel - 16.0) for channel in base)
            _fill_rect_wrapped(canvas, x + 2, y + 2, brick_width - 4, 2, highlight)
            _fill_rect_wrapped(
                canvas, x + 2, y + row_height - 4, brick_width - 4, 2, shadow
            )

    grain = _periodic_noise(rng, size, 1.4)
    grain = np.clip(grain / (grain.std() + 1e-6), -2.5, 2.5)
    canvas += grain[..., None] * 5.0

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


def _generate_concrete() -> np.ndarray:
    rng = np.random.default_rng(1205)
    size = TEXTURE_SIZE
    canvas = np.empty((size, size, 3), dtype=np.float32)
    canvas[..., 0] = 168.0
    canvas[..., 1] = 169.0
    canvas[..., 2] = 166.0

    mottling = _periodic_noise(rng, size, 22.0)
    mottling = mottling / (np.abs(mottling).max() + 1e-6)
    canvas += mottling[..., None] * 10.0

    patches = _periodic_noise(rng, size, 7.0)
    patches = np.clip(patches / (patches.std() + 1e-6), -2.0, 2.0)
    canvas += patches[..., None] * 5.0

    speckle = _periodic_noise(rng, size, 0.7)
    speckle = np.clip(speckle / (speckle.std() + 1e-6), -2.5, 2.5)
    canvas += speckle[..., None] * 3.0

    # Subtle formwork seams every 128 px (wrap seamlessly: rows 0 and 128).
    canvas[0:2, :, :] *= 0.88
    canvas[128:130, :, :] *= 0.88
    canvas[2:3, :, :] *= 1.06
    canvas[130:131, :, :] *= 1.06

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


def _generate_slate() -> np.ndarray:
    rng = np.random.default_rng(1206)
    size = TEXTURE_SIZE
    rows = 4
    row_height = size // rows

    canvas = np.empty((size, size, 3), dtype=np.float32)
    canvas[:] = (30.0, 29.0, 28.0)

    for row in range(rows):
        y = row * row_height
        tile_count = int(rng.integers(3, 5))
        cuts = sorted(
            int(round(value)) for value in rng.uniform(0, size, tile_count - 1)
        )
        edges = [0, *cuts, size]
        row_shift = int(rng.integers(0, size))
        for start, end in zip(edges[:-1], edges[1:]):
            width = end - start
            if width < 16:
                continue
            x = (start + row_shift) % size
            tone = float(rng.integers(-10, 11))
            base = (66.0 + tone - 3.0, 58.0 + tone, 54.0 + tone + 4.0)
            _fill_rect_wrapped(canvas, x + 2, y + 2, width - 4, row_height - 4, base)
            highlight = tuple(min(255.0, channel + 12.0) for channel in base)
            shadow = tuple(max(0.0, channel - 14.0) for channel in base)
            _fill_rect_wrapped(canvas, x + 2, y + 2, width - 4, 2, highlight)
            _fill_rect_wrapped(
                canvas, x + 2, y + row_height - 4, width - 4, 2, shadow
            )

    grain = _periodic_noise(rng, size, 1.8, 1.2)
    grain = np.clip(grain / (grain.std() + 1e-6), -2.5, 2.5)
    canvas += grain[..., None] * 4.0

    return np.clip(canvas, 0.0, 255.0).astype(np.uint8)


TEXTURE_GENERATORS = {
    "texture_stone": _generate_stone,
    "texture_tile": _generate_tile,
    "texture_wood": _generate_wood,
    "texture_brick": _generate_brick,
    "texture_concrete": _generate_concrete,
    "texture_slate": _generate_slate,
}


def texture_path(textures_dir: Path, material_id: str) -> Path:
    return Path(textures_dir) / f"{material_id}.png"


def generate_textures(directory: Path) -> dict[str, Path]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for material_id, generator in TEXTURE_GENERATORS.items():
        path = directory / f"{material_id}.png"
        if not cv2.imwrite(str(path), generator()):
            raise OSError(f"Could not write texture file: {path}")
        paths[material_id] = path
    return paths


def ensure_textures(directory: Path) -> None:
    directory = Path(directory)
    if all(
        (directory / f"{material_id}.png").is_file()
        for material_id in TEXTURE_GENERATORS
    ):
        return
    generate_textures(directory)
