"""
casegen/scorer.py
候选 case 可疑度评分：基于规则覆盖缺口、用药组合风险度、体征极端程度综合打分，排序后优先送入回放引擎。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class ScoredCase:
    """带评分的候选 case。"""
    case_data: dict[str, Any]           # 原始 case 数据
    score: float                        # 0-100 综合评分
    risk_level: RiskLevel               # 风险等级
    score_breakdown: dict[str, float]  # 各维度分项得分
    reasons: list[str]                  # 评分原因链
    case_fingerprint: str               # 语义指纹（用于去重）


@dataclass
class ScoringInput:
    """评分输入结构。"""
    case_data: dict[str, Any]          # 候选 case 数据
    rule_gaps: list[str]                # 该 case 触发的规则覆盖缺口
    medication_risk: float             # 用药组合风险度 0-1
    vitals_extremeness: float          # 体征极端程度 0-1
    diagnostic_conflict: float          # 诊断冲突程度 0-1


# 各维度权重配置
WEIGHTS = {
    "rule_gap": 0.35,       # 规则覆盖缺口权重
    "medication_risk": 0.30, # 用药组合风险度权重
    "vitals_extremeness": 0.20,  # 体征极端程度权重
    "diagnostic_conflict": 0.15,  # 诊断冲突程度权重
}


def normalize_score(raw: float, min_val: float = 0.0, max_val: float = 1.0) -> float:
    """将原始分数归一化到 0-100。"""
    if max_val == min_val:
        return 50.0
    normalized = (raw - min_val) / (max_val - min_val)
    return max(0.0, min(100.0, normalized * 100.0))


def compute_rule_gap_score(gaps: list[str]) -> float:
    """规则覆盖缺口评分：无缺口=0，缺口越多分数越高。"""
    if not gaps:
        return 0.0
    # 每个缺口基础分 20，上限 100
    return min(100.0, len(gaps) * 20.0)


def compute_medication_risk_score(risk: float) -> float:
    """用药风险评分：直接映射 0-1 -> 0-100。"""
    return normalize_score(risk, 0.0, 1.0)


def compute_vitals_extremeness_score(extremeness: float) -> float:
    """体征极端程度评分：直接映射 0-1 -> 0-100。"""
    return normalize_score(extremeness, 0.0, 1.0)


def compute_diagnostic_conflict_score(conflict: float) -> float:
    """诊断冲突评分：直接映射 0-1 -> 0-100。"""
    return normalize_score(conflict, 0.0, 1.0)


def determine_risk_level(score: float) -> RiskLevel:
    """根据综合评分确定风险等级。"""
    if score >= 80:
        return RiskLevel.CRITICAL
    elif score >= 60:
        return RiskLevel.HIGH
    elif score >= 40:
        return RiskLevel.MEDIUM
    else:
        return RiskLevel.LOW


def generate_case_fingerprint(case_data: dict[str, Any]) -> str:
    """生成 case 语义指纹：基于用药组合+体征组合的归一化表示。"""
    # 提取关键字段并归一化
    medications = sorted([m.get("drug_code", "") or m.get("drug_name", "") for m in case_data.get("medications", [])])
    vitals = {}
    for key in ["blood_pressure", "heart_rate", "temperature", "spo2", "blood_glucose"]:
        if key in case_data:
            vitals[key] = round(case_data[key], 2)

    fingerprint_data = {
        "medications": medications,
        "vitals": vitals,
        "primary_diagnosis": case_data.get("primary_diagnosis", ""),
    }
    fingerprint_str = json.dumps(fingerprint_data, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(fingerprint_str.encode("utf-8")).hexdigest()[:16]


def generate_reasons(
    gaps: list[str],
    med_risk: float,
    vitals_ext: float,
    diag_conflict: float,
) -> list[str]:
    """生成评分原因链。"""
    reasons = []
    if gaps:
        reasons.append(f"规则覆盖缺口：{len(gaps)}处（{'; '.join(gaps[:3])}{'...' if len(gaps) > 3 else ''}）")
    if med_risk >= 0.7:
        reasons.append(f"高用药组合风险（{med_risk:.2f}）")
    elif med_risk >= 0.4:
        reasons.append(f"中等用药组合风险（{med_risk:.2f}）")
    if vitals_ext >= 0.8:
        reasons.append(f"体征极度极端（{vitals_ext:.2f}）")
    elif vitals_ext >= 0.5:
        reasons.append(f"体征较极端（{vitals_ext:.2f}）")
    if diag_conflict >= 0.6:
        reasons.append(f"诊断冲突明显（{diag_conflict:.2f}）")
    if not reasons:
        reasons.append("综合评分中低风险")
    return reasons


def score_case(input_data: ScoringInput) -> ScoredCase:
    """
    对单个候选 case 进行可疑度评分。

    Args:
        input_data: ScoringInput，包含 case 数据及各维度风险值

    Returns:
        ScoredCase：含综合评分、风险等级、分项得分、原因链、语义指纹
    """
    case_data = input_data.case_data
    gaps = input_data.rule_gaps or []
    med_risk = input_data.medication_risk
    vitals_ext = input_data.vitals_extremeness
    diag_conflict = input_data.diagnostic_conflict

    # 计算各维度分项得分
    rule_gap_score = compute_rule_gap_score(gaps)
    med_risk_score = compute_medication_risk_score(med_risk)
    vitals_score = compute_vitals_extremeness_score(vitals_ext)
    diag_score = compute_diagnostic_conflict_score(diag_conflict)

    # 综合评分
    total_score = (
        rule_gap_score * WEIGHTS["rule_gap"]
        + med_risk_score * WEIGHTS["medication_risk"]
        + vitals_score * WEIGHTS["vitals_extremeness"]
        + diag_score * WEIGHTS["diagnostic_conflict"]
    )

    score_breakdown = {
        "rule_gap_score": round(rule_gap_score, 2),
        "medication_risk_score": round(med_risk_score, 2),
        "vitals_extremeness_score": round(vitals_score, 2),
        "diagnostic_conflict_score": round(diag_score, 2),
    }

    risk_level = determine_risk_level(total_score)
    reasons = generate_reasons(gaps, med_risk, vitals_ext, diag_conflict)
    fingerprint = generate_case_fingerprint(case_data)

    return ScoredCase(
        case_data=case_data,
        score=round(total_score, 2),
        risk_level=risk_level,
        score_breakdown=score_breakdown,
        reasons=reasons,
        case_fingerprint=fingerprint,
    )


def score_and_sort(cases: list[ScoredCase]) -> list[ScoredCase]:
    """
    对候选 case 列表按可疑度降序排序。

    高分优先进入回放引擎。
    """
    return sorted(cases, key=lambda x: x.score, reverse=True)