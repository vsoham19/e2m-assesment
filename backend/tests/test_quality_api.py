import io
import json

import cv2
import numpy as np
from PIL import Image

from app.quality import (
    MESSAGE_BLURRY,
    MESSAGE_TOO_DARK,
    MESSAGE_TOO_SMALL,
    low_resolution_message,
)


def make_sharp(width=1600, height=1200, seed=42):
    rng = np.random.default_rng(seed)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    image = np.empty((height, width, 3), dtype=np.float32)
    image[..., 0] = 120 + 40 * xs / width
    image[..., 1] = 130 + 30 * ys / height
    image[..., 2] = 140 + 20 * (xs + ys) / (width + height)
    image[
        int(height * 0.25) : int(height * 0.6), int(width * 0.25) : int(width * 0.55)
    ] = (60, 70, 90)
    for x in range(40, width, 64):
        image[:, x : x + 2] *= 0.9
    for y in range(40, height, 64):
        image[y : y + 2, :] *= 0.9
    image += rng.normal(0, 14, (height, width, 1)).astype(np.float32)
    return np.clip(image, 0, 255).astype(np.uint8)


def make_noisy(width=1600, height=1200, mean=128.0, sigma=9.0, seed=7):
    rng = np.random.default_rng(seed)
    image = mean + rng.normal(0, sigma, (height, width, 3))
    return np.clip(image, 0, 255).astype(np.uint8)


def encode(rgb_image, fmt="JPEG"):
    buffer = io.BytesIO()
    Image.fromarray(rgb_image).save(buffer, fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return buffer.getvalue()


def upload(client, rgb_image, filename="house.jpg"):
    return client.post(
        "/api/photos",
        files={"file": (filename, encode(rgb_image), "image/jpeg")},
    )


def test_rejected_upload_returns_400_and_stores_nothing(client, tmp_path):
    response = upload(client, make_noisy(300, 200))

    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == MESSAGE_TOO_SMALL
    assert body["detail"] == "The photo is too small. Use the original photo from your camera."
    assert body["quality"]["status"] == "reject"
    assert body["quality"]["messages"] == [MESSAGE_TOO_SMALL]
    assert body["quality"]["metrics"]["longest_side_px"] == 300
    assert body["quality"]["metrics"]["shortest_side_px"] == 200

    assert client.get("/api/photos").json() == []
    originals = tmp_path / "originals"
    assert not originals.exists() or list(originals.iterdir()) == []
    db_path = tmp_path / "db.json"
    assert not db_path.exists() or json.loads(db_path.read_text(encoding="utf-8"))["photos"] == {}


def test_warned_upload_returns_201_with_messages_and_is_stored(client):
    response = upload(client, make_sharp(1000, 700))

    assert response.status_code == 201
    photo = response.json()
    assert photo["width"] == 1000
    assert photo["height"] == 700
    assert photo["quality"]["status"] == "warn"
    assert photo["quality"]["messages"] == [low_resolution_message()]
    assert photo["quality"]["metrics"]["longest_side_px"] == 1000
    assert photo["quality"]["metrics"]["blur_variance"] > 0

    fetched = client.get(f"/api/photos/{photo['id']}").json()
    assert fetched["quality"] == photo["quality"]
    listing = client.get("/api/photos").json()
    assert listing[0]["quality"] == photo["quality"]
    assert client.get(photo["image_url"]).status_code == 200


def test_ok_upload_returns_no_messages(client):
    response = upload(client, make_sharp(1600, 1200))

    assert response.status_code == 201
    photo = response.json()
    assert photo["quality"]["status"] == "ok"
    assert photo["quality"]["messages"] == []
    assert photo["quality"]["metrics"]["blur_variance"] >= 80.0
    assert client.get(f"/api/photos/{photo['id']}").json()["quality"]["status"] == "ok"


def test_blurred_upload_warns_and_is_stored(client):
    blurred = cv2.GaussianBlur(make_sharp(1600, 1200), (0, 0), sigmaX=10.0, sigmaY=10.0)

    response = upload(client, blurred)

    assert response.status_code == 201
    quality = response.json()["quality"]
    assert quality["status"] == "warn"
    assert quality["messages"] == [MESSAGE_BLURRY]
    assert len(client.get("/api/photos").json()) == 1


def test_dark_upload_warns_about_brightness(client):
    response = upload(client, make_noisy(1600, 1200, mean=20.0, sigma=9.0))

    assert response.status_code == 201
    quality = response.json()["quality"]
    assert quality["status"] == "warn"
    assert quality["messages"] == [MESSAGE_TOO_DARK]
