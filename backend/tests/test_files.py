from app.models.file import File as FileModel
from app.models.user import User

from tests.headers import bearer
from tests.pdfutil import pdf_bytes


def test_upload_round_trip_and_metadata(client):
    payload = pdf_bytes(["round trip"])
    response = client.post(
        "/api/files/upload",
        files={"file": ("notes.pdf", payload, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["original_filename"] == "notes.pdf"
    assert body["mime_type"] == "application/pdf"
    assert body["file_size"] == len(payload)
    assert "storage_path" not in body

    info = client.get(f"/api/files/{body['id']}")
    assert info.status_code == 200
    assert info.json()["id"] == body["id"]

    downloaded = client.get(f"/api/files/{body['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == payload
    assert "application/pdf" in downloaded.headers["content-type"]


def test_upload_strips_path_traversal_and_can_be_anonymous(client, db):
    response = client.post(
        "/api/files/upload",
        files={"file": ("../../etc/passwd.pdf", pdf_bytes(), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["original_filename"] == "passwd.pdf"
    stored = db.query(FileModel).filter(FileModel.id == body["id"]).one()
    assert stored.user_id is None
    assert ".." not in stored.storage_path
    assert stored.storage_path.endswith(f"{body['id']}.pdf")


def test_authenticated_upload_is_owned_by_the_user(client, register, db):
    tokens = register()
    response = client.post(
        "/api/files/upload",
        files={"file": ("mine.pdf", pdf_bytes(), "application/pdf")},
        headers=bearer(tokens["access_token"]),
    )
    assert response.status_code == 201
    stored = db.query(FileModel).filter(FileModel.id == response.json()["id"]).one()
    owner = db.query(User).filter(User.email == "ada@example.com").one()
    assert stored.user_id == owner.id


def test_upload_rejects_unsupported_type_and_oversize_payload(client):
    text_file = client.post(
        "/api/files/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert text_file.status_code == 415
    assert "not supported" in text_file.json()["detail"]

    too_big = b"%PDF" + b"x" * (1024 * 1024)
    oversized = client.post(
        "/api/files/upload",
        files={"file": ("big.pdf", too_big, "application/pdf")},
    )
    assert oversized.status_code == 413
    assert "maximum size" in oversized.json()["detail"]


def test_missing_file_is_not_found(client):
    missing = client.get("/api/files/does-not-exist")
    assert missing.status_code == 404
    download = client.get("/api/files/does-not-exist/download")
    assert download.status_code == 404


def test_owner_can_delete_file_and_stranger_cannot(client, register):
    owner = register(email="ada@example.com")
    stranger = register(email="grace@example.com", full_name="Grace Hopper")
    uploaded = client.post(
        "/api/files/upload",
        files={"file": ("mine.pdf", pdf_bytes(["owned"]), "application/pdf")},
        headers=bearer(owner["access_token"]),
    )
    file_id = uploaded.json()["id"]

    forbidden = client.delete(
        f"/api/files/{file_id}",
        headers=bearer(stranger["access_token"]),
    )
    assert forbidden.status_code == 403
    assert client.get(f"/api/files/{file_id}/download").status_code == 200

    anonymous = client.delete(f"/api/files/{file_id}")
    assert anonymous.status_code == 403

    deleted = client.delete(
        f"/api/files/{file_id}",
        headers=bearer(owner["access_token"]),
    )
    assert deleted.status_code == 204
    assert client.get(f"/api/files/{file_id}").status_code == 404
    assert client.get(f"/api/files/{file_id}/download").status_code == 404
