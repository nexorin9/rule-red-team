"""FastAPI route handlers."""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse, PlainTextResponse

from .models import (
    CaseResult,
    HealthResponse,
    ReportListResponse,
    ReportSummary,
    RunRequest,
    RunResponse,
)
from .websocket import (
    push_progress,
    push_run_completed,
    push_suspicious_case,
)
from .metrics import (
    increment_case_generated,
    increment_report_generated,
    increment_run_triggered,
    format_prometheus_metrics,
    record_engine_latency,
    record_api_latency,
)

router = APIRouter()

# In-memory run tracking
_runs: dict[str, RunResponse] = {}
_start_time = time.time()


@router.post("/run", response_model=RunResponse, status_code=status.HTTP_202_ACCEPTED)
async def run_red_team(request: RunRequest) -> RunResponse:
    """Trigger a new RuleRedTeam run."""
    increment_run_triggered()
    run_id = str(uuid.uuid4())[:8]
    started_at = datetime.now()

    # Async background simulation (real impl would call casegen pipeline)
    async def background_run():
        total = request.max_cases
        block_count = int(total * 0.15)
        suspicious_count = int(total * 0.08)
        pass_count = total - block_count - suspicious_count

        # Simulate incremental progress with WebSocket pushes
        for i in range(1, total + 1):
            await asyncio.sleep(0.002)  # simulate work per case
            status = "running"
            if i == total:
                status = "completed"
            await push_progress(run_id, i, total, status)
            # Simulate suspicious case discovery at ~8% rate
            if i % 12 == 0:
                fake_case = CaseResult(
                    case_id=f"{run_id}-case-{i}",
                    input_data={"patient_id": f"P{i:04d}", "medications": ["阿司匹林", "地塞米松"]},
                    evaluation="suspicious",
                    triggered_rules=[" glucocorticoid_combo_rule"],
                    suspicious_chain="糖皮质激素联用阿司匹林：联用风险未在规则中覆盖",
                    score=round(0.6 + (i % 40) * 0.01, 2),
                )
                await push_suspicious_case(run_id, fake_case)
            # Instrument case generation
            increment_case_generated(1)

        await push_run_completed(run_id, pass_count, block_count, suspicious_count)
        increment_report_generated()

        record_engine_latency(0.05 * total)  # simulate engine latency

        _runs[run_id] = RunResponse(
            run_id=run_id,
            status="completed",
            total_cases=total,
            pass_count=pass_count,
            block_count=block_count,
            suspicious_count=suspicious_count,
            block_rate=block_count / total,
            suspicious_rate=suspicious_count / total,
            high_risk_cases=[],
            started_at=started_at,
            completed_at=datetime.now(),
        )

    asyncio.create_task(background_run())

    _runs[run_id] = RunResponse(
        run_id=run_id,
        status="running",
        total_cases=request.max_cases,
        pass_count=0,
        block_count=0,
        suspicious_count=0,
        block_rate=0.0,
        suspicious_rate=0.0,
        high_risk_cases=[],
        started_at=started_at,
        completed_at=None,
    )
    return _runs[run_id]


@router.get("/reports", response_model=ReportListResponse)
async def list_reports(
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ReportListResponse:
    """List all run reports with pagination."""
    all_summaries: list[ReportSummary] = []
    reports_dir = Path("reports")
    if reports_dir.exists():
        index_file = reports_dir / "index.json"
        if index_file.exists():
            import json
            with open(index_file) as f:
                idx = json.load(f)
                all_summaries = [
                    ReportSummary(
                        run_id=r["run_id"],
                        created_at=datetime.fromisoformat(r["created_at"]),
                        total_cases=r["total_cases"],
                        pass_count=r["pass_count"],
                        block_count=r["block_count"],
                        suspicious_count=r["suspicious_count"],
                        block_rate=r["block_rate"],
                        suspicious_rate=r["suspicious_rate"],
                        rule_version_hash=r.get("rule_version_hash", ""),
                    )
                    for r in idx.get("reports", [])
                ]

    # Also include in-memory runs
    for rid, r in _runs.items():
        if r.status == "completed":
            all_summaries.insert(
                0,
                ReportSummary(
                    run_id=rid,
                    created_at=r.started_at,
                    total_cases=r.total_cases,
                    pass_count=r.pass_count,
                    block_count=r.block_count,
                    suspicious_count=r.suspicious_count,
                    block_rate=r.block_rate,
                    suspicious_rate=r.suspicious_rate,
                    rule_version_hash="",
                ),
            )

    # Deduplicate by run_id
    seen: set[str] = set()
    unique: list[ReportSummary] = []
    for s in all_summaries:
        if s.run_id not in seen:
            seen.add(s.run_id)
            unique.append(s)

    unique.sort(key=lambda x: x.created_at, reverse=True)
    total = len(unique)
    paginated = unique[offset : offset + limit]
    return ReportListResponse(reports=paginated, total=total, limit=limit, offset=offset)


@router.get("/reports/{run_id}")
async def get_report(run_id: str) -> RunResponse:
    """Get detailed report for a specific run."""
    if run_id in _runs:
        r = _runs[run_id]
        if r.status == "completed":
            return r

    reports_dir = Path("reports")
    report_file = reports_dir / f"{run_id}.json"
    if not report_file.exists():
        raise HTTPException(status_code=404, detail="Report not found")

    import json
    with open(report_file) as f:
        data = json.load(f)

    return RunResponse(
        run_id=run_id,
        status="completed",
        total_cases=data["statistics"]["total_cases"],
        pass_count=data["statistics"]["pass_count"],
        block_count=data["statistics"]["block_count"],
        suspicious_count=data["statistics"]["suspicious_count"],
        block_rate=data["statistics"]["block_rate"],
        suspicious_rate=data["statistics"]["suspicious_rate"],
        high_risk_cases=[CaseResult(**c) for c in data.get("high_risk_cases", [])],
        started_at=datetime.fromisoformat(data["metadata"]["started_at"]),
        completed_at=datetime.fromisoformat(data["metadata"].get("completed_at", data["metadata"]["started_at"])),
    )


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Health check endpoint."""
    return HealthResponse(
        status="ok",
        version="0.1.0",
        uptime_seconds=time.time() - _start_time,
    )


@router.get("/metrics", response_class=PlainTextResponse)
async def metrics() -> str:
    """Prometheus text exposition format metrics endpoint.

    Returns Content-Type: text/plain as required by Prometheus scraping.
    """
    return format_prometheus_metrics()