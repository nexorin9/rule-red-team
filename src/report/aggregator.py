"""
report/aggregator.py
统计聚合器：拦截率/漏拦截率统计，高风险 case 列表识别。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..casegen.evaluator import CaseEvaluation, EvaluationResult


@dataclass
class HighRiskCase:
    """高风险 case 详情（用于报告）"""
    case_id: str
    result: EvaluationResult
    confidence: float
    reason_summary: str  # 可疑原因简述
    triggered_rule_count: int
    timeout: bool = False
    risk_flags: list[str] = field(default_factory=list)


@dataclass
class RunStatistics:
    """本次红队运行统计聚合结果"""
    total_cases: int = 0
    pass_count: int = 0
    block_count: int = 0
    suspicious_count: int = 0

    # 率指标
    pass_rate: float = 0.0   # pass_count / total_cases
    block_rate: float = 0.0  # block_count / total_cases
    miss_rate: float = 0.0   # suspicious_count / total_cases

    # 拦截率（block + suspicious 合计为"未被正确拦截"）
    leakage_rate: float = 0.0  # (block_count + suspicious_count) / total_cases

    # 高风险 case 列表
    high_risk_cases: list[HighRiskCase] = field(default_factory=list)

    # 按风险等级分布（来自 case 原始评分，仅当传入 scored_cases 时填充）
    risk_level_distribution: dict[str, int] = field(default_factory=dict)

    # 超时 case 数
    timeout_count: int = 0


def aggregate_statistics(
    evaluations: list[CaseEvaluation],
    high_risk_confidence_threshold: float = 0.6,
) -> RunStatistics:
    """
    将多条 case 评估结果聚合为统计指标。

    Args:
        evaluations: CaseEvaluation 列表
        high_risk_confidence_threshold: 高风险 confidence 阈值（默认 0.6）

    Returns:
        RunStatistics 对象
    """
    if not evaluations:
        return RunStatistics()

    total = len(evaluations)

    pass_count = sum(1 for e in evaluations if e.is_pass())
    block_count = sum(1 for e in evaluations if e.is_blocked())
    suspicious_count = sum(1 for e in evaluations if e.is_suspicious())
    timeout_count = sum(1 for e in evaluations if e.timeout)

    # 率计算（除以零保护）
    pass_rate = pass_count / total if total > 0 else 0.0
    block_rate = block_count / total if total > 0 else 0.0
    miss_rate = suspicious_count / total if total > 0 else 0.0
    leakage_rate = (block_count + suspicious_count) / total if total > 0 else 0.0

    # 高风险 case 识别逻辑：
    # 1. suspicious + confidence >= threshold → 漏拦截风险
    # 2. suspicious + timeout → 超时不明确
    # 3. suspicious + 原因链中含冲突规则（同一 case 触发多条相斥规则）
    high_risk_cases: list[HighRiskCase] = []

    for ev in evaluations:
        if not ev.is_suspicious():
            continue

        risk_flags: list[str] = []

        # 规则1：suspicious + 高 confidence → 漏拦截
        if ev.confidence >= high_risk_confidence_threshold:
            risk_flags.append("high_confidence_suspicious")

        # 规则2：超时 case
        if ev.timeout:
            risk_flags.append("timeout")

        # 规则3：原因链中有冲突（多条规则被触发）
        if len(ev.reason_chain) > 1:
            risk_flags.append("multi_rule_triggered")

        high_risk_cases.append(
            HighRiskCase(
                case_id=ev.case_id,
                result=ev.result,
                confidence=ev.confidence,
                reason_summary=_build_reason_summary(ev.reason_chain),
                triggered_rule_count=len(ev.reason_chain),
                timeout=ev.timeout,
                risk_flags=risk_flags,
            )
        )

    # 按 confidence 降序排列高风险 case
    high_risk_cases.sort(key=lambda x: x.confidence, reverse=True)

    stats = RunStatistics(
        total_cases=total,
        pass_count=pass_count,
        block_count=block_count,
        suspicious_count=suspicious_count,
        pass_rate=round(pass_rate, 4),
        block_rate=round(block_rate, 4),
        miss_rate=round(miss_rate, 4),
        leakage_rate=round(leakage_rate, 4),
        high_risk_cases=high_risk_cases,
        timeout_count=timeout_count,
    )

    return stats


def _build_reason_summary(reason_chain: list) -> str:
    """从原因链构建简短摘要。"""
    if not reason_chain:
        return "无触发规则"

    summaries = []
    for r in reason_chain[:3]:  # 最多取前3条
        rule_name = r.rule_name if hasattr(r, "rule_name") else str(r.get("rule_name", ""))
        action = r.action if hasattr(r, "action") else str(r.get("action", ""))
        summaries.append(f"{rule_name}({action})")

    extra = f" 等{len(reason_chain)}条规则" if len(reason_chain) > 3 else ""
    return "; ".join(summaries) + extra


def aggregate_with_risk_levels(
    evaluations: list[CaseEvaluation],
    scored_cases: Optional[list] = None,  # ScoredCase list from scorer.py
    high_risk_confidence_threshold: float = 0.6,
) -> RunStatistics:
    """
    带风险等级分布的聚合（当传入 ScoredCase 列表时可填充 risk_level_distribution）。

    Args:
        evaluations: CaseEvaluation 列表
        scored_cases: 可选，带评分的 ScoredCase 列表（来自 scorer.py）
        high_risk_confidence_threshold: 高风险 confidence 阈值
    """
    stats = aggregate_statistics(evaluations, high_risk_confidence_threshold)

    if scored_cases:
        # 风险等级分布统计
        from ..casegen.scorer import RiskLevel
        distribution: dict[str, int] = {k.value: 0 for k in RiskLevel}
        for sc in scored_cases:
            if hasattr(sc, "risk_level"):
                distribution[sc.risk_level.value] = distribution.get(sc.risk_level.value, 0) + 1
        stats.risk_level_distribution = distribution

    return stats