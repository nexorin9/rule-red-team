"""规则执行回放引擎：按 case 输入逐条触发规则，返回 trigger/no_trigger 状态."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ExecutionStatus(Enum):
    TRIGGERED = "triggered"
    NOT_TRIGGERED = "not_triggered"
    CONFLICT = "conflict"
    ERROR = "error"


@dataclass
class CaseInput:
    """对抗 case 输入数据."""

    case_id: str
    medications: list[str] = field(default_factory=list)
    diagnoses: list[str] = field(default_factory=list)
    lab_results: dict[str, Any] = field(default_factory=dict)
    vitals: dict[str, Any] = field(default_factory=dict)
    allergies: list[str] = field(default_factory=list)
    gender: str = ""
    age: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleContext:
    """规则版本上下文."""

    rule_version_hash: str
    rule_source_file: str
    execution_index: int = 0


@dataclass
class ExecutionResult:
    """单条规则执行结果."""

    case_id: str
    rule_id: str
    status: ExecutionStatus
    rule_version_hash: str
    triggered_rule: str | None = None
    conflict_rules: list[str] = field(default_factory=list)
    error_message: str | None = None
    matched_condition: str | None = None


def compute_rule_hash(rule_text: str) -> str:
    """计算规则内容的 SHA256 哈希."""
    return hashlib.sha256(rule_text.encode("utf-8")).hexdigest()[:16]


def _normalize_condition(condition: str) -> str:
    """归一化条件字符串，便于匹配."""
    return re.sub(r"\s+", " ", condition.lower().strip())


def _extract_drugs_from_condition(condition: str) -> list[str]:
    """从条件中提取药品名称列表."""
    drugs = []
    condition_lower = condition.lower()
    # 常见药品词干
    drug_patterns = [
        "阿司匹林", "aspirin", "地塞米松", "dexamethasone", "泼尼松", "prednisone",
        "氢化可的松", "hydrocortisone", "甲泼尼龙", "methylprednisolone",
        "胰岛素", "insulin", "二甲双胍", "metformin", "格列美脲", "glimepiride",
        "头孢", "cephal", "青霉素", "penicillin", "阿莫西林", "amoxicillin",
        "红霉素", "erythromycin", "阿奇霉素", "azithromycin",
        "庆大霉素", "gentamicin", "阿米卡星", "amikacin",
        "万古霉素", "vancomycin", "利奈唑胺", "linezolid",
        "华法林", "warfarin", "氯吡格雷", "clopidogrel",
        "肝素", "heparin", "低分子肝素", "enoxaparin",
        "吗啡", "morphine", "芬太尼", "fentanyl",
        "地佐辛", "dezocine", "曲马多", "tramadol",
    ]
    for drug in drug_patterns:
        if drug.lower() in condition_lower:
            drugs.append(drug)
    return drugs


def _evaluate_condition(condition: str, case: CaseInput) -> bool:
    """评估条件是否匹配 case.

    支持三种匹配模式：
    1. 药品联用检测：检测两种药品是否同时出现在 case 中
    2. 数值阈值检测：检测 lab_results / vitals 是否超出阈值
    3. 关键词匹配：检测 condition 中提到的关键词是否出现在 case 中
    """
    if not condition or not condition.strip():
        return False

    cond_norm = _normalize_condition(condition)

    # 模式1：药品联用检测 (e.g., "地塞米松 and 阿司匹林")
    drug_pairs = re.findall(
        r"(\w+)\s+(?:and|联用|与|&&)\s+(\w+)", cond_norm, re.IGNORECASE
    )
    if drug_pairs:
        for drug1, drug2 in drug_pairs:
            found1 = any(drug1.lower() in med.lower() for med in case.medications)
            found2 = any(drug2.lower() in med.lower() for med in case.medications)
            if found1 and found2:
                return True
        return False

    # 模式2：单药检测 (e.g., "地塞米松" 或 "aspirin")
    extracted = _extract_drugs_from_condition(condition)
    if extracted:
        return any(
            any(drug.lower() in med.lower() for med in case.medications)
            for drug in extracted
        )

    # 模式3：诊断/关键词匹配
    keywords = re.findall(r"\w+", cond_norm)
    for kw in keywords:
        if len(kw) < 3:
            continue
        if any(kw in diag.lower() for diag in case.diagnoses):
            return True
        if any(kw in med.lower() for med in case.medications):
            return True

    return False


def execute_rule(
    rule: Any,
    case: CaseInput,
    context: RuleContext,
) -> ExecutionResult:
    """执行单条规则对单个 case 的回放."""
    rule_text = getattr(rule, "trigger_condition", "") or ""
    rule_id = getattr(rule, "description", "") or hashlib.md5(rule_text.encode()).hexdigest()[:8]
    rule_hash = compute_rule_hash(rule_text)

    # 空规则检查
    if not rule_text or not rule_text.strip():
        return ExecutionResult(
            case_id=case.case_id,
            rule_id=rule_id,
            status=ExecutionStatus.ERROR,
            rule_version_hash=rule_hash,
            error_message="空规则条件",
        )

    try:
        matched = _evaluate_condition(rule_text, case)
    except Exception as e:
        return ExecutionResult(
            case_id=case.case_id,
            rule_id=rule_id,
            status=ExecutionStatus.ERROR,
            rule_version_hash=rule_hash,
            error_message=f"条件评估异常: {e}",
        )

    if matched:
        return ExecutionResult(
            case_id=case.case_id,
            rule_id=rule_id,
            status=ExecutionStatus.TRIGGERED,
            rule_version_hash=rule_hash,
            triggered_rule=rule_text,
            matched_condition=rule_text,
        )
    else:
        return ExecutionResult(
            case_id=case.case_id,
            rule_id=rule_id,
            status=ExecutionStatus.NOT_TRIGGERED,
            rule_version_hash=rule_hash,
        )


def execute_rules_for_case(
    rules: list[Any],
    case: CaseInput,
    context: RuleContext,
) -> list[ExecutionResult]:
    """对单个 case 执行所有规则，返回结果列表."""
    results: list[ExecutionResult] = []
    triggered_rules: list[str] = []

    for rule in rules:
        result = execute_rule(rule, case, context)
        results.append(result)
        if result.status == ExecutionStatus.TRIGGERED and result.triggered_rule:
            triggered_rules.append(result.triggered_rule)

    # 冲突检测：同一 case 触发多条 action 冲突的规则
    if len(triggered_rules) > 1:
        conflicting = _detect_conflicting_rules(rules, case)
        if conflicting:
            for r in results:
                if r.status == ExecutionStatus.TRIGGERED:
                    r.status = ExecutionStatus.CONFLICT
                    r.conflict_rules = conflicting

    return results


def _detect_conflicting_rules(rules: list[Any], case: CaseInput) -> list[str]:
    """检测规则间冲突：同一触发条件匹配多条规则且 action 不一致."""
    conflicts: list[str] = []
    rule_actions: dict[str, str] = {}

    for rule in rules:
        trigger = getattr(rule, "trigger_condition", "") or ""
        action = getattr(rule, "action", "") or ""
        if not trigger:
            continue
        try:
            if _evaluate_condition(trigger, case):
                if action in rule_actions:
                    conflicts.append(f"{rule_actions[action]} vs {action}")
                else:
                    rule_actions[action] = action
        except Exception:
            continue

    return conflicts


def replay_rules(
    rules: list[Any],
    cases: list[CaseInput],
    context: RuleContext,
) -> list[ExecutionResult]:
    """对一组 cases 重放规则集，返回全部执行结果."""
    all_results: list[ExecutionResult] = []
    for case in cases:
        results = execute_rules_for_case(rules, case, context)
        all_results.extend(results)
        context.execution_index += 1
    return all_results