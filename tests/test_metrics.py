"""Tests for /metrics endpoint and Prometheus instrumentation."""

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api import metrics as metrics_module


@pytest.fixture(autouse=True)
def reset_metrics():
    """Reset all metric counters before each test."""
    metrics_module._case_generated_total = 0
    metrics_module._engine_execution_seconds_sum = 0.0
    metrics_module._engine_execution_seconds_count = 0
    metrics_module._api_request_seconds_sum = 0.0
    metrics_module._api_request_seconds_count = 0
    metrics_module._run_triggered_total = 0
    metrics_module._report_generated_total = 0
    yield


@pytest.fixture
def client():
    return TestClient(app)


class TestMetricsEndpoint:
    """Tests for /metrics Prometheus text format endpoint."""

    def test_metrics_returns_text_plain(self, client):
        """GET /metrics returns Content-Type: text/plain."""
        response = client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers["content-type"]

    def test_metrics_returns_prometheus_format(self, client):
        """GET /metrics returns valid Prometheus text exposition format."""
        response = client.get("/metrics")
        lines = response.text.split("\n")
        # Should contain HELP and TYPE comments
        assert any("# HELP case_generated_total" in l for l in lines)
        assert any("# TYPE case_generated_total counter" in l for l in lines)
        assert any("# HELP engine_execution_seconds" in l for l in lines)
        assert any("# TYPE engine_execution_seconds histogram" in l for l in lines)
        assert any("# HELP api_request_seconds" in l for l in lines)
        assert any("# TYPE api_request_seconds histogram" in l for l in lines)

    def test_metrics_api_v1_endpoint(self, client):
        """GET /api/v1/metrics also returns text/plain Prometheus format."""
        response = client.get("/api/v1/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers["content-type"]
        assert "case_generated_total" in response.text

    def test_metrics_shows_zero_when_no_runs(self, client):
        """Metrics show zero values before any runs."""
        response = client.get("/metrics")
        # Find case_generated_total value line
        for line in response.text.split("\n"):
            if line.startswith("case_generated_total "):
                assert line == "case_generated_total 0"
                break
        else:
            pytest.fail("case_generated_total metric not found")


class TestMetricsInstrumentation:
    """Tests for metric instrumentation helpers."""

    def test_increment_case_generated(self):
        """increment_case_generated increases counter."""
        metrics_module.increment_case_generated(5)
        assert metrics_module._case_generated_total == 5
        metrics_module.increment_case_generated(3)
        assert metrics_module._case_generated_total == 8

    def test_record_engine_latency(self):
        """record_engine_latency updates sum and count."""
        metrics_module.record_engine_latency(0.123)
        metrics_module.record_engine_latency(0.456)
        assert metrics_module._engine_execution_seconds_sum == pytest.approx(0.579)
        assert metrics_module._engine_execution_seconds_count == 2

    def test_record_api_latency(self):
        """record_api_latency updates sum and count."""
        metrics_module.record_api_latency(1.5)
        assert metrics_module._api_request_seconds_sum == pytest.approx(1.5)
        assert metrics_module._api_request_seconds_count == 1

    def test_increment_run_triggered(self):
        """increment_run_triggered increases counter."""
        metrics_module.increment_run_triggered()
        assert metrics_module._run_triggered_total == 1
        metrics_module.increment_run_triggered()
        assert metrics_module._run_triggered_total == 2

    def test_increment_report_generated(self):
        """increment_report_generated increases counter."""
        metrics_module.increment_report_generated()
        assert metrics_module._report_generated_total == 1

    def test_format_prometheus_metrics_shows_updates(self):
        """format_prometheus_metrics reflects updated counter values."""
        metrics_module.increment_case_generated(42)
        metrics_module.record_engine_latency(2.5)
        metrics_module.increment_run_triggered()
        metrics_module.increment_report_generated()
        output = metrics_module.format_prometheus_metrics()
        assert "case_generated_total 42" in output
        assert "engine_execution_seconds_sum 2.5" in output
        assert "run_triggered_total 1" in output
        assert "report_generated_total 1" in output


class TestEngineLatencyTracker:
    """Tests for EngineLatencyTracker context manager."""

    def test_tracker_records_latency(self):
        """EngineLatencyTracker records elapsed time on exit."""
        tracker = metrics_module.EngineLatencyTracker()
        import time
        with tracker:
            time.sleep(0.01)
        # Should have recorded some positive latency
        assert metrics_module._engine_execution_seconds_sum > 0
        assert metrics_module._engine_execution_seconds_count == 1


class TestApiLatencyTracker:
    """Tests for ApiLatencyTracker context manager."""

    def test_tracker_records_latency(self):
        """ApiLatencyTracker records elapsed time on exit."""
        tracker = metrics_module.ApiLatencyTracker()
        import time
        with tracker:
            time.sleep(0.01)
        assert metrics_module._api_request_seconds_sum > 0
        assert metrics_module._api_request_seconds_count == 1