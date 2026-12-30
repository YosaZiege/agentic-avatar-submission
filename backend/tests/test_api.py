from fastapi.testclient import TestClient

from app.main import app


def test_health_and_session():
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert "llm_provider" in body

        session = client.post("/api/session")
        assert session.status_code == 200
        assert len(session.json()["session_id"]) == 16
