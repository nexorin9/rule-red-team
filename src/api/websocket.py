"""WebSocket real-time push for RuleRedTeam run progress and high-risk case notifications."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from .models import CaseResult

router = APIRouter()

# Connection pool: run_id -> list of WebSocket connections
_connection_pools: dict[str, list[WebSocket]] = {}

# Global connection pool for all-run subscribers
_global_subscribers: list[WebSocket] = []

# Prometheus-style counters (shared with routes.py via module-level globals)
_case_generated_total = 0
_engine_execution_seconds_sum = 0.0


class ConnectionManager:
    """Manages WebSocket connections per run and globally."""

    def __init__(self):
        self._pools: dict[str, list[WebSocket]] = {}
        self._global: list[WebSocket] = []
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, run_id: str | None = None) -> None:
        await websocket.accept()
        async with self._lock:
            if run_id:
                if run_id not in self._pools:
                    self._pools[run_id] = []
                self._pools[run_id].append(websocket)
            else:
                self._global.append(websocket)

    async def disconnect(self, websocket: WebSocket, run_id: str | None = None) -> None:
        async with self._lock:
            if run_id and run_id in self._pools:
                if websocket in self._pools[run_id]:
                    self._pools[run_id].remove(websocket)
                if not self._pools[run_id]:
                    del self._pools[run_id]
            else:
                if websocket in self._global:
                    self._global.remove(websocket)

    async def broadcast_to_run(self, run_id: str, message: dict[str, Any]) -> None:
        """Broadcast message to all subscribers of a specific run."""
        async with self._lock:
            sockets = list(self._pools.get(run_id, []))

        if not sockets:
            return

        dead = []
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        # Clean up dead connections
        if dead:
            async with self._lock:
                for ws in dead:
                    if ws in self._pools.get(run_id, []):
                        self._pools[run_id].remove(ws)

    async def broadcast_global(self, message: dict[str, Any]) -> None:
        """Broadcast message to all global subscribers."""
        async with self._lock:
            sockets = list(self._global)

        if not sockets:
            return

        dead = []
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        if dead:
            async with self._lock:
                for ws in dead:
                    if ws in self._global:
                        self._global.remove(ws)

    @property
    def pool_count(self) -> int:
        return len(self._pools)

    @property
    def global_count(self) -> int:
        return len(self._global)


manager = ConnectionManager()


# WebSocket event types
class WSEventType:
    PROGRESS = "progress"
    SUSPICIOUS_CASE = "suspicious_case"
    RUN_COMPLETED = "run_completed"
    ERROR = "error"


def _build_progress_message(run_id: str, current: int, total: int, status: str) -> dict[str, Any]:
    return {
        "event": WSEventType.PROGRESS,
        "run_id": run_id,
        "current": current,
        "total": total,
        "percent": round(current / total * 100, 1) if total > 0 else 0,
        "status": status,
        "timestamp": time.time(),
    }


def _build_suspicious_case_message(run_id: str, case: CaseResult) -> dict[str, Any]:
    return {
        "event": WSEventType.SUSPICIOUS_CASE,
        "run_id": run_id,
        "case": case.model_dump(mode="json"),
        "timestamp": time.time(),
    }


def _build_completed_message(run_id: str, pass_count: int, block_count: int, suspicious_count: int) -> dict[str, Any]:
    return {
        "event": WSEventType.RUN_COMPLETED,
        "run_id": run_id,
        "pass_count": pass_count,
        "block_count": block_count,
        "suspicious_count": suspicious_count,
        "timestamp": time.time(),
    }


def _build_error_message(run_id: str, error: str) -> dict[str, Any]:
    return {
        "event": WSEventType.ERROR,
        "run_id": run_id,
        "error": error,
        "timestamp": time.time(),
    }


@router.websocket("/ws/{run_id}")
async def websocket_run(websocket: WebSocket, run_id: str):
    """WebSocket endpoint for run-specific real-time updates."""
    await manager.connect(websocket, run_id)
    try:
        while True:
            # Keep connection alive; client can send ping
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"event": "pong", "timestamp": time.time()})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        await manager.disconnect(websocket, run_id)


@router.websocket("/ws/global")
async def websocket_global(websocket: WebSocket):
    """WebSocket endpoint for global real-time updates across all runs."""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"event": "pong", "timestamp": time.time()})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        await manager.disconnect(websocket)


# --- Public API for use by other modules (e.g. routes.py or casegen pipeline) ---

async def push_progress(run_id: str, current: int, total: int, status: str = "running") -> None:
    """Push run progress to all subscribers of the given run."""
    msg = _build_progress_message(run_id, current, total, status)
    await manager.broadcast_to_run(run_id, msg)


async def push_suspicious_case(run_id: str, case: CaseResult) -> None:
    """Push a suspicious case detection to all subscribers of the given run."""
    msg = _build_suspicious_case_message(run_id, case)
    await manager.broadcast_to_run(run_id, msg)
    await manager.broadcast_global(msg)


async def push_run_completed(
    run_id: str, pass_count: int, block_count: int, suspicious_count: int
) -> None:
    """Push run completion notification."""
    msg = _build_completed_message(run_id, pass_count, block_count, suspicious_count)
    await manager.broadcast_to_run(run_id, msg)
    await manager.broadcast_global(msg)


async def push_error(run_id: str, error: str) -> None:
    """Push an error notification."""
    msg = _build_error_message(run_id, error)
    await manager.broadcast_to_run(run_id, msg)


def get_manager() -> ConnectionManager:
    return manager