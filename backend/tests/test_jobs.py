from tests.headers import bearer
from tests.pdfutil import page_count, pdf_bytes


def _upload(client, name: str, content: bytes, token: str | None = None) -> str:
    headers = bearer(token) if token else None
    response = client.post(
        "/api/files/upload",
        files={"file": (name, content, "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_create_job_merges_uploaded_files(client):
    first = _upload(client, "a.pdf", pdf_bytes(["alpha"]))
    second = _upload(client, "b.pdf", pdf_bytes(["beta"]))
    response = client.post(
        "/api/jobs",
        json={"operation": "merge", "input_file_ids": [first, second], "options": {}},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["operation"] == "merge"
    assert body["status"] == "completed"
    assert body["progress"] == 100
    assert body["input_file_ids"] == [first, second]
    downloaded = client.get(body["output_url"])
    assert downloaded.status_code == 200
    assert downloaded.content.startswith(b"%PDF")
    assert page_count(downloaded.content) == 2


def test_create_job_missing_file_and_bad_operation(client):
    missing = client.post(
        "/api/jobs",
        json={"operation": "rotate", "input_file_ids": ["no-such-file"], "options": {}},
    )
    assert missing.status_code == 404
    assert "not found" in missing.json()["detail"].lower()

    invalid = client.post(
        "/api/jobs",
        json={"operation": "shred", "input_file_ids": ["x"], "options": {}},
    )
    assert invalid.status_code == 422


def test_job_list_is_scoped_to_the_caller(client, register):
    ada = register(email="ada@example.com")
    grace = register(email="grace@example.com", full_name="Grace Hopper")
    ada_file = _upload(client, "ada.pdf", pdf_bytes(["ada page"]), ada["access_token"])
    grace_file = _upload(
        client, "grace.pdf", pdf_bytes(["grace page"]), grace["access_token"]
    )

    ada_job = client.post(
        "/api/jobs",
        json={"operation": "rotate", "input_file_ids": [ada_file], "options": {"angle": 90}},
        headers=bearer(ada["access_token"]),
    )
    grace_job = client.post(
        "/api/jobs",
        json={
            "operation": "rotate",
            "input_file_ids": [grace_file],
            "options": {"angle": 180},
        },
        headers=bearer(grace["access_token"]),
    )
    assert ada_job.status_code == 201, ada_job.text
    assert grace_job.status_code == 201, grace_job.text

    anonymous = client.get("/api/jobs")
    assert anonymous.status_code == 403

    listed = client.get("/api/jobs?limit=1", headers=bearer(ada["access_token"]))
    assert listed.status_code == 200
    jobs = listed.json()
    assert len(jobs) == 1
    assert jobs[0]["id"] == ada_job.json()["id"]

    hidden = client.get(
        f"/api/jobs/{grace_job.json()['id']}",
        headers=bearer(ada["access_token"]),
    )
    assert hidden.status_code == 403
    also_hidden = client.get(f"/api/jobs/{ada_job.json()['id']}")
    assert also_hidden.status_code == 403

    own = client.get(
        f"/api/jobs/{ada_job.json()['id']}",
        headers=bearer(ada["access_token"]),
    )
    assert own.status_code == 200
    assert own.json()["status"] == "completed"


def test_anonymous_job_is_readable_without_a_token(client):
    file_id = _upload(client, "anon.pdf", pdf_bytes(["anon"]))
    created = client.post(
        "/api/jobs",
        json={"operation": "rotate", "input_file_ids": [file_id], "options": {"angle": 90}},
    )
    assert created.status_code == 201, created.text
    fetched = client.get(f"/api/jobs/{created.json()['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "completed"


def test_delete_job_is_owner_only(client, register):
    ada = register(email="ada@example.com")
    grace = register(email="grace@example.com", full_name="Grace Hopper")
    file_id = _upload(client, "ada.pdf", pdf_bytes(["ada"]), ada["access_token"])
    created = client.post(
        "/api/jobs",
        json={"operation": "rotate", "input_file_ids": [file_id], "options": {"angle": 90}},
        headers=bearer(ada["access_token"]),
    )
    job_id = created.json()["id"]

    forbidden = client.delete(f"/api/jobs/{job_id}", headers=bearer(grace["access_token"]))
    assert forbidden.status_code == 403
    missing_auth = client.delete(f"/api/jobs/{job_id}")
    assert missing_auth.status_code == 403

    deleted = client.delete(f"/api/jobs/{job_id}", headers=bearer(ada["access_token"]))
    assert deleted.status_code == 204
    assert client.get(f"/api/jobs/{job_id}", headers=bearer(ada["access_token"])).status_code == 404
    assert client.delete(
        "/api/jobs/missing", headers=bearer(ada["access_token"])
    ).status_code == 404
