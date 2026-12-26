"""Signup, login, password hashing, and fan or admin roles."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_admin
from app.models.user import User


def test_signup_and_login_issue_a_bearer_token(client: TestClient) -> None:
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "Fan@Example.com",
            "name": "  Match Fan ",
            "password": "test-password",
            "role": "admin",
        },
    )

    assert signup.status_code == 201
    created = signup.json()
    assert created["token_type"] == "bearer"
    assert created["access_token"]
    assert created["user"] == {
        "id": 1,
        "email": "fan@example.com",
        "name": "Match Fan",
        "role": "fan",
    }
    assert "password_hash" not in created["user"]

    login = client.post(
        "/api/auth/login",
        json={"email": "FAN@example.com", "password": "test-password"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "fan"
    assert login.json()["access_token"]


def test_signup_rejects_duplicate_email(client: TestClient) -> None:
    payload = {
        "email": "fan@example.com",
        "name": "Fan",
        "password": "test-password",
    }
    assert client.post("/api/auth/signup", json=payload).status_code == 201
    duplicate = client.post(
        "/api/auth/signup", json={**payload, "email": "FAN@example.com"}
    )
    assert duplicate.status_code == 409


def test_login_rejects_invalid_password(client: TestClient) -> None:
    client.post(
        "/api/auth/signup",
        json={
            "email": "fan@example.com",
            "name": "Fan",
            "password": "test-password",
        },
    )
    response = client.post(
        "/api/auth/login",
        json={"email": "fan@example.com", "password": "incorrect-password"},
    )
    assert response.status_code == 401


def test_signup_rejects_password_exceeding_bcrypt_byte_limit(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/auth/signup",
        json={"email": "fan@example.com", "name": "Fan", "password": "é" * 37},
    )
    assert response.status_code == 422


def test_admin_dependency_rejects_fan_and_accepts_admin() -> None:
    fan = User(id=1, email="fan@example.com", name="Fan", password_hash="", role="fan")
    admin = User(
        id=2, email="admin@example.com", name="Admin", password_hash="", role="admin"
    )

    with pytest.raises(HTTPException) as error:
        get_current_admin(fan)
    assert error.value.status_code == 403
    assert get_current_admin(admin) is admin
