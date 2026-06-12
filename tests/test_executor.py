"""test_executor.py - 规则执行回放引擎测试."""

from __future__ import annotations

import pytest
from dataclasses import dataclass, field

from src.casegen.executor import (
    CaseInput,
    RuleContext,
    ExecutionStatus,
    ExecutionResult,
    compute_rule_hash,
    _evaluate_condition,
    _extract_drugs_from_condition,
    execute_rule,
    execute_rules_for_case,
    replay_rules,
)


@dataclass
class MockRule:
    trigger_condition: str
    action: str
    severity: str = "medium"
    description: str = ""


class TestComputeRuleHash:
    def test_same_content_same_hash(self):
        h1 = compute_rule_hash("SELECT alert FROM t WHERE drug='aspirin'")
        h2 = compute_rule_hash("SELECT alert FROM t WHERE drug='aspirin'")
        assert h1 == h2

    def test_different_content_different_hash(self):
        h1 = compute_rule_hash("SELECT alert FROM t WHERE drug='aspirin'")
        h2 = compute_rule_hash("SELECT alert FROM t WHERE drug='dexamethasone'")
        assert h1 != h2


class TestExtractDrugs:
    def test_chinese_drugs(self):
        drugs = _extract_drugs_from_condition("地塞米松联用阿司匹林")
        assert "地塞米松" in drugs
        assert "阿司匹林" in drugs

    def test_english_drugs(self):
        drugs = _extract_drugs_from_condition("aspirin and dexamethasone")
        assert "aspirin" in drugs
        assert "dexamethasone" in drugs


class TestEvaluateCondition:
    def test_drug_pair_trigger(self):
        case = CaseInput(
            case_id="c001",
            medications=["地塞米松注射液", "阿司匹林肠溶片"],
            diagnoses=[],
            lab_results={},
        )
        assert _evaluate_condition("地塞米松 and 阿司匹林", case) is True

    def test_single_drug_trigger(self):
        case = CaseInput(
            case_id="c002",
            medications=["地塞米松注射液"],
            diagnoses=[],
            lab_results={},
        )
        assert _evaluate_condition("地塞米松", case) is True

    def test_no_match(self):
        case = CaseInput(
            case_id="c003",
            medications=["二甲双胍"],
            diagnoses=[],
            lab_results={},
        )
        assert _evaluate_condition("地塞米松", case) is False

    def test_empty_condition(self):
        case = CaseInput(case_id="c004", medications=[], diagnoses=[], lab_results={})
        assert _evaluate_condition("", case) is False
        assert _evaluate_condition("   ", case) is False


class TestExecuteRule:
    def test_triggered(self):
        rule = MockRule(trigger_condition="地塞米松 and 阿司匹林", action="拦截")
        case = CaseInput(
            case_id="c001",
            medications=["地塞米松注射液", "阿司匹林肠溶片"],
            diagnoses=[],
            lab_results={},
        )
        ctx = RuleContext(rule_version_hash="abc123", rule_source_file="rules/test.txt")
        result = execute_rule(rule, case, ctx)
        assert result.status == ExecutionStatus.TRIGGERED
        assert result.rule_version_hash != ""  # 规则内容哈希，非空
        assert result.case_id == "c001"

    def test_not_triggered(self):
        rule = MockRule(trigger_condition="万古霉素", action="提醒")
        case = CaseInput(
            case_id="c005",
            medications=["二甲双胍"],
            diagnoses=[],
            lab_results={},
        )
        ctx = RuleContext(rule_version_hash="def456", rule_source_file="rules/test.txt")
        result = execute_rule(rule, case, ctx)
        assert result.status == ExecutionStatus.NOT_TRIGGERED

    def test_empty_rule_error(self):
        rule = MockRule(trigger_condition="", action="拦截")
        case = CaseInput(case_id="c006", medications=[], diagnoses=[], lab_results={})
        ctx = RuleContext(rule_version_hash="xyz", rule_source_file="rules/test.txt")
        result = execute_rule(rule, case, ctx)
        assert result.status == ExecutionStatus.ERROR
        assert "空规则" in (result.error_message or "")


class TestExecuteRulesForCase:
    def test_multiple_rules_conflict(self):
        rules = [
            MockRule(trigger_condition="地塞米松", action="拦截", description="规则A"),
            MockRule(trigger_condition="地塞米松", action="提醒", description="规则B"),
        ]
        case = CaseInput(
            case_id="c007",
            medications=["地塞米松注射液"],
            diagnoses=[],
            lab_results={},
        )
        ctx = RuleContext(rule_version_hash="conf", rule_source_file="rules/test.txt")
        results = execute_rules_for_case(rules, case, ctx)
        statuses = [r.status for r in results]
        assert ExecutionStatus.TRIGGERED in statuses or ExecutionStatus.CONFLICT in statuses


class TestReplayRules:
    def test_replay_multiple_cases(self):
        rules = [
            MockRule(trigger_condition="地塞米松", action="拦截"),
        ]
        cases = [
            CaseInput(case_id="c010", medications=["地塞米松注射液"], diagnoses=[], lab_results={}),
            CaseInput(case_id="c011", medications=["二甲双胍"], diagnoses=[], lab_results={}),
        ]
        ctx = RuleContext(rule_version_hash="replay1", rule_source_file="rules/test.txt")
        results = replay_rules(rules, cases, ctx)
        assert len(results) == 2
        assert results[0].case_id == "c010"
        assert results[0].status == ExecutionStatus.TRIGGERED
        assert results[1].case_id == "c011"
        assert results[1].status == ExecutionStatus.NOT_TRIGGERED

    def test_context_execution_index_incremented(self):
        rules = [
            MockRule(trigger_condition="胰岛素", action="拦截"),
        ]
        cases = [
            CaseInput(case_id="c020", medications=["胰岛素"], diagnoses=[], lab_results={}),
            CaseInput(case_id="c021", medications=["胰岛素"], diagnoses=[], lab_results={}),
        ]
        ctx = RuleContext(rule_version_hash="idx", rule_source_file="rules/test.txt")
        results = replay_rules(rules, cases, ctx)
        assert ctx.execution_index == 2