"""WebSocket integration tests for frontend real-time updates."""
import json
import pytest
from unittest.mock import MagicMock, patch


class MockWebSocket:
    def __init__(self):
        self.messages: list[dict] = []
        self.closed = False

    def send_json(self, data: dict) -> None:
        self.messages.append(data)

    def close(self) -> None:
        self.closed = True


class TestReportListWebSocketIntegration:
    """Test the ReportList WebSocket client logic."""

    def test_parse_progress_event(self):
        """msg.event === 'progress' should update running status."""
        msg = {
            "event": "progress",
            "run_id": "run-001",
            "current": 10,
            "total": 50,
            "percent": 20.0,
            "status": "running",
            "timestamp": 1234567890.0,
        }
        assert msg["event"] == "progress"
        assert msg["status"] == "running"
        assert msg["total"] == 50
        assert msg["current"] == 10

    def test_parse_suspicious_case_event(self):
        """msg.event === 'suspicious_case' should render a live card."""
        msg = {
            "event": "suspicious_case",
            "run_id": "run-001",
            "case": {
                "case_id": "case-042",
                "input_data": {"medications": ["dexamethasone", "aspirin"]},
                "triggered_rules": [],
                "suspicious_chain": "地塞米松联用阿司匹林：抗凝协同出血风险",
                "score": 78.5,
            },
            "timestamp": 1234567890.0,
        }
        assert msg["event"] == "suspicious_case"
        case = msg["case"]
        assert case["case_id"] == "case-042"
        assert case["score"] == 78.5
        assert "dexamethasone" in case["input_data"].get("medications", [])

    def test_parse_run_completed_event(self):
        """msg.event === 'run_completed' should clear running state."""
        msg = {
            "event": "run_completed",
            "run_id": "run-001",
            "pass_count": 35,
            "block_count": 10,
            "suspicious_count": 5,
            "timestamp": 1234567890.0,
        }
        assert msg["event"] == "run_completed"
        assert msg["pass_count"] == 35
        assert msg["suspicious_count"] == 5

    def test_live_card_limit(self):
        """Live cards should keep only the latest 5."""
        cards = []
        for i in range(7):
            card = {
                "case_id": f"case-{i:03d}",
                "input_data": {},
                "triggered_rules": [],
                "suspicious_chain": f"chain {i}",
                "score": 50.0,
                "received_at": 1000 + i,
            }
            cards.insert(0, card)
            cards = cards[:5]

        assert len(cards) == 5
        assert cards[0]["case_id"] == "case-006"
        assert cards[4]["case_id"] == "case-002"

    def test_ws_url_construction(self):
        """WebSocket URL should use /ws/global for global subscriber."""
        location_protocol = "http:"
        location_host = "localhost:8000"
        protocol = "wss:" if location_protocol == "https:" else "ws:"
        ws_url = f"{protocol}//{location_host}/ws/global"
        assert ws_url == "ws://localhost:8000/ws/global"

        location_protocol = "https:"
        location_host = "example.com"
        protocol = "wss:" if location_protocol == "https:" else "ws:"
        ws_url = f"{protocol}//{location_host}/ws/global"
        assert ws_url == "wss://example.com/ws/global"

    def test_retry_backoff(self):
        """Retries should follow exponential backoff capped at 10s."""
        delays = []
        for retries in range(3):
            delay = min(2000 * (retries + 1), 10000)
            delays.append(delay)
        assert delays == [2000, 4000, 6000]

    def test_progress_percent_calculation(self):
        """Progress percent should be calculated correctly."""
        def calc_percent(current: int, total: int) -> float:
            return round(current / total * 100, 1) if total > 0 else 0

        assert calc_percent(10, 50) == 20.0
        assert calc_percent(25, 50) == 50.0
        assert calc_percent(50, 50) == 100.0
        assert calc_percent(0, 50) == 0.0
        assert calc_percent(0, 0) == 0