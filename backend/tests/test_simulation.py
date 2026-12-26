"""Admin-only demo simulator control."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import create_access_token, hash_password
from app.models.user import User


class SimulatorStub:
    def __init__(self) -> None:
        self.start_calls = 0

    def start(self) -> None:
        self.start_calls += 1


def test_fan_cannot_start_simulator(client: TestClient) -> None:
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "fan@example.com",
            "name": "Fan",
            "password": "test-password",
        },
    )
    response = client.post(
        "/api/matches/demo/simulate",
        headers={"Authorization": f"Bearer {signup.json()['access_token']}"},
    )
    assert response.status_code == 403


def test_admin_cannot_submit_fan_predictions_or_chat(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        admin = User(
            email="restricted-admin@example.com",
            name="Admin",
            password_hash=hash_password("admin-password"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        token = create_access_token(str(admin.id))

    headers = {"Authorization": f"Bearer {token}"}
    prediction = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers=headers,
    )
    chat = client.post(
        "/api/matches/demo/chat",
        json={"message": "Admin cannot post as a fan."},
        headers=headers,
    )

    assert prediction.status_code == 403
    assert chat.status_code == 403


def test_admin_can_start_demo_simulator(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        admin = User(
            email="admin@example.com",
            name="Admin",
            password_hash=hash_password("admin-password"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        token = create_access_token(str(admin.id))

    simulator = SimulatorStub()
    client.app.state.demo_simulator = simulator
    response = client.post(
        "/api/matches/demo/simulate",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"match_id": "demo", "status": "running"}
    assert simulator.start_calls == 1
