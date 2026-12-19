import io
import uuid
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import (
    ALLOWED_CONTENT_TYPES,
    MAX_PIXELS,
    MAX_SIDE,
    MAX_UPLOAD_BYTES,
    ORIGINALS_DIR,
)
from .quality import STATUS_REJECT, assess_image

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class UploadError(ValueError):
    pass


class UploadRejected(UploadError):
    def __init__(self, quality: dict):
        self.quality = quality
        messages = quality.get("messages") or ["The photo was rejected."]
        super().__init__(messages[0])


def process_upload(data: bytes, content_type: str | None, filename: str | None) -> dict:
    if not data:
        raise UploadError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(
            f"File is too large. Maximum size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        raise UploadError("Unsupported file type. Use JPEG, PNG or WebP.")

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as source:
            image_format = (source.format or "").upper()
            if image_format not in ALLOWED_FORMATS:
                raise UploadError("Unsupported image format. Use JPEG, PNG or WebP.")
            if source.width * source.height > MAX_PIXELS:
                raise UploadError("Image resolution is too large.")
            image = ImageOps.exif_transpose(source)
            image = image.convert("RGB")
            if max(image.size) > MAX_SIDE:
                image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)

            quality = assess_image(np.asarray(image))
            if quality["status"] == STATUS_REJECT:
                raise UploadRejected(quality)

            photo_id = uuid.uuid4().hex
            ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
            destination = ORIGINALS_DIR / f"{photo_id}.jpg"
            image.save(destination, "JPEG", quality=92, optimize=True)
            width, height = image.size
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise UploadError("Could not read that image. Use JPEG, PNG or WebP.") from exc

    return {
        "id": photo_id,
        "filename": filename or f"{photo_id}.jpg",
        "width": width,
        "height": height,
        "content_type": "image/jpeg",
        "size_bytes": destination.stat().st_size,
        "storage_path": f"originals/{photo_id}.jpg",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "quality": quality,
    }
