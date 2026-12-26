"""Errors, health checks, logging and production behaviour."""
import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from app import db
from app.main import create_app


class Body(BaseModel):
    name: str
    size: int

    @field_validator("name")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Enter a name")
        return value


@pytest.fixture
def probe(settings):
    """The real app with two extra routes to provoke errors."""
    app = create_app(settings)

    @app.post("/api/probe")
    def accept(body: Body):
        return body

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    @app.get("/api/bad-sql")
    def bad_sql():
        return db.fetch_all("SELECT no_such_column")

    with TestClient(app) as client:
        yield client


def test_validation_errors_name_the_fields(probe):
    response = probe.post("/api/probe", json={"name": " "})
    assert response.status_code == 422
    assert response.json()["fields"] == {"name": "Enter a name", "size": "Field required"}
    assert response.json()["detail"] == "name: Enter a name; size: Field required"
    bad_json = probe.post("/api/probe", content=b"{", headers={"content-type": "application/json"})
    assert bad_json.json()["fields"] == {"body": "Invalid JSON"}
    assert list(probe.get("/api/games/abc").json()["fields"]) == ["game_id"]


def test_unknown_route_and_method(probe):
    assert probe.get("/api/nothing").json() == {"detail": "Not Found"}
    response = probe.delete("/api/platforms")
    assert (response.status_code, response.json()) == (405, {"detail": "Method Not Allowed"})


def test_unexpected_error_hides_details_but_logs_them(probe, caplog):
    response = probe.get("/api/boom")
    assert response.status_code == 500
    request_id = response.headers["x-request-id"]
    assert response.json() == {
        "detail": f"Something went wrong on our side (request id {request_id}).", "request_id": request_id}
    assert "secret internal detail" in caplog.text and request_id in caplog.text
    # A broken query is our bug (500), not an unavailable database (503).
    assert probe.get("/api/bad-sql").status_code == 500


def test_access_log_leaves_out_the_query_string(client, caplog):
    caplog.set_level(logging.INFO, logger="app")
    client.get("/api/search", params={"q": "private-search"})
    lines = [r.getMessage() for r in caplog.records if r.name == "app"]
    assert any(line.startswith("GET /api/search 200 ") for line in lines)
    assert "private-search" not in "".join(lines)


def test_health_ready_and_config(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/ready").json() == {"status": "ok"}
    assert client.get("/api/config").json() == {"registration_enabled": True, "demo_enabled": True}


def test_without_a_database(settings):
    # Nothing listens on port 1.
    with TestClient(create_app(replace(settings, db_port=1))) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/ready").status_code == 503
        response = client.get("/api/platforms")
        assert response.status_code == 503
        assert "detail" in response.json()


def test_not_ready_until_migrated(new_database):
    with TestClient(create_app(new_database())) as client:
        response = client.get("/api/ready")
        assert (response.status_code, response.json()) == (503, {"detail": "Database migrations are pending."})


def test_busy_pool_is_a_503(client, settings):
    db.configure(replace(settings, db_pool_size=1), timeout=0.1)
    with db.connection():
        assert client.get("/api/platforms").status_code == 503
    assert client.get("/api/platforms").status_code == 200


def test_api_docs_only_outside_production(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/openapi.json").status_code == 200
    with TestClient(create_app(replace(settings, app_env="production"))) as client:
        assert client.get("/api/openapi.json").status_code == 404
        assert client.get("/api/docs").status_code == 404
