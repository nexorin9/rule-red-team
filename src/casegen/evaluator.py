"""
casegen/evaluator.py
拦截/可疑/通过评估 + 原因链输出
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class EvaluationResult(Enum):
    PASS = "pass"
    BLOCK = "block"
    SUSPICIOUS = "suspicious"


@dataclass
class ReasonChain:
    """原因链：哪条规则被触发、触发条件、动作"""
    rule_id: str
    rule_name: str
    trigger_condition: str
    action: str
    severity: str = "unknown"
    details: str = ""


@dataclass
class CaseEvaluation:
    """单条 case 评估结果"""
    case_id: str
    result: EvaluationResult
    confidence: float  # 0.0-1.0
    reason_chain: list[ReasonChain] = field(default_factory=list)
    timeout: bool = False
    timeout_duration: Optional[float] = None
    error: Optional[str] = None

    def is_suspicious(self) -> bool:
        return self.result == EvaluationResult.SUSPICIOUS

    def is_blocked(self) -> bool:
        return self.result == EvaluationResult.BLOCK

    def is_pass(self) -> bool:
        return self.result == EvaluationResult.PASS


def evaluate_case(
    case_id: str,
    triggered_rules: list[dict],
    executor_output: dict,
    timeout_flag: bool = False,
    timeout_duration: Optional[float] = None,
) -> CaseEvaluation:
    """
    评估单条 case 的拦截/可疑/通过状态。

    Args:
        case_id: case 唯一标识
        triggered_rules: 规则引擎返回的被触发规则列表
                         每项为 dict，含 rule_id/name/condition/action/severity
        executor_output: 执行器原始输出，含 matched_rules 等
        timeout_flag: 是否超时
        timeout_duration: 超时时长（秒）

    Returns:
        CaseEvaluation 对象
    """
    if timeout_flag:
        return CaseEvaluation(
            case_id=case_id,
            result=EvaluationResult.SUSPICIOUS,
            confidence=0.5,
            timeout=True,
            timeout_duration=timeout_duration,
            reason_chain=[],
        )

    if not triggered_rules:
        return CaseEvaluation(
            case_id=case_id,
            result=EvaluationResult.PASS,
            confidence=1.0,
            reason_chain=[],
        )

    # 构建原因链
    reason_chain: list[ReasonChain] = []
    block_count = 0
    pass_count = 0

    for rule in triggered_rules:
        chain = ReasonChain(
            rule_id=str(rule.get("rule_id", "")),
            rule_name=str(rule.get("rule_name", "")),
            trigger_condition=str(rule.get("condition", rule.get("trigger_condition", ""))),
            action=str(rule.get("action", "")),
            severity=str(rule.get("severity", "unknown")),
            details=str(rule.get("details", "")),
        )
        reason_chain.append(chain)

        action = chain.action.lower()
        if action in ("block", "deny", "reject", "stop", "拦截", "拒绝"):
            block_count += 1
        elif action in ("pass", "allow", "approve", "通过", "放行"):
            pass_count += 1

    # 判定逻辑
    if block_count > 0 and pass_count > 0:
        # 既有拦截又有放行 → 冲突规则 → SUSPICIOUS
        confidence = 0.5
        result = EvaluationResult.SUSPICIOUS
    elif block_count > 0:
        # 有拦截规则被触发 → BLOCK
        confidence = min(0.5 + 0.5 * (block_count / max(len(triggered_rules), 1)), 1.0)
        result = EvaluationResult.BLOCK
    elif pass_count > 0 and block_count == 0:
        # 全部是放行规则 → PASS
        confidence = 1.0
        result = EvaluationResult.PASS
    else:
        # 规则触发但无明确拦截/放行动作 → SUSPICIOUS
        confidence = 0.5
        result = EvaluationResult.SUSPICIOUS

    return CaseEvaluation(
        case_id=case_id,
        result=result,
        confidence=confidence,
        reason_chain=reason_chain,
        timeout=timeout_flag,
        timeout_duration=timeout_duration,
    )


def batch_evaluate(
    cases: list[dict],
    executor_func,  # (case) -> dict，dict 含 triggered_rules/executor_output/timeout 等
) -> list[CaseEvaluation]:
    """
    批量评估多条 case。

    Args:
        cases: case 列表，每项含 id 等字段
        executor_func: 执行器函数，接收 case dict，返回评估所需数据

    Returns:
        CaseEvaluation 列表
    """
    results: list[CaseEvaluation] = []
    for case in cases:
        case_id = str(case.get("id", case.get("case_id", "unknown")))
        exec_data = executor_func(case)

        triggered_rules = exec_data.get("triggered_rules", [])
        executor_output = exec_data.get("executor_output", {})
        timeout_flag = exec_data.get("timeout", False)
        timeout_duration = exec_data.get("timeout_duration")

        eval_result = evaluate_case(
            case_id=case_id,
            triggered_rules=triggered_rules,
            executor_output=executor_output,
            timeout_flag=timeout_flag,
            timeout_duration=timeout_duration,
        )
        results.append(eval_result)

    return results