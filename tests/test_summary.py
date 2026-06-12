"""
tests/test_summary.py
report/summary.py 单元测试。
"""

from __future__ import annotations

import pytest

from src.report.summary import (
    ReportSummary,
    RiskTypeDistribution,
    RuleGapEntry,
    generate_summary,
    summary_to_dict,
    _infer_case_type,
    _build_risk_type_distribution,
    _build_rule_gaps,
    _build_summary_text,
    _compute_trend,
    CASE_TYPE_LABELS,
)
from src.report.aggregator import RunStatistics, HighRiskCase, CaseEvaluation
from src.casegen.evaluator import EvaluationResult


def _make_eval(
    case_id: str,
    result: EvaluationResult,
    confidence: float = 0.7,
    timeout: bool = False,
    reason_summary: str = "TestRule(block)",
) -> CaseEvaluation:
    """构造单条 CaseEvaluation（用于高风险 case）。"""
    ev = CaseEvaluation(
        case_id=case_id,
        result=result,
        confidence=confidence,
        reason_chain=[],
        timeout=timeout,
    )
    # 为 _build_rule_gaps 需要 reason_summary 属性
    ev.reason_summary = reason_summary
    return ev


def _make_hrc(
    case_id: str,
    confidence: float,
    reason_summary: str,
    timeout: bool = False,
) -> HighRiskCase:
    """构造 HighRiskCase。"""
    return HighRiskCase(
        case_id=case_id,
        result=EvaluationResult.SUSPICIOUS,
        confidence=confidence,
        reason_summary=reason_summary,
        triggered_rule_count=1,
        timeout=timeout,
    )


class TestInferCaseType:
    def test_from_case_id_medication(self):
        assert _infer_case_type("case_med_001") == "medication"
        assert _infer_case_type("drug_interaction_042") == "medication"

    def test_from_case_id_vitals(self):
        assert _infer_case_type("case_vitals_hr_high") == "vitals"
        assert _infer_case_type("lab_abnormal_003") == "vitals"

    def test_from_case_id_diagnostic(self):
        assert _infer_case_type("diag_conflict_010") == "diagnostic"
        assert _infer_case_type("diagnosis_conflict_005") == "diagnostic"

    def test_from_case_id_multi_condition(self):
        assert _infer_case_type("multi_cond_complex_001") == "multi_condition"
        assert _infer_case_type("complex_case_007") == "multi_condition"

    def test_unknown(self):
        assert _infer_case_type("case_xyz_001") == "unknown"


class TestRiskTypeDistribution:
    def test_to_dict(self):
        dist = RiskTypeDistribution(
            medication_count=3,
            vitals_count=2,
            diagnostic_count=1,
            multi_condition_count=0,
            unknown_count=4,
        )
        d = dist.to_dict()
        assert d["medication"] == 3
        assert d["vitals"] == 2
        assert d["diagnostic"] == 1
        assert d["multi_condition"] == 0
        assert d["unknown"] == 4

    def test_total(self):
        dist = RiskTypeDistribution(
            medication_count=5, vitals_count=3, diagnostic_count=2
        )
        assert dist.total == 10


class TestBuildRiskTypeDistribution:
    def test_counts_by_type(self):
        cases = [
            _make_hrc("case_med_001", 0.8, "MedRule(block)"),
            _make_hrc("case_med_002", 0.9, "MedRule(block)"),
            _make_hrc("case_vitals_001", 0.7, "VitalRule(block)"),
            _make_hrc("case_diag_001", 0.6, "DiagRule(block)"),
            _make_hrc("case_multi_001", 0.7, "MultiRule(block)"),
        ]
        dist = _build_risk_type_distribution(cases)
        assert dist.medication_count == 2
        assert dist.vitals_count == 1
        assert dist.diagnostic_count == 1
        assert dist.multi_condition_count == 1
        assert dist.unknown_count == 0


class TestBuildRuleGaps:
    def test_aggregation_by_rule_name(self):
        cases = [
            _make_hrc("med_001", 0.8, "GlucocorticoidRule(block)"),
            _make_hrc("med_002", 0.9, "GlucocorticoidRule(block)"),
            _make_hrc("vitals_001", 0.7, "BloodPressureRule(block)"),
        ]
        gaps = _build_rule_gaps(cases)
        assert len(gaps) == 2
        gaps.sort(key=lambda x: x.miss_count, reverse=True)
        assert gaps[0].rule_name == "GlucocorticoidRule"
        assert gaps[0].miss_count == 2
        assert gaps[1].rule_name == "BloodPressureRule"
        assert gaps[1].miss_count == 1

    def test_empty_cases(self):
        assert _build_rule_gaps([]) == []


