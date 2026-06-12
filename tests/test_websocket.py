"""Tests for WebSocket real-time push module."""
from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.api.models import CaseResult


class TestConnectionManager:
    """Tests for ConnectionManager."""

    @pytest.mark.asyncio
    async def test_manager_connect_disconnect(self):
        """Manager accepts and removes WebSocket connections."""
        from src.api.websocket import ConnectionManager

        manager = ConnectionManager()
        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()
        mock_ws.send_json = AsyncMock()
        mock_ws.close = AsyncMock()

        await manager.connect(mock_ws, "run-001")
        assert manager.pool_count == 1
        assert manager.global_count == 0

        await manager.disconnect(mock_ws, "run-001")
        assert manager.pool_count == 0

    @pytest.mark.asyncio
    async def test_manager_global_connect(self):
        """Manager handles global (no run_id) connections."""
        from src.api.websocket import ConnectionManager

        manager = ConnectionManager()
        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()

        await manager.connect(mock_ws)  # no run_id
        assert manager.global_count == 1

        await manager.disconnect(mock_ws)
        assert manager.global_count == 0

    @pytest.mark.asyncio
    async def test_broadcast_to_run(self):
        """Broadcast sends message to all subscribers of a run."""
        from src.api.websocket import ConnectionManager

        manager = ConnectionManager()
        ws1 = AsyncMock()
        ws1.accept = AsyncMock()
        ws1.send_json = AsyncMock()
        ws2 = AsyncMock()
        ws2.accept = AsyncMock()
        ws2.send_json = AsyncMock()

        await manager.connect(ws1, "run-001")
        await manager.connect(ws2, "run-001")

        await manager.broadcast_to_run("run-001", {"event": "test", "data": 42})

        ws1.send_json.assert_called_once_with({"event": "test", "data": 42})
        ws2.send_json.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_skips_dead_connections(self):
        """Dead connections are removed after broadcast failure."""
        from src.api.websocket import ConnectionManager

        manager = ConnectionManager()
        ws_alive = AsyncMock()
        ws_alive.accept = AsyncMock()
        ws_alive.send_json = AsyncMock()
        ws_dead = AsyncMock()
        ws_dead.accept = AsyncMock()
        ws_dead.send_json = AsyncMock()
        ws_dead.send_json.side_effect = Exception("connection closed")

        await manager.connect(ws_alive, "run-001")
        await manager.connect(ws_dead, "run-001")

        await manager.broadcast_to_run("run-001", {"event": "test"})

        ws_alive.send_json.assert_called_once()
        # Dead connection should have been removed from pool
        async with manager._lock:
            assert ws_dead not in manager._pools.get("run-001", [])


class TestWSEventTypes:
    """Tests for WebSocket message builders."""

    def test_build_progress_message(self):
        """Progress message contains required fields."""
        from src.api.websocket import _build_progress_message

        msg = _build_progress_message("run-001", 25, 50, "running")

        assert msg["event"] == "progress"
        assert msg["run_id"] == "run-001"
        assert msg["current"] == 25
        assert msg["total"] == 50
        assert msg["percent"] == 50.0
        assert msg["status"] == "running"
        assert "timestamp" in msg

    def test_build_progress_zero_total(self):
        """Progress message handles zero total gracefully."""
        from src.api.websocket import _build_progress_message

        msg = _build_progress_message("run-001", 0, 0, "running")
        assert msg["percent"] == 0

    def test_build_suspicious_case_message(self):
        """Suspicious case message includes case data."""
        from src.api.websocket import _build_suspicious_case_message

        case = CaseResult(
            case_id="case-001",
            input_data={"patient_id": "P0001", "medications": ["阿司匹林"]},
            evaluation="suspicious",
            triggered_rules=["combo_rule"],
            suspicious_chain="风险未覆盖",
            score=0.75,
        )
        msg = _build_suspicious_case_message("run-001", case)

        assert msg["event"] == "suspicious_case"
        assert msg["run_id"] == "run-001"
        assert msg["case"]["case_id"] == "case-001"
        assert msg["case"]["evaluation"] == "suspicious"
        assert "timestamp" in msg

    def test_build_completed_message(self):
        """Run completed message includes counts."""
        from src.api.websocket import _build_completed_message

        msg = _build_completed_message("run-001", pass_count=40, block_count=8, suspicious_count=2)

        assert msg["event"] == "run_completed"
        assert msg["run_id"] == "run-001"
        assert msg["pass_count"] == 40
        assert msg["block_count"] == 8
        assert msg["suspicious_count"] == 2
        assert "timestamp" in msg

    def test_build_error_message(self):
        """Error message includes error string."""
        from src.api.websocket import _build_error_message

        msg = _build_error_message("run-001", "rule parse failed")

        assert msg["event"] == "error"
        assert msg["run_id"] == "run-001"
        assert msg["error"] == "rule parse failed"


