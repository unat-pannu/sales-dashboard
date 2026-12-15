from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_answers_without_database():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db"] in {"ok", "not_configured", "error"}
