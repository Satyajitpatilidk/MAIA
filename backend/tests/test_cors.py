from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _settings(*, environment: str, origins: list[str]) -> Settings:
    return Settings(
        _env_file=None,
        APP_NAME="MISA",
        APP_SIGNING_SECRET="test-signing-secret-value-32-characters",
        APP_ENV=environment,
        DATABASE_URL="sqlite:///:memory:",
        CORS_ORIGINS=origins,
    )


def _preflight(client: TestClient, origin: str):
    return client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )


def test_development_cors_accepts_localhost_and_ipv4_loopback_aliases():
    app = create_app(
        _settings(environment="development", origins=["http://localhost:4200"])
    )

    with TestClient(app) as client:
        for origin in ("http://localhost:4200", "http://127.0.0.1:4200"):
            response = _preflight(client, origin)
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == origin

        assert _preflight(client, "http://evil.example:4200").status_code == 400


def test_production_cors_does_not_add_loopback_aliases():
    app = create_app(
        _settings(environment="production", origins=["http://localhost:4200"])
    )

    with TestClient(app) as client:
        assert _preflight(client, "http://localhost:4200").status_code == 200
        assert _preflight(client, "http://127.0.0.1:4200").status_code == 400


def test_database_outage_is_readable_by_the_frontend_without_exposing_details():
    from sqlalchemy.exc import OperationalError
    origin = "http://localhost:4200"
    app = create_app(_settings(environment="development", origins=[origin]))

    @app.get("/test-outage")
    def outage():
        raise OperationalError("SELECT private_column", {}, Exception("host offline"))

    with TestClient(app) as client:
        response = client.get("/test-outage", headers={"Origin":origin})
        assert response.status_code == 503
        assert response.headers["access-control-allow-origin"] == origin
        assert "Database temporarily unavailable" in response.json()["detail"]
        assert "private_column" not in response.text
