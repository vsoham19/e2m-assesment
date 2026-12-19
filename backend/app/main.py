import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Body, Depends, FastAPI, File, Header, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, StrictInt

from . import assistant
from . import designs as design_utils
from . import detection, rate_limit, store, vision
from .cleanup import DEFAULT_PAINT_CLEANUP
from .config import (
    MAX_UPLOAD_BYTES,
    ORIGINALS_DIR,
    RATES_PATH,
    RENDERS_DIR,
    STORAGE_DIR,
    TEXTURES_DIR,
    USAGE_PATH,
    get_allowed_origins,
)
from .estimate import EstimationError, estimate_design
from .images import UploadError, UploadRejected, process_upload
from .materials import (
    MATERIALS,
    TEXTURE_GENERATORS,
    allowed_region_types,
    ensure_textures,
    texture_path,
)
from .rates import (
    RatesError,
    load_rates,
    normalize_rates,
    save_rates,
)
from .regions import RegionError, RegionIn, RegionPointIn, validate_region
from .render import (
    DesignError,
    normalized_design_assignments,
    paint_colors_for,
    render_input_hash,
    render_photo as render_photo_file,
    validate_assignments,
)
from .report import build_report_data, build_report_pdf
from .scale import ScaleError, ScaleIn, metres_per_pixel


class AssignmentIn(BaseModel):
    region_id: str
    material_id: str
    color: str | None = None


def _assignment_dicts(items: list[AssignmentIn]) -> list[dict]:
    assignments = []
    for item in items:
        entry = {"region_id": item.region_id, "material_id": item.material_id}
        if item.color is not None:
            entry["color"] = item.color
        assignments.append(entry)
    return assignments


class DesignCreateIn(BaseModel):
    name: str | None = None
    copy_from_design_id: str | None = None


class DesignUpdateIn(BaseModel):
    name: str | None = None
    assignments: list[AssignmentIn] | None = None
    paint_cleanup: StrictInt | None = None


class RegionUpdateIn(BaseModel):
    points: list[RegionPointIn]


class AssistantRequestIn(BaseModel):
    text: str


@asynccontextmanager
async def lifespan(_: FastAPI):
    ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    ensure_textures(TEXTURES_DIR)
    yield


LOCALHOST_ORIGIN_REGEX = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"
CORS_ALLOW_HEADERS = ["X-User-Id", "Content-Type", "Accept", "Authorization"]
CORS_EXPOSE_HEADERS = ["Retry-After"]


class EnvCORSMiddleware(CORSMiddleware):
    """Use ALLOWED_ORIGINS when set, otherwise allow localhost dev origins."""

    def is_allowed_origin(self, origin: str) -> bool:
        origins = get_allowed_origins()
        if origins:
            return origin in origins
        return super().is_allowed_origin(origin)


app = FastAPI(title="House Renovation Prototype API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    EnvCORSMiddleware,
    allow_origin_regex=LOCALHOST_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=CORS_ALLOW_HEADERS,
    expose_headers=CORS_EXPOSE_HEADERS,
)


def _public_render(photo: dict, design: dict) -> dict | None:
    render = design.get("render")
    if not render:
        return None
    current_hash = render_input_hash(
        photo.get("regions", []),
        design.get("assignments", []),
        design.get("paint_cleanup", DEFAULT_PAINT_CLEANUP),
    )
    return {
        "updated_at": render.get("updated_at"),
        "duration_ms": render.get("duration_ms"),
        "input_hash": render.get("input_hash"),
        "stale": render.get("input_hash") != current_hash,
    }


def _public_design(photo: dict, design: dict) -> dict:
    return {
        "id": design["id"],
        "name": design["name"],
        "assignments": [dict(item) for item in design.get("assignments", [])],
        "paint_cleanup": design.get("paint_cleanup", DEFAULT_PAINT_CLEANUP),
        "render": _public_render(photo, design),
        "created_at": design.get("created_at"),
    }


