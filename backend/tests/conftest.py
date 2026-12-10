"""API test harness.

Environment is pinned before the app is imported so settings, the SQLAlchemy
engine, and the storage directories all point at a throwaway SQLite database.
Redis is aimed at a closed port. ``send_task`` then fails quickly and the
production fallback in ``app.api.jobs`` / ``app.api.tools`` runs the real task
function in-process. PDF bytes in these tests are produced by that path, not
by a stub of the tool services.

OpenAI and the ocrmypdf binary are the external edges individual tests mock.
"""
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="pdfinity-tests-"))
(_TMP / "uploads").mkdir()
(_TMP / "processed").mkdir()

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["PROCESSED_DIR"] = str(_TMP / "processed")
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["OPENAI_API_KEY"] = "sk-test-not-a-real-key"
os.environ["MAX_FILE_SIZE_MB"] = "1"
os.environ["CELERY_BROKER_URL"] = "redis://127.0.0.1:6399/15"
os.environ["CELERY_RESULT_BACKEND"] = "redis://127.0.0.1:6399/15"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6399/15"
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"

import anyio
import httpx
import pytest

from app.core.config import settings
from app.database.session import SessionLocal
from app.main import app
from app.models.file import File as FileModel
from app.models.job import ProcessingJob
from app.models.user import User


class SyncASGIClient:
    """Synchronous client over ``httpx.AsyncClient`` and ``ASGITransport``.

    httpx 0.27 implements the ASGI transport only on the async client.
    Each call buffers the body before the client is closed.
    """

    def __init__(self, asgi_app):
        self._app = asgi_app

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def _call() -> httpx.Response:
            transport = httpx.ASGITransport(app=self._app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                response = await client.request(method, url, **kwargs)
                await response.aread()
                return response

        return anyio.run(_call)

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def delete(self, url: str, **kwargs) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)


def _purge_database() -> None:
    db = SessionLocal()
    try:
        db.query(ProcessingJob).delete()
        db.query(FileModel).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()
    for folder in (Path(settings.UPLOAD_DIR), Path(settings.PROCESSED_DIR)):
        folder.mkdir(parents=True, exist_ok=True)
        for child in folder.iterdir():
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                shutil.rmtree(child)


@pytest.fixture
def client():
    return SyncASGIClient(app)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _clean_state():
    _purge_database()
    yield
    _purge_database()


@pytest.fixture
def register(client):
    def _register(
        email: str = "ada@example.com",
        password: str = "s3cret-pass",
        full_name: str = "Ada Lovelace",
    ) -> dict:
        response = client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
        )
        assert response.status_code == 201, response.text
        body = response.json()
        body["email"] = email
        body["password"] = password
        return body

    return _register
