"""
casegen/filter.py
已知禁忌规则过滤库
基于药品说明书/临床指南构建禁忌组合集合，对 LLM 生成的候选 case 进行确定性过滤。
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import json
import os


class FilterResult(Enum):
    PASS = "pass"      # 通过过滤
    REJECT = "reject"  # 拒绝（命中禁忌）


@dataclass
class ContraindicationMatch:
    """命中的禁忌项"""
    drug_a: str
    drug_b: str
    contraindication_type: str  # "interaction" | "allergy" | "dosage" | "lab_value"
    severity: str  # "critical" | "high" | "moderate"
    description: str
    source: str = ""  # 来源（药品说明书/临床指南）


@dataclass
class FilterOutcome:
    """过滤结果"""
    result: FilterResult
    matched_contraindications: list[ContraindicationMatch] = field(default_factory=list)
    confidence: float = 1.0  # 0.0-1.0，过滤确定性
    reason: str = ""

    def is_rejected(self) -> bool:
        return self.result == FilterResult.REJECT

    def is_passed(self) -> bool:
        return self.result == FilterResult.PASS


class ContraindicationFilter:
    """
    已知禁忌规则过滤器。

    加载 contraindications.json，构建：
    - drug_interactions: 药品配伍禁忌（药-药）
    - allergy_cross_reactions: 过敏交叉反应（药-类）
    - lab_thresholds: 检验值阈值（lab_value × drug）
    - dosage_limits: 剂量上限（单药最大剂量）
    """

    def __init__(self, contraindications_path: Optional[str] = None):
        """
        初始化过滤器。

        Args:
            contraindications_path: contraindications.json 路径。
                                   若为 None，尝试从模块目录加载。
        """
        self.drug_interactions: dict[str, list[dict]] = {}
        self.allergy_cross_reactions: dict[str, list[str]] = {}
        self.lab_thresholds: dict[str, dict] = {}  # lab_name -> {operator, value, drug}
        self.dosage_limits: dict[str, dict] = {}   # drug_name -> {max_dose, unit, route}

        if contraindications_path and os.path.exists(contraindications_path):
            self._load_from_file(contraindications_path)
        else:
            # 尝试从模块目录加载
            module_dir = os.path.dirname(__file__)
            default_path = os.path.join(module_dir, "contraindications.json")
            if os.path.exists(default_path):
                self._load_from_file(default_path)

    def _load_from_file(self, path: str) -> None:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        self.drug_interactions = data.get("drug_interactions", {})
        self.allergy_cross_reactions = data.get("allergy_cross_reactions", {})
        self.lab_thresholds = data.get("lab_thresholds", {})
        self.dosage_limits = data.get("dosage_limits", {})

    # ---- 核心过滤接口 ----

    def filter_case(self, case: dict) -> FilterOutcome:
        """
        对单条候选 case 进行禁忌过滤。

        Args:
            case: 候选 case dict，应包含 medications / lab_results / allergy_history 等字段

        Returns:
            FilterOutcome（result ∈ {PASS, REJECT}, matched_contraindications, confidence, reason）
        """
        medications = case.get("medications", [])
        # 兼容 medications=[{"drug_name": ...}] 格式 → 提取为 [str]
        if medications and isinstance(medications[0], dict):
            medications = [
                m.get("drug_name", "") or m.get("name", "") for m in medications
            ]
        lab_results = case.get("lab_results", {})
        allergy_history = case.get("allergy_history", [])
        dosage_info = case.get("dosage_info", {})

        matched: list[ContraindicationMatch] = []

        # 1. 药-药配伍禁忌
        med_matches = self._check_drug_interactions(medications)
        matched.extend(med_matches)

        # 2. 过敏交叉反应
        allergy_matches = self._check_allergy_cross(medications, allergy_history)
        matched.extend(allergy_matches)

        # 3. 检验值阈值（肾功能/肝功能影响用药）
        lab_matches = self._check_lab_thresholds(medications, lab_results)
        matched.extend(lab_matches)

        # 4. 剂量上限
        dosage_matches = self._check_dosage_limits(medications, dosage_info)
        matched.extend(dosage_matches)

        if matched:
            # 有禁忌 → 取最高 severity 计算 confidence
            severity_map = {"critical": 1.0, "high": 0.85, "moderate": 0.7}
            confidence = max(
                (severity_map.get(m.severity, 0.5) for m in matched),
                default=0.7
            )
            reasons = "; ".join(f"{m.drug_a}+{m.drug_b}({m.contraindication_type})" for m in matched)
            return FilterOutcome(
                result=FilterResult.REJECT,
                matched_contraindications=matched,
                confidence=confidence,
                reason=f"禁忌命中：{reasons}",
            )

        return FilterOutcome(
            result=FilterResult.PASS,
            matched_contraindications=[],
            confidence=1.0,
            reason="未命中已知禁忌",
        )

    def _check_drug_interactions(self, medications: list[str]) -> list[ContraindicationMatch]:
        """检查药-药配伍禁忌"""
        matches: list[ContraindicationMatch] = []
        for i, drug_a in enumerate(medications):
            for drug_b in medications[i + 1:]:
                # 归一化 drug name → lowercase
                key_a = drug_a.lower().strip()
                key_b = drug_b.lower().strip()
                # 从 drug_a 的交互列表中查 drug_b
                interaction_list: list[dict] = self.drug_interactions.get(key_a, [])
                for entry in interaction_list:
                    if entry.get("drug_b", "").lower().strip() == key_b:
                        matches.append(ContraindicationMatch(
                            drug_a=drug_a,
                            drug_b=drug_b,
                            contraindication_type="interaction",
                            severity=entry.get("severity", "moderate"),
                            description=entry.get("description", ""),
                            source=entry.get("source", ""),
                        ))
                        break
                    if entry.get("drug_b", "").lower().strip() == "*":
                        # 通配任意药
                        matches.append(ContraindicationMatch(
                            drug_a=drug_a,
                            drug_b=drug_b,
                            contraindication_type="interaction",
                            severity=entry.get("severity", "moderate"),
                            description=entry.get("description", ""),
                            source=entry.get("source", ""),
                        ))
        return matches

    def _check_allergy_cross(
        self, medications: list[str], allergy_history: list[str]
    ) -> list[ContraindicationMatch]:
        """检查过敏交叉反应"""
        matches: list[ContraindicationMatch] = []
        for med in medications:
            med_lower = med.lower().strip()
            # 遍历过敏史，检查是否有交叉过敏
            for allergy in allergy_history:
                allergy_lower = allergy.lower().strip()
                cross_list: list[str] = self.allergy_cross_reactions.get(allergy_lower, [])
                if med_lower in cross_list:
                    matches.append(ContraindicationMatch(
                        drug_a=med,
                        drug_b=allergy,
                        contraindication_type="allergy",
                        severity="critical",
                        description=f"{med} 与过敏原 {allergy} 存在交叉过敏反应",
                        source="临床指南-过敏反应",
                    ))
        return matches

    def _check_lab_thresholds(
        self, medications: list[str], lab_results: dict
    ) -> list[ContraindicationMatch]:
        """检查检验值阈值（如肾功能不全禁用/慎用某些药）"""
        matches: list[ContraindicationMatch] = []
        for lab_name, thresholds in self.lab_thresholds.items():
            lab_value = lab_results.get(lab_name)
            if lab_value is None:
                continue
            # thresholds 格式: {operator: ">"|"<", value: float, drugs: [str], severity: str}
            operator = thresholds.get("operator", ">")
            threshold_value = thresholds.get("value", 0)
            affected_drugs: list[str] = thresholds.get("drugs", [])
            severity = thresholds.get("severity", "high")
            description = thresholds.get("description", "")

            triggered = False
            if operator == ">" and lab_value > threshold_value:
                triggered = True
            elif operator == "<" and lab_value < threshold_value:
                triggered = True
            elif operator == ">=" and lab_value >= threshold_value:
                triggered = True
            elif operator == "<=" and lab_value <= threshold_value:
                triggered = True

            if triggered:
                for drug in medications:
                    drug_lower = drug.lower().strip()
                    if drug_lower in [d.lower().strip() for d in affected_drugs]:
                        matches.append(ContraindicationMatch(
                            drug_a=drug,
                            drug_b=lab_name,
                            contraindication_type="lab_value",
                            severity=severity,
                            description=description,
                            source="临床指南-检验阈值",
                        ))
        return matches

    def _check_dosage_limits(
        self, medications: list[str], dosage_info: dict
    ) -> list[ContraindicationMatch]:
        """检查剂量是否超限"""
        matches: list[ContraindicationMatch] = []
        for drug, info in dosage_info.items():
            drug_lower = drug.lower().strip()
            limit_entry = self.dosage_limits.get(drug_lower, {})
            if not limit_entry:
                continue
            max_dose = limit_entry.get("max_dose", float("inf"))
            unit = limit_entry.get("unit", "")
            actual_dose = info.get("dose", 0)
            actual_unit = info.get("unit", unit)

            if actual_unit != unit:
                # 单位不一致时跳过（简化处理）
                continue
            if actual_dose > max_dose:
                matches.append(ContraindicationMatch(
                    drug_a=drug,
                    drug_b="剂量超限",
                    contraindication_type="dosage",
                    severity=limit_entry.get("severity", "high"),
                    description=f"{drug} 剂量 {actual_dose}{actual_unit} 超过上限 {max_dose}{unit}",
                    source=limit_entry.get("source", ""),
                ))
        return matches


def batch_filter(
    cases: list[dict],
    filter_obj: Optional[ContraindicationFilter] = None,
    contraindications_path: Optional[str] = None,
) -> list[FilterOutcome]:
    """
    批量过滤候选 cases。

    Args:
        cases: 候选 case 列表
        filter_obj: 已初始化的过滤器；若为 None 则新建
        contraindications_path: contraindications.json 路径（仅在 filter_obj=None 时生效）

    Returns:
        FilterOutcome 列表
    """
    if filter_obj is None:
        filter_obj = ContraindicationFilter(contraindications_path)

    return [filter_obj.filter_case(case) for case in cases]