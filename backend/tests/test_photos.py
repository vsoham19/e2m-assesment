import io

from PIL import Image

from app.config import MAX_UPLOAD_BYTES


def test_upload_valid_image(client, upload_photo):
    response = upload_photo()
    assert response.status_code == 201

    photo = response.json()
    assert photo["filename"] == "house.jpg"
    assert photo["width"] == 800
    assert photo["height"] == 600
    assert photo["content_type"] == "image/jpeg"
    assert photo["scale"] is None
    assert "storage_path" not in photo
    assert photo["image_url"] == f"/api/photos/{photo['id']}/image"

    fetched = client.get(f"/api/photos/{photo['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == photo["id"]

    image = client.get(photo["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content[:3] == b"\xff\xd8\xff"

    listing = client.get("/api/photos")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [photo["id"]]


def test_upload_png_is_converted_to_jpeg(client, upload_photo):
    buffer = io.BytesIO()
    Image.new("RGBA", (640, 480), (10, 20, 30, 255)).save(buffer, "PNG")

    response = upload_photo(
        data=buffer.getvalue(), filename="facade.png", content_type="image/png"
    )

    assert response.status_code == 201
    photo = response.json()
    assert photo["width"] == 640
    assert photo["height"] == 480
    assert photo["content_type"] == "image/jpeg"


def test_upload_rejects_non_image_file(client, upload_photo):
    response = upload_photo(
        data=b"hello, not an image", filename="note.txt", content_type="text/plain"
    )

    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_rejects_image_type_with_unreadable_content(client, upload_photo):
    response = upload_photo(
        data=b"still not an image", filename="fake.jpg", content_type="image/jpeg"
    )

    assert response.status_code == 400
    assert "Could not read that image" in response.json()["detail"]


def test_upload_rejects_file_over_15_mb(client, upload_photo):
    assert MAX_UPLOAD_BYTES == 15 * 1024 * 1024

    response = upload_photo(
        data=b"\x00" * (MAX_UPLOAD_BYTES + 1),
        filename="huge.jpg",
        content_type="image/jpeg",
    )

    assert response.status_code == 400
    assert "too large" in response.json()["detail"].lower()
    assert client.get("/api/photos").json() == []


def test_unknown_photo_returns_404(client):
    assert client.get("/api/photos/does-not-exist").status_code == 404
    assert client.get("/api/photos/does-not-exist/image").status_code == 404
