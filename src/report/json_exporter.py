"""
report/json_exporter.py
JSON 结构化导出：将聚合结果导出为 reports/<run_id>.json（含时间戳、规则版本、case 统计、高风险 case 列表、可疑原因链）。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..casegen.versioning import load_snapshot, snapshot_rules
from .aggregator import RunStatistics, aggregate_statistics
from ..casegen.evaluator import CaseEvaluation


# ---------------------------------------------------------------------------
# JSON Schema types
# ---------------------------------------------------------------------------

REPORT_JSON_VERSION = "1.0"


def build_report_metadata(
    run_id: str,
    rules_dir: str | Path,
    output_dir: str | Path,
    include_version: bool = True,
) -> dict[str, Any]:
    """
    构建报告元数据。

    Args:
        run_id: 本次运行 ID
        rules_dir: 规则文件目录
        output_dir: 报告输出目录
        include_version: 是否包含规则版本快照
    """
    meta: dict[str, Any] = {
        "report_version": REPORT_JSON_VERSION,
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rules_dir": str(rules_dir),
    }

    if include_version:
        snap = snapshot_rules(rules_dir, run_id)
        meta["rule_version"] = snap
        meta["rule_version_hash"] = snap.get("overall_hash", "")

    return meta


def build_statistics_node(stats: RunStatistics) -> dict[str, Any]:
    """
    将 RunStatistics 转为 JSON 可序列化的 dict。
    """
    high_risk_cases = []
    for hr in stats.high_risk_cases:
        high_risk_cases.append(
            {
                "case_id": hr.case_id,
                "result": hr.result.value if hasattr(hr.result, "value") else str(hr.result),
                "confidence": hr.confidence,
                "reason_summary": hr.reason_summary,
                "triggered_rule_count": hr.triggered_rule_count,
                "timeout": hr.timeout,
                "risk_flags": hr.risk_flags,
            }
        )

    return {
        "total_cases": stats.total_cases,
        "pass_count": stats.pass_count,
        "block_count": stats.block_count,
        "suspicious_count": stats.suspicious_count,
        "pass_rate": stats.pass_rate,
        "block_rate": stats.block_rate,
        "miss_rate": stats.miss_rate,
        "leakage_rate": stats.leakage_rate,
        "high_risk_cases": high_risk_cases,
        "high_risk_count": len(high_risk_cases),
        "risk_level_distribution": stats.risk_level_distribution,
        "timeout_count": stats.timeout_count,
    }


def build_suspicious_chain(evaluations: list[CaseEvaluation]) -> list[dict[str, Any]]:
    """
    为每个 suspicious case 构建可疑原因链。
    """
    chains: list[dict[str, Any]] = []
    for ev in evaluations:
        if not ev.is_suspicious():
            continue

        rule_triggers = []
        for r in ev.reason_chain:
            entry: dict[str, Any] = {}
            if hasattr(r, "rule_name"):
                entry["rule_name"] = r.rule_name
            if hasattr(r, "action"):
                entry["action"] = r.action
            if hasattr(r, "condition"):
                entry["condition"] = str(r.condition)
            if hasattr(r, "severity"):
                entry["severity"] = r.severity if hasattr(r.severity, "value") else r.severity
            rule_triggers.append(entry)

        chains.append(
            {
                "case_id": ev.case_id,
                "result": ev.result.value if hasattr(ev.result, "value") else str(ev.result),
                "confidence": ev.confidence,
                "timeout": ev.timeout,
                "rule_triggers": rule_triggers,
                "rule_count": len(rule_triggers),
            }
        )
    return chains


def export_json(
    evaluations: list[CaseEvaluation],
    run_id: str,
    rules_dir: str | Path,
    output_dir: str | Path,
    scored_cases: Optional[list] = None,
    high_risk_confidence_threshold: float = 0.6,
) -> Path:
    """
    将评估结果导出为 JSON 报告文件。

    Args:
        evaluations: CaseEvaluation 列表
        run_id: 本次运行 ID
        rules_dir: 规则文件目录
        output_dir: 报告输出目录（reports/）
        scored_cases: 可选，带评分的 ScoredCase 列表（来自 scorer.py）
        high_risk_confidence_threshold: 高风险 confidence 阈值

    Returns:
        写入的 JSON 文件路径
    """
    output_dir = Path(output_dir)
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # 1. 元数据
    metadata = build_report_metadata(run_id, rules_dir, output_dir)

    # 2. 统计聚合
    stats = aggregate_statistics(evaluations, high_risk_confidence_threshold)
    if scored_cases:
        from .aggregator import aggregate_with_risk_levels
        stats = aggregate_with_risk_levels(evaluations, scored_cases, high_risk_confidence_threshold)

    statistics = build_statistics_node(stats)

    # 3. 可疑原因链
    suspicious_chains = build_suspicious_chain(evaluations)

    # 4. 组装完整报告
    report: dict[str, Any] = {
        "metadata": metadata,
        "statistics": statistics,
        "suspicious_chains": suspicious_chains,
    }

    # 5. 写入文件
    out_path = run_dir / f"{run_id}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    return out_path


def update_report_index(output_dir: str | Path, run_id: str, metadata: dict[str, Any]) -> None:
    """
    更新 reports/index.json 索引，追加本次运行条目。
    """
    output_dir = Path(output_dir)
    index_path = output_dir / "index.json"

    index: dict[str, Any] = {"runs": []}
    if index_path.exists():
        try:
            with open(index_path, encoding="utf-8") as f:
                index = json.load(f)
        except Exception:
            index = {"runs": []}

    # 追加新条目
    index["runs"].append({
        "run_id": run_id,
        "generated_at": metadata.get("generated_at", ""),
        "rule_version_hash": metadata.get("rule_version_hash", ""),
        "report_file": f"{run_id}/{run_id}.json",
    })

    # 按时间降序
    index["runs"].sort(key=lambda x: x.get("generated_at", ""), reverse=True)

    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)