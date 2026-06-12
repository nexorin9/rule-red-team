"""Pydantic models for API request/response."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class RunStrategy(str, Enum):
    MEDICATION = "medication"
    VITALS = "vitals"
    DIAGNOSTIC = "diagnostic"
    MULTI_CONDITION = "multi_condition"
    ALL = "all"


class RunRequest(BaseModel):
    rules_dir: str = Field(default="rules", description="规则文件目录路径")
    config_path: Optional[str] = Field(default=None, description="配置文件路径")
    strategy: RunStrategy = Field(default=RunStrategy.ALL, description="对抗 case 生成策略")
    max_cases: int = Field(default=50, ge=1, le=500, description="最大生成 case 数")
    baseline: bool = Field(default=False, description="是否同时运行 baseline 对比")


class CaseResult(BaseModel):
    case_id: str
    input_data: dict[str, Any]
    evaluation: str  # pass | block | suspicious
    triggered_rules: list[str] = Field(default_factory=list)
    suspicious_chain: Optional[str] = None
    score: Optional[float] = None


class RunResponse(BaseModel):
    run_id: str
    status: str  # running | completed | failed
    total_cases: int
    pass_count: int
    block_count: int
    suspicious_count: int
    block_rate: float
    suspicious_rate: float
    high_risk_cases: list[CaseResult] = Field(default_factory=list)
    started_at: datetime
    completed_at: Optional[datetime] = None


class ReportSummary(BaseModel):
    run_id: str
    created_at: datetime
    total_cases: int
    pass_count: int
    block_count: int
    suspicious_count: int
    block_rate: float
    suspicious_rate: float
    rule_version_hash: str


class ReportListResponse(BaseModel):
    reports: list[ReportSummary]
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: str
    version: str
    uptime_seconds: float


class MetricsDataPoint(BaseModel):
    metric: str
    value: float
    timestamp: datetime


class MetricsResponse(BaseModel):
    case_generated_total: int
    engine_execution_seconds_sum: float
    api_request_seconds_sum: float
    datapoints: list[MetricsDataPoint]