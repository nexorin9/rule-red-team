"""冲突检测模块测试."""

from __future__ import annotations

import pytest

from src.casegen.conflict_detector import (
    ConflictEntry,
    ConflictReport,
    _are_triggers_equivalent,
    _extract_trigger_key,
    _normalize_trigger,
    detect_conflicts,
)
from src.casegen.parser import ParsedRule, RuleFormat


class TestNormalizeTrigger:
    def test_basic_normalization(self):
        assert _normalize_trigger("地塞米松 and 阿司匹林") == _normalize_trigger("地塞米松 与 阿司匹林")

    def test_drug_alias_normalization(self):
        assert _normalize_trigger("强的松") == _normalize_trigger("泼尼松")
        assert _normalize_trigger("decadron") == _normalize_trigger("地塞米松")

    def test_comparison_operator_normalization(self):
        assert _normalize_trigger("年龄 >= 18") == _normalize_trigger("年龄>=18")

    def test_and_synonyms(self):
        assert "&&" in _normalize_trigger("a and b")
        assert "&&" in _normalize_trigger("a 联用 b")


class TestExtractTriggerKey:
    def test_same_key_for_equivalent_triggers(self):
        t1 = "地塞米松 and 阿司匹林"
        t2 = "地塞米松 与 阿司匹林"
        assert _extract_trigger_key(t1) == _extract_trigger_key(t2)

    def test_key_strips_thresholds(self):
        key1 = _extract_trigger_key("年龄 > 18")
        key2 = _extract_trigger_key("年龄 > 65")
        assert key1 == key2  # 核心都是"年龄"


class TestAreTriggersEquivalent:
    def test_equivalent_returns_true(self):
        assert _are_triggers_equivalent("地塞米松 and 阿司匹林", "地塞米松 与 阿司匹林")

    def test_different_returns_false(self):
        assert not _are_triggers_equivalent("地塞米松 and 阿司匹林", "胰岛素 and 二甲双胍")

    def test_empty_returns_false(self):
        assert not _are_triggers_equivalent("", "胰岛素")
        assert not _are_triggers_equivalent("胰岛素", "")


class TestDetectConflicts:
    def test_no_conflict_single_rule(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则1",
            )
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 0
        assert report.rule_count == 1

    def test_no_conflict_same_action(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则1",
            ),
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="medium",
                description="规则2",
            ),
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 0  # 同一 action，无冲突

    def test_conflict_detected_different_actions(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则-拦截",
            ),
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="警告",
                severity="low",
                description="规则-警告",
            ),
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 1
        assert len(report.conflict_entries) == 1
        entry = report.conflict_entries[0]
        assert set(entry.actions) == {"拦截", "警告"}
        assert entry.priority_suggestion is not None
        assert "规则-拦截" in entry.priority_suggestion or "high" in entry.priority_suggestion

    def test_conflict_with_drug_alias(self):
        rules = [
            ParsedRule(
                trigger_condition="强的松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则-强的松",
            ),
            ParsedRule(
                trigger_condition="泼尼松 and 阿司匹林",
                action="警告",
                severity="low",
                description="规则-泼尼松",
            ),
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 1  # 强的松/泼尼松 是同一药品

    def test_no_conflict_different_triggers(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则1",
            ),
            ParsedRule(
                trigger_condition="胰岛素 and 二甲双胍",
                action="拦截",
                severity="high",
                description="规则2",
            ),
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 0

    def test_conflict_rule_ids_collected(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="冲突规则A",
            ),
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="警告",
                severity="low",
                description="冲突规则B",
            ),
        ]
        report = detect_conflicts(rules)
        assert "冲突规则A" in report.conflict_rule_ids
        assert "冲突规则B" in report.conflict_rule_ids

    def test_empty_trigger_skipped(self):
        rules = [
            ParsedRule(
                trigger_condition="",
                action="拦截",
                severity="high",
                description="空条件规则",
            ),
            ParsedRule(
                trigger_condition="胰岛素",
                action="警告",
                severity="low",
                description="有条件规则",
            ),
        ]
        report = detect_conflicts(rules)
        assert report.total_conflicts == 0

    def test_report_to_dict(self):
        rules = [
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="拦截",
                severity="high",
                description="规则X",
            ),
            ParsedRule(
                trigger_condition="地塞米松 and 阿司匹林",
                action="警告",
                severity="low",
                description="规则Y",
            ),
        ]
        report = detect_conflicts(rules)
        d = report.to_dict()
        assert d["total_conflicts"] == 1
        assert "conflict_entries" in d
        assert d["rule_count"] == 2
