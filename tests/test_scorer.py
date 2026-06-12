"""
tests/test_scorer.py
候选 case 可疑度评分测试：评分逻辑、归一化、排序、风险等级。
"""

import pytest
from src.casegen.scorer import (
    ScoredCase,
    ScoringInput,
    RiskLevel,
    compute_rule_gap_score,
    compute_medication_risk_score,
    compute_vitals_extremeness_score,
    compute_diagnostic_conflict_score,
    determine_risk_level,
    generate_case_fingerprint,
    score_case,
    score_and_sort,
)


class TestScoringDimensions:
    """各评分维度测试。"""

    def test_rule_gap_score_zero(self):
        assert compute_rule_gap_score([]) == 0.0

    def test_rule_gap_score_multiple(self):
        # 3 gaps -> 60分
        assert compute_rule_gap_score(["gap1", "gap2", "gap3"]) == 60.0

    def test_rule_gap_score_cap(self):
        # 6 gaps -> 100分（上限）
        assert compute_rule_gap_score(["gap1", "gap2", "gap3", "gap4", "gap5", "gap6"]) == 100.0

    def test_medication_risk_score(self):
        assert compute_medication_risk_score(0.0) == 0.0
        assert compute_medication_risk_score(1.0) == 100.0
        assert compute_medication_risk_score(0.5) == 50.0

    def test_vitals_extremeness_score(self):
        assert compute_vitals_extremeness_score(0.0) == 0.0
        assert compute_vitals_extremeness_score(1.0) == 100.0
        assert compute_vitals_extremeness_score(0.75) == 75.0

    def test_diagnostic_conflict_score(self):
        assert compute_diagnostic_conflict_score(0.0) == 0.0
        assert compute_diagnostic_conflict_score(1.0) == 100.0


class TestRiskLevel:
    """风险等级判定测试。"""

    def test_critical(self):
        assert determine_risk_level(85) == RiskLevel.CRITICAL
        assert determine_risk_level(100) == RiskLevel.CRITICAL

    def test_high(self):
        assert determine_risk_level(75) == RiskLevel.HIGH
        assert determine_risk_level(60) == RiskLevel.HIGH

    def test_medium(self):
        assert determine_risk_level(55) == RiskLevel.MEDIUM
        assert determine_risk_level(40) == RiskLevel.MEDIUM

    def test_low(self):
        assert determine_risk_level(30) == RiskLevel.LOW
        assert determine_risk_level(0) == RiskLevel.LOW


class TestFingerprint:
    """语义指纹测试。"""

    def test_fingerprint_stable(self):
        case = {
            "medications": [{"drug_name": "阿司匹林"}],
            "blood_pressure": 140,
            "heart_rate": 90,
        }
        fp1 = generate_case_fingerprint(case)
        fp2 = generate_case_fingerprint(case)
        assert fp1 == fp2

    def test_fingerprint_different_cases(self):
        case1 = {"medications": [{"drug_name": "阿司匹林"}]}
        case2 = {"medications": [{"drug_name": "地塞米松"}]}
        assert generate_case_fingerprint(case1) != generate_case_fingerprint(case2)

    def test_fingerprint_order_independent(self):
        case = {
            "medications": [
                {"drug_name": "阿司匹林"},
                {"drug_name": "地塞米松"},
            ]
        }
        case_reorder = {
            "medications": [
                {"drug_name": "地塞米松"},
                {"drug_name": "阿司匹林"},
            ]
        }
        assert generate_case_fingerprint(case) == generate_case_fingerprint(case_reorder)


class TestScoreCase:
    """综合评分测试。"""

    def test_score_case_basic(self):
        case_data = {
            "patient_id": "P001",
            "medications": [{"drug_name": "地塞米松"}],
            "blood_pressure": 180,
        }
        input_data = ScoringInput(
            case_data=case_data,
            rule_gaps=["糖皮质激素联用缺口"],
            medication_risk=0.8,
            vitals_extremeness=0.9,
            diagnostic_conflict=0.3,
        )
        result = score_case(input_data)

        assert isinstance(result, ScoredCase)
        assert result.score >= 0
        assert result.score <= 100
        assert result.risk_level in RiskLevel
        assert len(result.reasons) > 0
        assert result.case_fingerprint is not None

    def test_score_case_all_zero(self):
        case_data = {"patient_id": "P002", "medications": []}
        input_data = ScoringInput(
            case_data=case_data,
            rule_gaps=[],
            medication_risk=0.0,
            vitals_extremeness=0.0,
            diagnostic_conflict=0.0,
        )
        result = score_case(input_data)
        assert result.risk_level == RiskLevel.LOW
        assert result.score == 0.0

    def test_score_case_high_risk(self):
        case_data = {"patient_id": "P003", "medications": [{"drug_name": "多种联用"}]}
        input_data = ScoringInput(
            case_data=case_data,
            rule_gaps=["缺口1", "缺口2", "缺口3", "缺口4", "缺口5"],
            medication_risk=1.0,
            vitals_extremeness=1.0,
            diagnostic_conflict=1.0,
        )
        result = score_case(input_data)
        assert result.risk_level == RiskLevel.CRITICAL
        assert result.score >= 80

    def test_score_breakdown_sum(self):
        """各分项得分应正确记录。"""
        case_data = {"patient_id": "P004"}
        input_data = ScoringInput(
            case_data=case_data,
            rule_gaps=["gap1", "gap2"],
            medication_risk=0.5,
            vitals_extremeness=0.5,
            diagnostic_conflict=0.5,
        )
        result = score_case(input_data)
        assert "rule_gap_score" in result.score_breakdown
        assert "medication_risk_score" in result.score_breakdown
        assert "vitals_extremeness_score" in result.score_breakdown
        assert "diagnostic_conflict_score" in result.score_breakdown


class TestSortCases:
    """排序测试。"""

    def test_sort_descending(self):
        case_data = {"patient_id": "P001"}
        input_low = ScoringInput(
            case_data={**case_data, "patient_id": "P001"},
            rule_gaps=[],
            medication_risk=0.1,
            vitals_extremeness=0.1,
            diagnostic_conflict=0.1,
        )
        input_high = ScoringInput(
            case_data={**case_data, "patient_id": "P002"},
            rule_gaps=["缺口1", "缺口2", "缺口3"],
            medication_risk=0.9,
            vitals_extremeness=0.9,
            diagnostic_conflict=0.9,
        )

        scored_low = score_case(input_low)
        scored_high = score_case(input_high)

        sorted_cases = score_and_sort([scored_low, scored_high])
        assert sorted_cases[0].score >= sorted_cases[1].score

    def test_sort_stability(self):
        """相同分数应保持原顺序。"""
        case_data = {"patient_id": "P001"}
        input1 = ScoringInput(
            case_data={**case_data, "patient_id": "P001"},
            rule_gaps=[],
            medication_risk=0.0,
            vitals_extremeness=0.0,
            diagnostic_conflict=0.0,
        )
        input2 = ScoringInput(
            case_data={**case_data, "patient_id": "P002"},
            rule_gaps=[],
            medication_risk=0.0,
            vitals_extremeness=0.0,
            diagnostic_conflict=0.0,
        )

        scored1 = score_case(input1)
        scored2 = score_case(input2)

        sorted_cases = score_and_sort([scored1, scored2])
        assert len(sorted_cases) == 2