class TestPublicAPIFunctions:
    """Tests for public push API functions."""

    @pytest.mark.asyncio
    async def test_push_progress_broadcasts(self):
        """push_progress sends WebSocket message to run subscribers."""
        from src.api.websocket import manager, push_progress

        ws = AsyncMock()
        ws.accept = AsyncMock()
        ws.send_json = AsyncMock()

        await manager.connect(ws, "run-001")

        with patch.object(manager, "broadcast_to_run", AsyncMock()) as mock_broadcast:
            await push_progress("run-001", 10, 50, "running")
            mock_broadcast.assert_called_once()
            call_args = mock_broadcast.call_args[0]
            assert call_args[0] == "run-001"
            assert call_args[1]["current"] == 10

    @pytest.mark.asyncio
    async def test_push_suspicious_case_broadcasts_to_run_and_global(self):
        """push_suspicious_case sends to both run and global pools."""
        from src.api.websocket import manager, push_suspicious_case

        run_ws = AsyncMock()
        run_ws.accept = AsyncMock()
        run_ws.send_json = AsyncMock()
        global_ws = AsyncMock()
        global_ws.accept = AsyncMock()
        global_ws.send_json = AsyncMock()

        await manager.connect(run_ws, "run-001")
        await manager.connect(global_ws)

        case = CaseResult(
            case_id="case-x",
            input_data={},
            evaluation="suspicious",
            triggered_rules=[],
            suspicious_chain="test",
            score=0.5,
        )

        with patch.object(manager, "broadcast_to_run", AsyncMock()) as mock_run, \
             patch.object(manager, "broadcast_global", AsyncMock()) as mock_global:
            await push_suspicious_case("run-001", case)
            mock_run.assert_called_once()
            mock_global.assert_called_once()


class TestWebSocketEndpoints:
    """Tests for WebSocket endpoint handlers."""

    def test_websocket_run_endpoint_accepts(self):
        """WS /ws/{run_id} accepts connection, sends pong on ping."""
        from starlette.testclient import TestClient, WebSocketDisconnect

        from src.api.main import create_app

        app = create_app()
        client = TestClient(app)

        try:
            with client.websocket_connect("/ws/run-001") as websocket:
                websocket.send_json({"type": "ping"})
                data = websocket.receive_json()
                assert data["event"] == "pong"
        except WebSocketDisconnect:
            pass  # Expected on clean close

    def test_websocket_global_endpoint_accepts(self):
        """WS /ws/global accepts connection and responds to ping."""
        from starlette.testclient import TestClient, WebSocketDisconnect

        from src.api.main import create_app

        app = create_app()
        client = TestClient(app)

        try:
            with client.websocket_connect("/ws/global") as websocket:
                websocket.send_json({"type": "ping"})
                data = websocket.receive_json()
                assert data["event"] == "pong"
        except WebSocketDisconnect:
            pass  # Expected on clean close

    def test_websocket_run_endpoint_unknown_message_no_crash(self):
        """Unknown JSON message doesn't crash the connection; ping still works."""
        from starlette.testclient import TestClient, WebSocketDisconnect

        from src.api.main import create_app

        app = create_app()
        client = TestClient(app)

        try:
            with client.websocket_connect("/ws/run-001") as websocket:
                websocket.send_json({"type": "invalid_type"})
                # Connection stays open; ping still works
                websocket.send_json({"type": "ping"})
                data = websocket.receive_json()
                assert data["event"] == "pong"
        except WebSocketDisconnect:
            pass  # Expected on clean close