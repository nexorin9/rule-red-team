"""Tests for API layer."""
import pytest
from fastapi.testclient import TestClient

from src.api.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_health_endpoint(client):
    """GET /health returns 200 and status ok."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data
    assert "uptime_seconds" in data


def test_root_endpoint(client):
    """GET / returns service info."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "RuleRedTeam API"
    assert data["version"] == "0.1.0"


def test_metrics_endpoint(client):
    """GET /metrics returns Prometheus text format metrics."""
    response = client.get("/api/v1/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    text = response.text
    assert "case_generated_total" in text
    assert "engine_execution_seconds" in text
    assert "api_request_seconds" in text


def test_run_endpoint(client):
    """POST /run accepts request and returns run_id."""
    response = client.post(
        "/api/v1/run",
        json={
            "rules_dir": "rules",
            "strategy": "all",
            "max_cases": 10,
            "baseline": False,
        },
    )
    assert response.status_code == 202
    data = response.json()
    assert "run_id" in data
    assert data["status"] in ("running", "completed")
    assert data["total_cases"] == 10


def test_run_with_strategy(client):
    """POST /run with medication strategy."""
    response = client.post(
        "/api/v1/run",
        json={"rules_dir": "rules", "strategy": "medication", "max_cases": 5},
    )
    assert response.status_code == 202
    data = response.json()
    assert data["run_id"]


def test_reports_list_endpoint(client):
    """GET /reports returns paginated report list."""
    response = client.get("/api/v1/reports?limit=5&offset=0")
    assert response.status_code == 200
    data = response.json()
    assert "reports" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data


def test_reports_pagination(client):
    """GET /reports pagination parameters work."""
    response = client.get("/api/v1/reports?limit=2&offset=10")
    assert response.status_code == 200
    data = response.json()
    assert data["limit"] == 2
    assert data["offset"] == 10


def test_report_not_found(client):
    """GET /reports/{nonexistent} returns 404."""
    response = client.get("/api/v1/reports/nonexistent123")
    assert response.status_code == 404


def test_api_key_auth_stub(client):
    """API key auth stub: requests without key are allowed (stub passes)."""
    # Stub allows all requests; real auth would reject missing key
    response = client.get("/api/v1/reports")
    assert response.status_code == 200