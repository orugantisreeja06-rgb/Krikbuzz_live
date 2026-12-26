"""Guard the required public route names and health response."""

from fastapi.testclient import TestClient

from app.main import app
from app.websocket.connection import router as websocket_router


def test_required_http_routes_are_registered_with_expected_methods() -> None:
    expected = {
        "/api/health": {"get"},
        "/api/auth/signup": {"post"},
        "/api/auth/login": {"post"},
        "/api/matches": {"get"},
        "/api/matches/{match_id}/balls": {"get"},
        "/api/matches/{match_id}/predictions": {"post"},
        "/api/matches/{match_id}/leaderboard": {"get"},
        "/api/matches/{match_id}/chat": {"post"},
        "/api/matches/{match_id}/ask": {"post"},
        "/api/matches/{match_id}/simulate": {"post"},
    }
    operations = app.openapi()["paths"]

    for path, methods in expected.items():
        assert path in operations
        assert methods <= operations[path].keys()

    websocket_paths = {
        route.path for route in websocket_router.routes if hasattr(route, "path")
    }
    assert "/ws" in websocket_paths
    assert any(
        getattr(route, "original_router", None) is websocket_router
        for route in app.routes
    )


def test_health_response_matches_contract(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_pwa_cache_metadata_headers_are_exposed_to_frontend(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:3000"},
    )

    exposed_headers = response.headers["access-control-expose-headers"].lower()
    assert "x-krikbuzz-offline" in exposed_headers
    assert "x-krikbuzz-cached-at" in exposed_headers