MAX_USER_ID_LENGTH = 128


def get_owner_id(x_user_id: str | None = Header(default=None, alias="X-User-Id")) -> str | None:
    """Anonymous browser id; missing/blank means the legacy unowned owner."""
    if x_user_id is None:
        return None
    cleaned = x_user_id.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_USER_ID_LENGTH:
        raise HTTPException(status_code=400, detail="User id is too long.")
    return cleaned


def _require_photo(photo_id: str, owner_id: str | None) -> dict:
    photo = store.get_photo(photo_id, owner_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return photo


def _public(photo: dict) -> dict:
    excluded = {"storage_path", "designs", "design", "render", "owner_id"}
    data = {key: value for key, value in photo.items() if key not in excluded}
    data["image_url"] = f"/api/photos/{photo['id']}/image"
    data.setdefault("scale", None)
    data.setdefault("quality", None)
    designs_list = photo.get("designs", [])
    data["render"] = _public_render(photo, designs_list[0]) if designs_list else None
    return data


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/photos")
def list_photos(owner_id: str | None = Depends(get_owner_id)) -> list[dict]:
    return [_public(photo) for photo in store.list_photos(owner_id)]


@app.post("/api/photos", status_code=201)
async def upload_photo(
    file: UploadFile = File(...),
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        photo = process_upload(data, file.content_type, file.filename)
    except UploadRejected as exc:
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), "quality": exc.quality},
        )
    except UploadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    photo["owner_id"] = owner_id
    stored = store.add_photo(photo)
    return _public(stored)


@app.get("/api/photos/{photo_id}")
def get_photo(photo_id: str, owner_id: str | None = Depends(get_owner_id)) -> dict:
    return _public(_require_photo(photo_id, owner_id))


