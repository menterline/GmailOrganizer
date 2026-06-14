from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_route_returns_ok():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_dashboard_renders_initial_gmail_state():
    response = client.get("/")

    assert response.status_code == 200
    assert "Gmail Organizer" in response.text
    assert "Disconnected" in response.text
    assert "Connect Gmail" in response.text
    assert "Organize inbox" in response.text
    assert "Did I miss anything?" in response.text
