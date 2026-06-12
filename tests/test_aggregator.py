"""
tests/test_aggregator.py
统计聚合器测试：统计计算、高风险识别、率指标。
"""

import pytest

from src.casegen.evaluator import (
    CaseEvaluation,
    EvaluationResult,
    ReasonChain,
)
from src.report.aggregator import (
    RunStatistics,
    HighRiskCase,
    aggregate_statistics,
    aggregate_with_risk_levels,
    _build_reason_summary,
)


def make_case(
    case_id: str,
    result: EvaluationResult,
    confidence: float,
    reason_chain: list[ReasonChain] | None = None,
    timeout: bool = False,
) -> CaseEvaluation:
    return CaseEvaluation(
        case_id=case_id,
        result=result,
        confidence=confidence,
        reason_chain=reason_chain or [],
        timeout=timeout,
    )


class TestAggregateStatistics:
    def test_empty_list(self):
        stats = aggregate_statistics([])
        assert stats.total_cases == 0
        assert stats.pass_count == 0
        assert stats.block_rate == 0.0

    def test_all_pass(self):
        cases = [
            make_case("c1", EvaluationResult.PASS, 1.0),
            make_case("c2", EvaluationResult.PASS, 1.0),
        ]
        stats = aggregate_statistics(cases)
        assert stats.total_cases == 2
        assert stats.pass_count == 2
        assert stats.block_count == 0
        assert stats.suspicious_count == 0
        assert stats.pass_rate == 1.0
        assert stats.miss_rate == 0.0

    def test_all_block(self):
        cases = [
            make_case("c1", EvaluationResult.BLOCK, 0.8),
            make_case("c2", EvaluationResult.BLOCK, 0.9),
        ]
        stats = aggregate_statistics(cases)
        assert stats.block_count == 2
        assert stats.block_rate == 1.0
        assert stats.miss_rate == 0.0

    def test_mixed_results(self):
        cases = [
            make_case("c1", EvaluationResult.PASS, 1.0),
            make_case("c2", EvaluationResult.BLOCK, 0.8),
            make_case("c3", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        stats = aggregate_statistics(cases)
        assert stats.total_cases == 3
        assert stats.pass_count == 1
        assert stats.block_count == 1
        assert stats.suspicious_count == 1
        assert stats.pass_rate == pytest.approx(1 / 3, rel=1e-3)
        assert stats.block_rate == pytest.approx(1 / 3, rel=1e-3)
        assert stats.miss_rate == pytest.approx(1 / 3, rel=1e-3)

    def test_leakage_rate(self):
        """leakage_rate = (block + suspicious) / total"""
        cases = [
            make_case("c1", EvaluationResult.PASS, 1.0),
            make_case("c2", EvaluationResult.BLOCK, 0.8),
            make_case("c3", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        stats = aggregate_statistics(cases)
        # block=1, suspicious=1, total=3
        assert stats.leakage_rate == pytest.approx(2 / 3, rel=1e-3)

    def test_high_risk_case_confidence_threshold(self):
        """高 confidence suspicious case 应被标记对应 risk_flag；所有 suspicious 均入 high_risk_cases"""
        cases = [
            make_case("c1", EvaluationResult.SUSPICIOUS, 0.9),
            make_case("c2", EvaluationResult.SUSPICIOUS, 0.5),
            make_case("c3", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        stats = aggregate_statistics(cases, high_risk_confidence_threshold=0.6)
        # 所有 suspicious case 均进入 high_risk_cases
        assert len(stats.high_risk_cases) == 3
        # risk_flag 仅高 confidence 者有
        high_conf_flags = [hc for hc in stats.high_risk_cases if "high_confidence_suspicious" in hc.risk_flags]
        assert len(high_conf_flags) == 2

    def test_high_risk_case_timeout_flagged(self):
        """超时 case 应被识别为高风险"""
        cases = [
            make_case(
                "c1",
                EvaluationResult.SUSPICIOUS,
                0.4,
                timeout=True,
            ),
        ]
        stats = aggregate_statistics(cases, high_risk_confidence_threshold=0.6)
        assert len(stats.high_risk_cases) == 1
        assert stats.high_risk_cases[0].timeout is True
        assert "timeout" in stats.high_risk_cases[0].risk_flags

    def test_high_risk_case_multi_rule_flagged(self):
        """多规则触发应被标记"""
        cases = [
            make_case(
                "c1",
                EvaluationResult.SUSPICIOUS,
                0.7,
                reason_chain=[
                    ReasonChain(
                        rule_id="r1",
                        rule_name="规则A",
                        trigger_condition="A",
                        action="拦截",
                    ),
                    ReasonChain(
                        rule_id="r2",
                        rule_name="规则B",
                        trigger_condition="B",
                        action="放行",
                    ),
                ],
            ),
        ]
        stats = aggregate_statistics(cases, high_risk_confidence_threshold=0.6)
        assert len(stats.high_risk_cases) == 1
        assert "multi_rule_triggered" in stats.high_risk_cases[0].risk_flags

    def test_high_risk_sorted_by_confidence(self):
        """高风险 case 应按 confidence 降序排列"""
        cases = [
            make_case("c1", EvaluationResult.SUSPICIOUS, 0.5),
            make_case("c2", EvaluationResult.SUSPICIOUS, 0.9),
            make_case("c3", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        stats = aggregate_statistics(cases, high_risk_confidence_threshold=0.6)
        assert stats.high_risk_cases[0].case_id == "c2"
        assert stats.high_risk_cases[1].case_id == "c3"

    def test_timeout_count(self):
        cases = [
            make_case("c1", EvaluationResult.SUSPICIOUS, 0.5, timeout=True),
            make_case("c2", EvaluationResult.PASS, 1.0),
            make_case("c3", EvaluationResult.SUSPICIOUS, 0.5, timeout=True),
        ]
        stats = aggregate_statistics(cases)
        assert stats.timeout_count == 2


class TestBuildReasonSummary:
    def test_empty_chain(self):
        assert _build_reason_summary([]) == "无触发规则"

    def test_single_rule(self):
        chain = [
            ReasonChain(
                rule_id="r1",
                rule_name="糖皮质激素联用规则",
                trigger_condition="glucocorticoid + aspirin",
                action="拦截",
            )
        ]
        summary = _build_reason_summary(chain)
        assert "糖皮质激素联用规则" in summary
        assert "拦截" in summary

    def test_multiple_rules_truncated(self):
        chain = [
            ReasonChain(rule_id=f"r{i}", rule_name=f"规则{i}", trigger_condition="", action="拦截")
            for i in range(5)
        ]
        summary = _build_reason_summary(chain)
        assert "等5条规则" in summary


class TestAggregateWithRiskLevels:
    def test_no_scored_cases(self):
        cases = [
            make_case("c1", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        stats = aggregate_with_risk_levels(cases, scored_cases=None)
        assert stats.risk_level_distribution == {}

    def test_with_scored_cases(self):
        """当传入 ScoredCase 列表时，填充风险等级分布"""
        from src.casegen.scorer import ScoredCase, RiskLevel

        cases = [
            make_case("c1", EvaluationResult.SUSPICIOUS, 0.7),
        ]
        scored = [
            ScoredCase(
                case_data={"id": "c1"},
                score=85.0,
                risk_level=RiskLevel.HIGH,
                score_breakdown={},
                reasons=[],
                case_fingerprint="abc",
            )
        ]
        stats = aggregate_with_risk_levels(cases, scored_cases=scored)
        assert stats.risk_level_distribution["high"] == 1