@app.put("/api/photos/{photo_id}/scale")
def save_scale(
    photo_id: str,
    payload: ScaleIn,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    _require_photo(photo_id, owner_id)
    try:
        rate = metres_per_pixel(
            (payload.top.x, payload.top.y),
            (payload.bottom.x, payload.bottom.y),
            payload.height_m,
        )
    except ScaleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    scale = {
        "top": {"x": payload.top.x, "y": payload.top.y},
        "bottom": {"x": payload.bottom.x, "y": payload.bottom.y},
        "height_m": payload.height_m,
        "metres_per_pixel": rate,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    photo = store.update_photo(photo_id, {"scale": scale}, owner_id=owner_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return _public(photo)


@app.get("/api/photos/{photo_id}/regions")
def get_regions(photo_id: str, owner_id: str | None = Depends(get_owner_id)) -> list[dict]:
    regions = store.list_regions(photo_id, owner_id)
    if regions is None:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return regions


@app.post("/api/photos/{photo_id}/regions", status_code=201)
def create_region(
    photo_id: str,
    payload: RegionIn,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    try:
        validate_region(
            payload.type,
            [(point.x, point.y) for point in payload.points],
            photo["width"],
            photo["height"],
        )
    except RegionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    region = {
        "id": uuid.uuid4().hex,
        "type": payload.type,
        "points": [{"x": point.x, "y": point.y} for point in payload.points],
    }
    created = store.add_region(photo_id, region, owner_id=owner_id)
    if created is None:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return created


@app.delete("/api/photos/{photo_id}/regions/{region_id}", status_code=204, response_class=Response)
def delete_region(
    photo_id: str,
    region_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> Response:
    deleted = store.delete_region(photo_id, region_id, owner_id=owner_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Photo not found.")
    if not deleted:
        raise HTTPException(status_code=404, detail="Region not found.")
    return Response(status_code=204)


@app.patch("/api/photos/{photo_id}/regions/{region_id}")
def update_region(
    photo_id: str,
    region_id: str,
    payload: RegionUpdateIn,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    def mutate(photo: dict) -> dict:
        regions = photo.get("regions", [])
        target = next(
            (region for region in regions if region.get("id") == region_id), None
        )
        if target is None:
            raise HTTPException(status_code=404, detail="Region not found.")
        try:
            validate_region(
                target["type"],
                [(point.x, point.y) for point in payload.points],
                photo["width"],
                photo["height"],
            )
        except RegionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        target["points"] = [{"x": point.x, "y": point.y} for point in payload.points]
        return target

    found, updated = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return dict(updated)


@app.post("/api/photos/{photo_id}/detect-regions")
def detect_photo_regions(
    photo_id: str, owner_id: str | None = Depends(get_owner_id)
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    settings = vision.resolve_vision_settings()
    if not settings.configured:
        raise HTTPException(
            status_code=503,
            detail=(
                "Region detection is not configured. Set VISION_MODEL, LLM_BASE_URL "
                "and LLM_API_KEY in backend/.env."
            ),
        )
    original_path = STORAGE_DIR / photo["storage_path"]
    if not original_path.is_file():
        raise HTTPException(status_code=404, detail="Image file not found.")

    cap = vision.daily_cap()
    allowed, _used = rate_limit.check_daily(USAGE_PATH, "detect_regions", cap)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Daily region detection limit reached ({cap} per day). "
                "Try again tomorrow."
            ),
        )

    try:
        prepared = vision.prepare_vision_image(original_path.read_bytes())
        prompt = detection.get_prompt()
        content = vision.call_vision_model(settings, prompt, prepared.jpeg_bytes)
    except vision.VisionRateLimitError as exc:
        rate_limit_headers = (
            {"Retry-After": exc.retry_after} if exc.retry_after else None
        )
        raise HTTPException(
            status_code=429,
            detail="Detection is rate limited, wait about a minute and try again.",
            headers=rate_limit_headers,
        ) from exc
    except vision.VisionTimeoutError as exc:
        raise HTTPException(
            status_code=504, detail="Region detection timed out. Please try again."
        ) from exc
    except vision.VisionHTTPError as exc:
        detail = f"Region detection service returned an error (HTTP {exc.status})"
        if exc.provider_message:
            detail += f": {exc.provider_message}"
        else:
            detail += "."
        raise HTTPException(status_code=502, detail=detail) from exc
    except vision.VisionError as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not reach the region detection service. Please try again.",
        ) from exc

    try:
        proposals, warnings = detection.detect_regions_from_content(
            content,
            photo["width"],
            photo["height"],
            padded_size=prepared.size,
            scale=prepared.scale,
        )
    except detection.DetectionParseError as exc:
        if getattr(content, "finish_reason", None) == "length":
            detail = (
                "Region detection returned an invalid response (the reply was cut "
                "off). Please try again."
            )
        else:
            detail = "Region detection returned an invalid response. Please try again."
        raise HTTPException(status_code=502, detail=detail) from exc

    # Only usable provider replies count against the daily cap.
    rate_limit.record_daily(USAGE_PATH, "detect_regions")
    return {"proposals": proposals, "warnings": warnings}


@app.post("/api/photos/{photo_id}/assistant")
def design_assistant(
    photo_id: str,
    payload: AssistantRequestIn,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    try:
        text = assistant.validate_user_text(payload.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    settings = vision.resolve_assistant_settings()
    if not settings.configured:
        raise HTTPException(
            status_code=503,
            detail=(
                "Design assistant is not configured. Set LLM_MODEL, LLM_BASE_URL "
                "and LLM_API_KEY in backend/.env."
            ),
        )
    cap = vision.assistant_daily_cap()
    allowed, _used = rate_limit.check_daily(USAGE_PATH, "design_assistant", cap)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Daily design assistant limit reached ({cap} per day). "
                "Try again tomorrow."
            ),
        )

    regions = photo.get("regions", [])
    prompt = assistant.get_prompt()
    user_message = assistant.build_user_message(
        text, regions, photo["width"], photo["height"]
    )
    try:
        content = vision.call_text_model(settings, prompt, user_message)
    except vision.VisionRateLimitError as exc:
        rate_limit_headers = (
            {"Retry-After": exc.retry_after} if exc.retry_after else None
        )
        raise HTTPException(
            status_code=429,
            detail=(
                "Design assistant is rate limited, wait about a minute and try again."
            ),
            headers=rate_limit_headers,
        ) from exc
    except vision.VisionNotConfiguredError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Design assistant is not configured. Set LLM_MODEL, LLM_BASE_URL "
                "and LLM_API_KEY in backend/.env."
            ),
        ) from exc
    except vision.VisionTimeoutError as exc:
        raise HTTPException(
            status_code=504, detail="Design assistant timed out. Please try again."
        ) from exc
    except vision.VisionHTTPError as exc:
        detail = f"Design assistant service returned an error (HTTP {exc.status})"
        if exc.provider_message:
            detail += f": {exc.provider_message}"
        else:
            detail += "."
        raise HTTPException(status_code=502, detail=detail) from exc
    except vision.VisionError as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not reach the design assistant service. Please try again.",
        ) from exc

    try:
        result = assistant.parse_and_validate_assistant_reply(content, regions)
    except assistant.AssistantParseError as exc:
        if getattr(content, "finish_reason", None) == "length":
            detail = (
                "Design assistant returned an invalid response (the reply was cut "
                "off). Please try again."
            )
        else:
            detail = "Design assistant returned an invalid response. Please try again."
        raise HTTPException(status_code=502, detail=detail) from exc

    rate_limit.record_daily(USAGE_PATH, "design_assistant")
    return result


@app.get("/api/materials")
def list_materials() -> list[dict]:
    return [
        {
            **material,
            "allowed_region_types": sorted(allowed_region_types(material["id"])),
        }
        for material in MATERIALS
    ]


@app.get("/api/materials/{material_id}/texture")
def get_material_texture(material_id: str) -> FileResponse:
    if material_id not in TEXTURE_GENERATORS:
        raise HTTPException(status_code=404, detail="Texture material not found.")
    ensure_textures(TEXTURES_DIR)
    path = texture_path(TEXTURES_DIR, material_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Texture file not found.")
    return FileResponse(path, media_type="image/png")


# ---------------------------------------------------------------------------
# Designs (canonical per-design endpoints)
# ---------------------------------------------------------------------------


@app.get("/api/photos/{photo_id}/designs")
def list_designs(
    photo_id: str, owner_id: str | None = Depends(get_owner_id)
) -> list[dict]:
    photo = _require_photo(photo_id, owner_id)
    return [_public_design(photo, design) for design in photo.get("designs", [])]


@app.get("/api/photos/{photo_id}/designs/{design_id}")
def get_design(
    photo_id: str,
    design_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    return _public_design(photo, design)


@app.post("/api/photos/{photo_id}/designs", status_code=201)
def create_design(
    photo_id: str,
    payload: DesignCreateIn | None = Body(default=None),
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    payload = payload or DesignCreateIn()

    def mutate(photo: dict) -> dict:
        current = photo.get("designs", [])
        if len(current) >= design_utils.MAX_DESIGNS:
            raise HTTPException(
                status_code=400,
                detail=f"A photo can have at most {design_utils.MAX_DESIGNS} designs.",
            )
        source = None
        if payload.copy_from_design_id:
            source = design_utils.find_design(photo, payload.copy_from_design_id)
            if source is None:
                raise HTTPException(status_code=404, detail="Design not found.")
        if payload.name is not None:
            try:
                name = design_utils.validate_design_name(payload.name, current)
            except design_utils.DesignNameError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            name = design_utils.default_design_name(current)
        design = design_utils.new_design(
            name,
            assignments=source["assignments"] if source else None,
            paint_cleanup=(
                source.get("paint_cleanup", DEFAULT_PAINT_CLEANUP)
                if source
                else DEFAULT_PAINT_CLEANUP
            ),
            owner_id=photo.get("owner_id"),
        )
        photo.setdefault("designs", []).append(design)
        return design

    found, created = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, created["id"])
    return _public_design(photo, design)


@app.patch("/api/photos/{photo_id}/designs/{design_id}")
def update_design(
    photo_id: str,
    design_id: str,
    payload: DesignUpdateIn,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    def mutate(photo: dict) -> None:
        design = design_utils.find_design(photo, design_id)
        if design is None:
            raise HTTPException(status_code=404, detail="Design not found.")
        if payload.name is not None:
            try:
                design["name"] = design_utils.validate_design_name(
                    payload.name, photo.get("designs", []), ignore_design_id=design_id
                )
            except design_utils.DesignNameError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if payload.assignments is not None:
            assignments = _assignment_dicts(payload.assignments)
            try:
                validate_assignments(assignments, photo.get("regions", []))
                normalized = normalized_design_assignments(assignments)
            except DesignError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            design["assignments"] = normalized
        if payload.paint_cleanup is not None:
            try:
                design["paint_cleanup"] = design_utils.validate_paint_cleanup(
                    payload.paint_cleanup
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    found, _ = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    return _public_design(photo, design)


@app.delete(
    "/api/photos/{photo_id}/designs/{design_id}",
    status_code=204,
    response_class=Response,
)
def delete_design(
    photo_id: str,
    design_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> Response:
    render_files: list = []

    def mutate(photo: dict) -> None:
        current = photo.get("designs", [])
        design = design_utils.find_design(photo, design_id)
        if design is None:
            raise HTTPException(status_code=404, detail="Design not found.")
        if len(current) <= 1:
            raise HTTPException(status_code=400, detail="At least one design is required.")
        photo["designs"] = [item for item in current if item.get("id") != design_id]
        if design.get("render"):
            render_files.append(design_utils.render_file_path(STORAGE_DIR, photo_id, design))

    found, _ = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    renders_root = RENDERS_DIR.resolve()
    for path in render_files:
        try:
            resolved = path.resolve()
            if (resolved == renders_root or renders_root in resolved.parents) and resolved.is_file():
                resolved.unlink()
        except OSError:
            pass
    return Response(status_code=204)


# Legacy single-design endpoints, mapped to the first design.


def _legacy_design(photo: dict) -> dict:
    designs_list = photo.get("designs", [])
    if not designs_list:
        raise HTTPException(status_code=404, detail="Design not found.")
    return designs_list[0]


@app.get("/api/photos/{photo_id}/design")
def get_legacy_design_assignments(
    photo_id: str, owner_id: str | None = Depends(get_owner_id)
) -> list[dict]:
    photo = _require_photo(photo_id, owner_id)
    return [dict(item) for item in _legacy_design(photo).get("assignments", [])]


@app.put("/api/photos/{photo_id}/design")
def save_legacy_design(
    photo_id: str,
    payload: list[AssignmentIn],
    owner_id: str | None = Depends(get_owner_id),
) -> list[dict]:
    assignments = _assignment_dicts(payload)

    def mutate(photo: dict) -> list[dict]:
        try:
            validate_assignments(assignments, photo.get("regions", []))
            normalized = normalized_design_assignments(assignments)
        except DesignError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _legacy_design(photo)["assignments"] = normalized
        return normalized

    found, saved = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return [dict(item) for item in saved]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _run_render(
    photo_id: str,
    design_id: str,
    payload: list[AssignmentIn] | None,
    owner_id: str | None,
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    regions = photo.get("regions", [])
    if payload is None:
        assignments = [dict(item) for item in design.get("assignments", [])]
    else:
        assignments = _assignment_dicts(payload)
    try:
        resolved = validate_assignments(assignments, regions)
        normalized_assignments = normalized_design_assignments(assignments)
        paint_colors = paint_colors_for(normalized_assignments, resolved)
    except DesignError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    original_path = STORAGE_DIR / photo["storage_path"]
    if not original_path.is_file():
        raise HTTPException(status_code=404, detail="Image file not found.")
    relative_file = design_utils.render_relative_path(photo_id, design_id)
    output_path = STORAGE_DIR / relative_file
    paint_cleanup = design.get("paint_cleanup", DEFAULT_PAINT_CLEANUP)
    try:
        duration_ms = render_photo_file(
            original_path,
            output_path,
            regions,
            resolved,
            TEXTURES_DIR,
            paint_cleanup=paint_cleanup,
            paint_colors=paint_colors,
        )
    except DesignError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    render_info = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round(duration_ms, 1),
        "input_hash": render_input_hash(regions, normalized_assignments, paint_cleanup),
        "file": relative_file,
    }

    def mutate(current_photo: dict) -> None:
        current = design_utils.find_design(current_photo, design_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Design not found.")
        current["render"] = render_info

    found, _ = store.modify_photo(photo_id, mutate, owner_id=owner_id)
    if not found:
        raise HTTPException(status_code=404, detail="Photo not found.")
    photo = _require_photo(photo_id, owner_id)
    updated_design = design_utils.find_design(photo, design_id)
    if updated_design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    return _public_design(photo, updated_design)


def _render_file_response(path) -> FileResponse:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No rendered image yet.")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.post("/api/photos/{photo_id}/designs/{design_id}/render")
def render_design(
    photo_id: str,
    design_id: str,
    payload: list[AssignmentIn] | None = Body(default=None),
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    return _run_render(photo_id, design_id, payload, owner_id)


@app.get("/api/photos/{photo_id}/designs/{design_id}/render")
def get_design_rendered_image(
    photo_id: str,
    design_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> FileResponse:
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    if not design.get("render"):
        raise HTTPException(status_code=404, detail="No rendered image yet.")
    return _render_file_response(
        design_utils.render_file_path(STORAGE_DIR, photo_id, design)
    )


@app.post("/api/photos/{photo_id}/render")
def render_photo(
    photo_id: str,
    payload: list[AssignmentIn] | None = Body(default=None),
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    design = _legacy_design(photo)
    _run_render(photo_id, design["id"], payload, owner_id)
    updated = _require_photo(photo_id, owner_id)
    return _public(updated)


@app.get("/api/photos/{photo_id}/render")
def get_rendered_image(
    photo_id: str, owner_id: str | None = Depends(get_owner_id)
) -> FileResponse:
    photo = _require_photo(photo_id, owner_id)
    design = _legacy_design(photo)
    if not design.get("render"):
        raise HTTPException(status_code=404, detail="No rendered image yet.")
    return _render_file_response(
        design_utils.render_file_path(STORAGE_DIR, photo_id, design)
    )


# ---------------------------------------------------------------------------
# Rates
# ---------------------------------------------------------------------------


@app.get("/api/rates")
def get_rates() -> dict:
    return load_rates(RATES_PATH)


@app.put("/api/rates")
def update_rates(payload: Any = Body(...)) -> dict:
    try:
        normalized = normalize_rates(payload)
    except RatesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    current = load_rates(RATES_PATH)
    version = current.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        version = 0
    updated = {
        "version": version + 1,
        "currency": normalized["currency"],
        "label": normalized["label"],
        "materials": normalized["materials"],
    }
    save_rates(RATES_PATH, updated)
    return updated


# ---------------------------------------------------------------------------
# Estimates
# ---------------------------------------------------------------------------


def _estimate_for_design(photo: dict, design: dict) -> dict:
    scale = photo.get("scale")
    if not scale or not scale.get("metres_per_pixel"):
        raise HTTPException(
            status_code=400, detail="Scale is not set. Set the scale first."
        )
    regions = photo.get("regions", [])
    assignments = [dict(item) for item in design.get("assignments", [])]
    try:
        resolved = validate_assignments(assignments, regions)
    except DesignError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rates = load_rates(RATES_PATH)
    try:
        result = estimate_design(
            (photo["height"], photo["width"]),
            regions,
            resolved,
            scale["metres_per_pixel"],
            rates,
        )
    except EstimationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "photo_id": photo["id"],
        "design_id": design["id"],
        "design_name": design["name"],
        "currency": rates["currency"],
        "rates_version": rates["version"],
        "rates_label": rates.get("label", ""),
        "metres_per_pixel": scale["metres_per_pixel"],
        **result,
    }


@app.get("/api/photos/{photo_id}/designs/{design_id}/estimate")
def get_design_estimate(
    photo_id: str,
    design_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> dict:
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    return _estimate_for_design(photo, design)


@app.get("/api/photos/{photo_id}/estimate")
def get_estimate(photo_id: str, owner_id: str | None = Depends(get_owner_id)) -> dict:
    photo = _require_photo(photo_id, owner_id)
    return _estimate_for_design(photo, _legacy_design(photo))


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def _build_report(
    photo_id: str, design_id: str, owner_id: str | None
) -> tuple[bytes, str]:
    photo = _require_photo(photo_id, owner_id)
    design = design_utils.find_design(photo, design_id)
    if design is None:
        raise HTTPException(status_code=404, detail="Design not found.")
    regions = photo.get("regions", [])
    render_info = design.get("render")
    render_path = design_utils.render_file_path(STORAGE_DIR, photo_id, design)
    if not render_info or not render_path.is_file():
        raise HTTPException(status_code=400, detail="Render the design first.")
    scale = photo.get("scale")
    if not scale or not scale.get("metres_per_pixel"):
        raise HTTPException(
            status_code=400, detail="Scale is not set. Set the scale first."
        )
    assignments = [dict(item) for item in design.get("assignments", [])]
    if render_info.get("input_hash") != render_input_hash(
        regions, assignments, design.get("paint_cleanup", DEFAULT_PAINT_CLEANUP)
    ):
        raise HTTPException(
            status_code=409, detail="Render again before downloading the report."
        )
    try:
        resolved = validate_assignments(assignments, regions)
    except DesignError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    original_path = STORAGE_DIR / photo["storage_path"]
    if not original_path.is_file():
        raise HTTPException(status_code=404, detail="Image file not found.")
    rates = load_rates(RATES_PATH)
    try:
        estimate = estimate_design(
            (photo["height"], photo["width"]),
            regions,
            resolved,
            scale["metres_per_pixel"],
            rates,
        )
    except EstimationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    data = build_report_data(
        photo=photo,
        design=design,
        rates=rates,
        estimate=estimate,
        before_image_path=original_path,
        after_image_path=render_path,
        generated_at=datetime.now(timezone.utc),
    )
    pdf = build_report_pdf(data)
    filename = f"renovation-report-{photo_id[:8]}-{design_id[:8]}.pdf"
    return pdf, filename


def _report_response(
    photo_id: str, design_id: str, owner_id: str | None
) -> Response:
    pdf, filename = _build_report(photo_id, design_id, owner_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/photos/{photo_id}/designs/{design_id}/report")
def get_design_report(
    photo_id: str,
    design_id: str,
    owner_id: str | None = Depends(get_owner_id),
) -> Response:
    return _report_response(photo_id, design_id, owner_id)


@app.get("/api/photos/{photo_id}/report")
def get_report(photo_id: str, owner_id: str | None = Depends(get_owner_id)) -> Response:
    photo = _require_photo(photo_id, owner_id)
    return _report_response(photo_id, _legacy_design(photo)["id"], owner_id)


@app.get("/api/photos/{photo_id}/image")
def get_photo_image(
    photo_id: str, owner_id: str | None = Depends(get_owner_id)
) -> FileResponse:
    photo = _require_photo(photo_id, owner_id)
    path = STORAGE_DIR / photo["storage_path"]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image file not found.")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )
