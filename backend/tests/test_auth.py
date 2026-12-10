from app.core.security import verify_password
from app.models.user import User

from tests.headers import bearer


def test_register_returns_tokens_and_stores_a_hash(client, register, db):
    tokens = register(email="ada@example.com", full_name="Ada Lovelace")
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    assert tokens["access_token"] != tokens["refresh_token"]
    raw = client.post(
        "/api/auth/register",
        json={"email": "grace@example.com", "password": "s3cret-pass", "full_name": "Grace"},
    )
    assert "password" not in raw.json()
    assert "password_hash" not in raw.json()

    user = db.query(User).filter(User.email == "ada@example.com").one()
    assert user.full_name == "Ada Lovelace"
    assert user.is_active is True
    assert user.password_hash != "s3cret-pass"
    assert verify_password("s3cret-pass", user.password_hash)


def test_register_duplicate_email_is_conflict(client, register):
    register()
    response = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "another-pass", "full_name": "Ada"},
    )
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_register_rejects_invalid_email_and_missing_password(client):
    bad_email = client.post(
        "/api/auth/register",
        json={"email": "not-an-email", "password": "s3cret-pass"},
    )
    assert bad_email.status_code == 422

    missing = client.post("/api/auth/register", json={"email": "ada@example.com"})
    assert missing.status_code == 422


def test_login_success_and_me(client, register):
    register(email="ada@example.com", password="s3cret-pass", full_name="Ada Lovelace")
    response = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "s3cret-pass"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]

    me = client.get("/api/auth/me", headers=bearer(token))
    assert me.status_code == 200
    profile = me.json()
    assert profile["email"] == "ada@example.com"
    assert profile["full_name"] == "Ada Lovelace"
    assert profile["is_active"] is True
    assert "password" not in profile
    assert "password_hash" not in profile


def test_login_unknown_user_and_wrong_password_share_the_same_error(client, register):
    register(email="ada@example.com", password="s3cret-pass")
    unknown = client.post(
        "/api/auth/login",
        json={"email": "missing@example.com", "password": "s3cret-pass"},
    )
    wrong = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "nope-nope"},
    )
    assert unknown.status_code == 401
    assert wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]
    assert unknown.json()["detail"] == "Invalid email or password."


def test_login_disabled_account_is_forbidden(client, register, db):
    register(email="ada@example.com", password="s3cret-pass")
    user = db.query(User).filter(User.email == "ada@example.com").one()
    user.is_active = False
    db.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "s3cret-pass"},
    )
    assert response.status_code == 403
    assert "disabled" in response.json()["detail"].lower()


def test_me_requires_a_valid_access_token(client, register):
    tokens = register()
    # HTTPBearer answers 403 when the Authorization header is missing.
    missing = client.get("/api/auth/me")
    assert missing.status_code == 403

    garbage = client.get("/api/auth/me", headers=bearer("not-a-jwt"))
    assert garbage.status_code == 401

    # A refresh token is a real JWT, but it is the wrong type for this route.
    refresh_as_access = client.get(
        "/api/auth/me", headers=bearer(tokens["refresh_token"])
    )
    assert refresh_as_access.status_code == 401


def test_refresh_issues_a_usable_access_token(client, register):
    tokens = register()
    response = client.post(
        "/api/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert response.status_code == 200
    refreshed = response.json()
    me = client.get("/api/auth/me", headers=bearer(refreshed["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"


def test_refresh_rejects_access_token_and_disabled_user(client, register, db):
    tokens = register()
    wrong_type = client.post(
        "/api/auth/refresh",
        json={"refresh_token": tokens["access_token"]},
    )
    assert wrong_type.status_code == 401

    user = db.query(User).filter(User.email == "ada@example.com").one()
    user.is_active = False
    db.commit()
    disabled = client.post(
        "/api/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert disabled.status_code == 401
