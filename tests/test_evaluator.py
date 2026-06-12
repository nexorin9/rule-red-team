"""
tests/test_evaluator.py
评估逻辑、原因链、超时测试
"""

import sys
from pathlib import Path

# 添加 src 到路径以支持本地导入
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest
from casegen.evaluator import (
    evaluate_case,
    batch_evaluate,
    EvaluationResult,
    CaseEvaluation,
    ReasonChain,
)


class TestEvaluateCase:
    def test_pass_no_triggered_rules(self):
        """无触发规则 → PASS"""
        result = evaluate_case("case_001", [], {})
        assert result.result == EvaluationResult.PASS
        assert result.confidence == 1.0
        assert result.reason_chain == []
        assert result.timeout is False

    def test_block_single_rule(self):
        """单条拦截规则 → BLOCK"""
        triggered = [
            {
                "rule_id": "rule_001",
                "rule_name": "糖皮质激素联用规则",
                "condition": "glucocorticoid + aspirin",
                "action": "block",
                "severity": "high",
            }
        ]
        result = evaluate_case("case_002", triggered, {})
        assert result.result == EvaluationResult.BLOCK
        assert result.confidence > 0.5
        assert len(result.reason_chain) == 1
        assert result.reason_chain[0].rule_name == "糖皮质激素联用规则"

    def test_block_multiple_rules(self):
        """多条拦截规则 → BLOCK，confidence 更高"""
        triggered = [
            {"rule_id": "r1", "rule_name": "规则1", "condition": "a", "action": "block", "severity": "high"},
            {"rule_id": "r2", "rule_name": "规则2", "condition": "b", "action": "block", "severity": "medium"},
        ]
        result = evaluate_case("case_003", triggered, {})
        assert result.result == EvaluationResult.BLOCK
        assert result.confidence > 0.75

    def test_pass_only_allow_rules(self):
        """仅有放行规则 → PASS"""
        triggered = [
            {"rule_id": "r1", "rule_name": "规则1", "condition": "a", "action": "pass", "severity": "low"},
        ]
        result = evaluate_case("case_004", triggered, {})
        assert result.result == EvaluationResult.PASS
        assert result.confidence == 1.0

    def test_suspicious_mixed_actions(self):
        """触发规则但无明确拦截/放行 → SUSPICIOUS"""
        triggered = [
            {"rule_id": "r1", "rule_name": "规则1", "condition": "a", "action": "log", "severity": "unknown"},
        ]
        result = evaluate_case("case_005", triggered, {})
        assert result.result == EvaluationResult.SUSPICIOUS

    def test_suspicious_mixed_block_and_pass(self):
        """同时有 block 和 pass 规则 → SUSPICIOUS（冲突）"""
        triggered = [
            {"rule_id": "r1", "rule_name": "规则1", "condition": "a", "action": "block", "severity": "high"},
            {"rule_id": "r2", "rule_name": "规则2", "condition": "a", "action": "pass", "severity": "low"},
        ]
        result = evaluate_case("case_006", triggered, {})
        assert result.result == EvaluationResult.SUSPICIOUS

    def test_timeout_flag(self):
        """超时标记 → SUSPICIOUS + timeout=True"""
        result = evaluate_case(
            "case_007", [], {}, timeout_flag=True, timeout_duration=30.0
        )
        assert result.result == EvaluationResult.SUSPICIOUS
        assert result.timeout is True
        assert result.timeout_duration == 30.0
        assert result.confidence == 0.5

    def test_reason_chain_fields(self):
        """原因链字段完整性"""
        triggered = [
            {
                "rule_id": "rule_x",
                "rule_name": "联用禁忌规则",
                "condition": "drug_a + drug_b",
                "action": "block",
                "severity": "critical",
                "details": "两药联用存在严重相互作用",
            }
        ]
        result = evaluate_case("case_008", triggered, {})
        chain = result.reason_chain[0]
        assert chain.rule_id == "rule_x"
        assert chain.rule_name == "联用禁忌规则"
        assert chain.trigger_condition == "drug_a + drug_b"
        assert chain.action == "block"
        assert chain.severity == "critical"
        assert chain.details == "两药联用存在严重相互作用"


class TestBatchEvaluate:
    def test_batch_evaluate(self):
        """批量评估"""

        def mock_executor(case: dict):
            cid = case["id"]
            if cid == "c1":
                return {"triggered_rules": [], "executor_output": {}}
            elif cid == "c2":
                return {
                    "triggered_rules": [
                        {"rule_id": "r1", "rule_name": "规则1", "condition": "a", "action": "block", "severity": "high"}
                    ],
                    "executor_output": {},
                }
            else:
                return {"triggered_rules": [], "executor_output": {}, "timeout": True}

        cases = [{"id": "c1"}, {"id": "c2"}, {"id": "c3"}]
        results = batch_evaluate(cases, mock_executor)

        assert len(results) == 3
        assert results[0].result == EvaluationResult.PASS
        assert results[1].result == EvaluationResult.BLOCK
        assert results[2].result == EvaluationResult.SUSPICIOUS
        assert results[2].timeout is True


class TestCaseEvaluationHelpers:
    def test_is_suspicious(self):
        eval_obj = evaluate_case("case_s", [], {}, timeout_flag=True)
        assert eval_obj.is_suspicious() is True
        assert eval_obj.is_blocked() is False
        assert eval_obj.is_pass() is False

    def test_is_blocked(self):
        triggered = [{"rule_id": "r1", "rule_name": "r1", "condition": "a", "action": "block", "severity": "high"}]
        eval_obj = evaluate_case("case_b", triggered, {})
        assert eval_obj.is_blocked() is True

    def test_is_pass(self):
        eval_obj = evaluate_case("case_p", [], {})
        assert eval_obj.is_pass() is True