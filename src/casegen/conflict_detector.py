"""规则间冲突检测：识别同一 trigger_condition 被多条规则以不同 action 覆盖的情况."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .parser import ParsedRule


@dataclass
class ConflictEntry:
    """单条冲突记录."""

    normalized_trigger: str
    conflicting_rules: list[ParsedRule]
    actions: list[str]
    priority_suggestion: str | None = None


@dataclass
class ConflictReport:
    """冲突检测报告."""

    total_conflicts: int = 0
    conflict_entries: list[ConflictEntry] = field(default_factory=list)
    rule_count: int = 0
    conflict_rule_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_conflicts": self.total_conflicts,
            "conflict_entries": [
                {
                    "normalized_trigger": e.normalized_trigger,
                    "conflicting_rule_ids": [
                        r.description or f"rule_{hash(r.trigger_condition or '')%10000:04d}"
                        for r in e.conflicting_rules
                    ],
                    "actions": e.actions,
                    "priority_suggestion": e.priority_suggestion,
                }
                for e in self.conflict_entries
            ],
            "rule_count": self.rule_count,
            "conflict_rule_ids": self.conflict_rule_ids,
        }


def _normalize_trigger(trigger: str) -> str:
    """归一化触发条件：字段名标准化、数值范围等价变换."""
    if not trigger:
        return ""
    norm = trigger.lower().strip()
    # 统一空白
    norm = re.sub(r"\s+", " ", norm)
    # 统一药品名称变体
    drug_aliases = {
        "强的松": "泼尼松",
        "prednisone": "泼尼松",
        "methylprednisolone": "甲泼尼龙",
        "solumedrol": "甲泼尼龙",
        "dexamethasone": "地塞米松",
        "decadron": "地塞米松",
        "aspirin": "阿司匹林",
        "bayer": "阿司匹林",
    }
    for alias, canonical in drug_aliases.items():
        norm = norm.replace(alias.lower(), canonical)
    # 统一比较运算符周围的空格
    norm = re.sub(r"\s*([<>=!]+)\s*", r"\1", norm)
    # 统一 "and" / "联用" / "与" / "&&"
    norm = re.sub(r"\s+(?:and|联用|与|&&|\+)\s+", " && ", norm)
    return norm


def _extract_trigger_key(trigger: str) -> str:
    """提取触发条件的语义核心（用于冲突匹配）."""
    norm = _normalize_trigger(trigger)
    # 提取药品组合核心（去修饰词）
    core = re.sub(r"\s*[<>=!]+\s*[\d.]+", "", norm)
    core = re.sub(r"\s+", "", core)
    return core


def _are_triggers_equivalent(t1: str, t2: str) -> bool:
    """判断两个触发条件是否在语义上等价（可冲突）."""
    if not t1 or not t2:
        return False
    key1 = _extract_trigger_key(t1)
    key2 = _extract_trigger_key(t2)
    return key1 == key2


def detect_conflicts(rules: list[ParsedRule]) -> ConflictReport:
    """检测规则间冲突.

    识别同一触发条件被多条规则以不同 action 覆盖的情况。
    """
    report = ConflictReport()
    report.rule_count = len(rules)

    if len(rules) < 2:
        return report

    # 按归一化触发条件分组
    trigger_groups: dict[str, list[ParsedRule]] = {}
    for rule in rules:
        trigger = rule.trigger_condition or ""
        if not trigger.strip():
            continue
        norm_key = _extract_trigger_key(trigger)
        if norm_key not in trigger_groups:
            trigger_groups[norm_key] = []
        trigger_groups[norm_key].append(rule)

    # 检测每组内 action 冲突
    for norm_key, group_rules in trigger_groups.items():
        if len(group_rules) < 2:
            continue

        # 收集不同 action
        action_rules: dict[str, list[ParsedRule]] = {}
        for rule in group_rules:
            action = rule.action or "unknown"
            if action not in action_rules:
                action_rules[action] = []
            action_rules[action].append(rule)

        # 存在多个不同 action → 冲突
        if len(action_rules) > 1:
            all_actions = list(action_rules.keys())
            # 高优先级：severity 高者优先
            severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "": 4}
            sorted_by_severity = sorted(
                group_rules,
                key=lambda r: severity_order.get(r.severity or "", 5),
            )
            top_rule = sorted_by_severity[0]
            priority_suggestion = (
                f"建议优先级：{top_rule.description or 'unnamed'}（{top_rule.severity or 'unknown'} severity）"
            )

            entry = ConflictEntry(
                normalized_trigger=norm_key,
                conflicting_rules=group_rules,
                actions=all_actions,
                priority_suggestion=priority_suggestion,
            )
            report.conflict_entries.append(entry)

            # 收集冲突规则 ID
            for r in group_rules:
                rule_id = r.description or f"rule_{hash(r.trigger_condition or '')%10000:04d}"
                if rule_id not in report.conflict_rule_ids:
                    report.conflict_rule_ids.append(rule_id)

    report.total_conflicts = len(report.conflict_entries)
    return report