class TestComputeTrend:
    def test_no_history(self):
        stats = RunStatistics(
            total_cases=100, pass_count=60, block_count=20,
            suspicious_count=20, pass_rate=0.6, block_rate=0.2,
            miss_rate=0.2, leakage_rate=0.4,
        )
        pd, bd, md = _compute_trend(stats, [])
        assert pd is None

    def test_with_history(self):
        current = RunStatistics(
            total_cases=100, pass_count=60, block_count=20,
            suspicious_count=20, pass_rate=0.6, block_rate=0.2,
            miss_rate=0.2, leakage_rate=0.4,
        )
        history = [
            RunStatistics(
                total_cases=100, pass_count=50, block_count=25,
                suspicious_count=25, pass_rate=0.5, block_rate=0.25,
                miss_rate=0.25, leakage_rate=0.5,
            ),
            RunStatistics(
                total_cases=100, pass_count=70, block_count=15,
                suspicious_count=15, pass_rate=0.7, block_rate=0.15,
                miss_rate=0.15, leakage_rate=0.3,
            ),
        ]
        pd, bd, md = _compute_trend(current, history)
        # avg history pass_rate = (0.5+0.7)/2 = 0.6
        assert pd == pytest.approx(0.0, abs=1e-3)
        # avg history block_rate = (0.25+0.15)/2 = 0.2
        assert bd == pytest.approx(0.0, abs=1e-3)
        # avg history miss_rate = (0.25+0.15)/2 = 0.2
        assert md == pytest.approx(0.0, abs=1e-3)


class TestBuildSummaryText:
    def test_basic_text(self):
        stats = RunStatistics(
            total_cases=50, pass_count=30, block_count=10,
            suspicious_count=10, pass_rate=0.6, block_rate=0.2,
            miss_rate=0.2, leakage_rate=0.4,
        )
        dist = RiskTypeDistribution(
            medication_count=3, vitals_count=2, diagnostic_count=1,
            multi_condition_count=1, unknown_count=0,
        )
        gaps = [
            RuleGapEntry(rule_name="GlucocorticoidRule", miss_count=5),
            RuleGapEntry(rule_name="BloodPressureRule", miss_count=3),
        ]
        text = _build_summary_text(stats, dist, gaps)
        assert "50" in text
        assert "30" in text
        assert "60.0%" in text
        assert "高风险" in text
        assert "GlucocorticoidRule" in text


class TestGenerateSummary:
    def test_full_summary(self):
        current = RunStatistics(
            total_cases=100, pass_count=60, block_count=25,
            suspicious_count=15, pass_rate=0.6, block_rate=0.25,
            miss_rate=0.15, leakage_rate=0.4,
        )
        history = [
            RunStatistics(
                total_cases=100, pass_count=50, block_count=30,
                suspicious_count=20, pass_rate=0.5, block_rate=0.3,
                miss_rate=0.2, leakage_rate=0.5,
            ),
        ]
        summary = generate_summary(current, history)

        assert isinstance(summary, ReportSummary)
        assert summary.current.total_cases == 100
        assert summary.pass_rate_vs_history == pytest.approx(0.1, abs=1e-3)
        assert len(summary.rule_gaps) == 0  # no high_risk_cases set

    def test_empty_stats(self):
        stats = RunStatistics()
        summary = generate_summary(stats)
        assert summary.current.total_cases == 0
        assert summary.risk_type_distribution.total == 0


class TestSummaryToDict:
    def test_serializes_correctly(self):
        current = RunStatistics(
            total_cases=50, pass_count=30, block_count=10,
            suspicious_count=10, pass_rate=0.6, block_rate=0.2,
            miss_rate=0.2, leakage_rate=0.4,
        )
        summary = generate_summary(current)
        d = summary_to_dict(summary)

        assert d["total_cases"] == 50
        assert d["pass_count"] == 30
        assert d["block_count"] == 10
        assert d["suspicious_count"] == 10
        assert d["pass_rate"] == 0.6
        assert "risk_type_distribution" in d
        assert "summary_text" in d
        assert "trend_vs_history" in d
        assert d["trend_vs_history"]["pass_rate_delta"] is None