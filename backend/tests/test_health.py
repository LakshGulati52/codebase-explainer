from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app


def test_live_needs_no_database(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_with_database(client, migrated):
    response = client.get("/api/health/ready")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


def test_ready_hides_details_when_database_is_down(client):
    # Port 1 refuses connections.
    dead = create_engine("postgresql+psycopg://someuser:hunter2@127.0.0.1:1/x")

    def dead_db():
        with Session(dead) as session:
            yield session

    app.dependency_overrides[get_db] = dead_db
    try:
        response = client.get("/api/health/ready")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
