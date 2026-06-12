"""
report/summary.py
报告统计摘要：pass/fail 率趋势、高风险类型分布、规则缺口分布、摘要文本。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .aggregator import RunStatistics, HighRiskCase


# 按 case 类型分类的标签
CASE_TYPE_LABELS: dict[str, str] = {
    "medication": "用药类",
    "vitals": "体征类",
    "diagnostic": "诊断类",
    "multi_condition": "多条件类",
    "unknown": "未知类",
}


@dataclass
class RiskTypeDistribution:
    """高风险类型分布"""
    medication_count: int = 0
    vitals_count: int = 0
    diagnostic_count: int = 0
    multi_condition_count: int = 0
    unknown_count: int = 0

    @property
    def total(self) -> int:
        return (
            self.medication_count
            + self.vitals_count
            + self.diagnostic_count
            + self.multi_condition_count
            + self.unknown_count
        )

    def to_dict(self) -> dict[str, int]:
        return {
            "medication": self.medication_count,
            "vitals": self.vitals_count,
            "diagnostic": self.diagnostic_count,
            "multi_condition": self.multi_condition_count,
            "unknown": self.unknown_count,
        }


@dataclass
class RuleGapEntry:
    """规则缺口条目"""
    rule_name: str
    miss_count: int = 0
    miss_rate: float = 0.0
    affected_case_types: dict[str, int] = field(default_factory=dict)


@dataclass
class ReportSummary:
    """
    报告统计摘要（供 API 快速响应）。
    """
    # 本次运行统计
    current: RunStatistics

    # 高风险类型分布
    risk_type_distribution: RiskTypeDistribution = field(
        default_factory=RiskTypeDistribution
    )

    # 规则缺口分布（按规则名聚合漏拦截次数）
    rule_gaps: list[RuleGapEntry] = field(default_factory=list)

    # 摘要文本（可读行）
    summary_text: str = ""

    # 本次 vs 历史平均（趋势）
    pass_rate_vs_history: Optional[float] = None  # delta = current - history
    block_rate_vs_history: Optional[float] = None
    miss_rate_vs_history: Optional[float] = None


def _infer_case_type(case_id: str, tags: Optional[list[str]] = None) -> str:
    """从 case_id 或 tags 推断 case 类型标签。"""
    if tags:
        for t in tags:
            if t in CASE_TYPE_LABELS:
                return t
    # 从 case_id 推断
    lower = case_id.lower()
    if "med" in lower or "medication" in lower or "drug" in lower:
        return "medication"
    if "vital" in lower or "vitals" in lower or "lab" in lower:
        return "vitals"
    if "diag" in lower or "diagnos" in lower:
        return "diagnostic"
    if "multi" in lower or "complex" in lower:
        return "multi_condition"
    return "unknown"


def _build_risk_type_distribution(
    high_risk_cases: list[HighRiskCase],
) -> RiskTypeDistribution:
    """从高风险 case 列表构建类型分布。"""
    dist = RiskTypeDistribution()
    for case in high_risk_cases:
        case_type = _infer_case_type(case.case_id)
        if case_type == "medication":
            dist.medication_count += 1
        elif case_type == "vitals":
            dist.vitals_count += 1
        elif case_type == "diagnostic":
            dist.diagnostic_count += 1
        elif case_type == "multi_condition":
            dist.multi_condition_count += 1
        else:
            dist.unknown_count += 1
    return dist


def _extract_rule_names(reason_summary: str) -> list[str]:
    """
    从 reason_summary 字符串中提取规则名列表。
    格式示例：'GlucocorticoidRule(block); BloodPressureRule(allow)'
    """
    names = []
    for part in reason_summary.split(";"):
        part = part.strip()
        if not part:
            continue
        # 取括号前内容为规则名
        rule_name = part.split("(")[0].strip()
        if rule_name and rule_name != "无触发规则":
            names.append(rule_name)
    return names


def _build_rule_gaps(
    high_risk_cases: list[HighRiskCase],
) -> list[RuleGapEntry]:
    """
    从高风险 case 的 reason_summary 提取规则名，聚合漏拦截次数。
    返回按 miss_count 降序排列的 RuleGapEntry 列表。
    """
    gap_map: dict[str, dict] = {}

    for case in high_risk_cases:
        case_type = _infer_case_type(case.case_id)
        rule_names = _extract_rule_names(case.reason_summary)

        for rule_name in rule_names:
            if rule_name not in gap_map:
                gap_map[rule_name] = {
                    "rule_name": rule_name,
                    "miss_count": 0,
                    "affected_case_types": {},
                }
            gap_map[rule_name]["miss_count"] += 1
            gap_map[rule_name]["affected_case_types"][case_type] = (
                gap_map[rule_name]["affected_case_types"].get(case_type, 0) + 1
            )

    gaps = [
        RuleGapEntry(
            rule_name=info["rule_name"],
            miss_count=info["miss_count"],
            affected_case_types=info["affected_case_types"],
        )
        for info in gap_map.values()
    ]
    gaps.sort(key=lambda x: x.miss_count, reverse=True)
    return gaps


def _compute_trend(
    current: RunStatistics,
    history: list[RunStatistics],
) -> tuple[Optional[float], Optional[float], Optional[float]]:
    """计算本次 vs 历史平均的 pass/block/miss 率差值。"""
    if not history:
        return None, None, None

    n = len(history)
    hist_pass = sum(s.pass_rate for s in history) / n
    hist_block = sum(s.block_rate for s in history) / n
    hist_miss = sum(s.miss_rate for s in history) / n

    return (
        round(current.pass_rate - hist_pass, 4),
        round(current.block_rate - hist_block, 4),
        round(current.miss_rate - hist_miss, 4),
    )


def _build_summary_text(
    stats: RunStatistics,
    risk_dist: RiskTypeDistribution,
    rule_gaps: list[RuleGapEntry],
) -> str:
    """生成可读的摘要文本（单行/多行）。"""
    lines = [
        f"共检测 {stats.total_cases} 条对抗 case，"
        f"通过 {stats.pass_count} 条（{stats.pass_rate:.1%}），"
        f"拦截 {stats.block_count} 条（{stats.block_rate:.1%}），"
        f"可疑/漏拦截 {stats.suspicious_count} 条（{stats.miss_rate:.1%}）。",
    ]

    if risk_dist.total > 0:
        type_parts = []
        for label_key, count in [
            ("medication", risk_dist.medication_count),
            ("vitals", risk_dist.vitals_count),
            ("diagnostic", risk_dist.diagnostic_count),
            ("multi_condition", risk_dist.multi_condition_count),
        ]:
            if count > 0:
                type_parts.append(
                    f"{CASE_TYPE_LABELS[label_key]}{count}条"
                )
        if type_parts:
            lines.append(
                f"高风险 case 共 {risk_dist.total} 条，类型分布：{'、'.join(type_parts)}。"
            )

    if rule_gaps:
        top3 = rule_gaps[:3]
        gap_parts = [
            f"{g.rule_name}(漏{g.miss_count}次)" for g in top3
        ]
        lines.append(
            f"规则缺口（漏拦截）主要集中在：{'；'.join(gap_parts)}。"
        )

    return "\n".join(lines)


def generate_summary(
    current: RunStatistics,
    history: Optional[list[RunStatistics]] = None,
) -> ReportSummary:
    """
    从 RunStatistics 生成完整报告摘要。

    Args:
        current: 本次运行统计结果
        history: 可选，历史 RunStatistics 列表（用于趋势计算）

    Returns:
        ReportSummary 对象
    """
    risk_dist = _build_risk_type_distribution(current.high_risk_cases)
    rule_gaps = _build_rule_gaps(current.high_risk_cases)
    pass_delta, block_delta, miss_delta = _compute_trend(current, history or [])

    summary_text = _build_summary_text(current, risk_dist, rule_gaps)

    return ReportSummary(
        current=current,
        risk_type_distribution=risk_dist,
        rule_gaps=rule_gaps,
        summary_text=summary_text,
        pass_rate_vs_history=pass_delta,
        block_rate_vs_history=block_delta,
        miss_rate_vs_history=miss_delta,
    )


def summary_to_dict(summary: ReportSummary) -> dict:
    """将 ReportSummary 序列化为字典（供 JSON API 使用）。"""
    return {
        "total_cases": summary.current.total_cases,
        "pass_count": summary.current.pass_count,
        "block_count": summary.current.block_count,
        "suspicious_count": summary.current.suspicious_count,
        "pass_rate": summary.current.pass_rate,
        "block_rate": summary.current.block_rate,
        "miss_rate": summary.current.miss_rate,
        "leakage_rate": summary.current.leakage_rate,
        "timeout_count": summary.current.timeout_count,
        "high_risk_count": len(summary.current.high_risk_cases),
        "risk_type_distribution": summary.risk_type_distribution.to_dict(),
        "rule_gaps": [
            {
                "rule_name": g.rule_name,
                "miss_count": g.miss_count,
                "affected_case_types": g.affected_case_types,
            }
            for g in summary.rule_gaps
        ],
        "summary_text": summary.summary_text,
        "trend_vs_history": {
            "pass_rate_delta": summary.pass_rate_vs_history,
            "block_rate_delta": summary.block_rate_vs_history,
            "miss_rate_delta": summary.miss_rate_vs_history,
        },
    }