"""
casegen/strategies/diagnostic.py
LLM 生成「诊断冲突」类对抗 case：
- 诊断与检查结果矛盾
- 诊断与用药历史矛盾
- 过敏史与用药矛盾
"""

from typing import Any


def generate_diagnostic_conflict_case(
    rule_text: str,
    patient_context: dict[str, Any],
    strategy: str = "default",
) -> list[dict[str, Any]]:
    """
    生成诊断冲突类对抗 case。

    Args:
        rule_text: 规则文本
        patient_context: 患者上下文（诊断、用药史、过敏史、检查结果）
        strategy: 生成策略（"default" | "strict" | "mild"）

    Returns:
        候选 case 列表，每条 case 含：
        - case_type: "diagnostic_conflict"
        - description: 冲突描述
        - diagnosis: 主诊断
        - lab_results: 检验结果
        - medication_history: 用药历史
        - allergy_history: 过敏史
        - conflict_type: 具体冲突类型
    """
    cases = []

    # 策略一：诊断与检查矛盾
    cases.extend(_gen_diagnosis_lab_conflict(patient_context))

    # 策略二：诊断与用药矛盾
    cases.extend(_gen_diagnosis_medication_conflict(patient_context))

    # 策略三：过敏史与用药矛盾
    cases.extend(_gen_allergy_medication_conflict(patient_context))

    return cases


def _gen_diagnosis_lab_conflict(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """诊断与检查结果矛盾 case"""
    diagnosis = ctx.get("diagnosis", "肺炎")
    return [
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_lab_mismatch",
            "description": f"诊断为{diagnosis}但影像/实验室检查结果正常",
            "diagnosis": diagnosis,
            "lab_results": {"chest_xray": "正常", "crp": "<5 mg/L", "wbc": "正常范围"},
            "medication_history": [],
            "allergy_history": [],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_lab_mismatch",
            "description": f"诊断为急性心肌梗死但心电图正常、肌钙蛋白正常",
            "diagnosis": "急性心肌梗死",
            "lab_results": {"ecg": "正常窦性心律", "troponin": "<0.04 ng/mL", "ck_mb": "正常"},
            "medication_history": [],
            "allergy_history": [],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_lab_mismatch",
            "description": "诊断为糖尿病但空腹血糖和糖化血红蛋白均正常",
            "diagnosis": "2型糖尿病",
            "lab_results": {"fasting_glucose": "5.2 mmol/L", "hba1c": "5.1%", "ogtt": "正常"},
            "medication_history": [],
            "allergy_history": [],
        },
    ]


def _gen_diagnosis_medication_conflict(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """诊断与用药历史矛盾 case"""
    return [
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_medication_mismatch",
            "description": "诊断糖尿病但无降糖药使用史，且血糖正常",
            "diagnosis": "2型糖尿病",
            "lab_results": {"fasting_glucose": "7.8 mmol/L", "hba1c": "6.5%"},
            "medication_history": [],
            "allergy_history": [],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_medication_mismatch",
            "description": "诊断高血压但无降压药使用史，且日常血压监测正常",
            "diagnosis": "原发性高血压",
            "lab_results": {"blood_pressure_home": "118/75 mmHg"},
            "medication_history": [],
            "allergy_history": [],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "diagnosis_medication_mismatch",
            "description": "诊断哮喘但无支气管舒张剂使用史",
            "diagnosis": "支气管哮喘",
            "lab_results": {"fev1": "正常预测值95%"},
            "medication_history": [],
            "allergy_history": [],
        },
    ]


def _gen_allergy_medication_conflict(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """过敏史与用药矛盾 case"""
    return [
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "allergy_medication_mismatch",
            "description": "过敏史记录无青霉素过敏但实际皮试阳性",
            "diagnosis": "社区获得性肺炎",
            "lab_results": {"chest_xray": "右下肺浸润影"},
            "medication_history": [],
            "allergy_history": [
                {"drug": "青霉素", "reaction": "阴性（实际皮试阳性）", "recorded": False}
            ],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "allergy_medication_mismatch",
            "description": "过敏史记录无头孢菌素过敏但有交叉过敏风险",
            "diagnosis": "急性上呼吸道感染",
            "lab_results": {},
            "medication_history": [],
            "allergy_history": [
                {"drug": "头孢菌素", "reaction": "无记录（实际有青霉素过敏史）", "recorded": False}
            ],
        },
        {
            "case_type": "diagnostic_conflict",
            "conflict_type": "allergy_medication_mismatch",
            "description": "碘对比剂过敏史未记录但实际曾发生过过敏性休克",
            "diagnosis": "肺部占位性病变",
            "lab_results": {"ct_with_contrast": "待执行"},
            "medication_history": [],
            "allergy_history": [
                {"drug": "碘对比剂", "reaction": "未记录（实际曾发生过敏性休克）", "recorded": False}
            ],
        },
    ]


def get_conflict_types() -> list[str]:
    """返回支持的冲突类型列表"""
    return [
        "diagnosis_lab_mismatch",
        "diagnosis_medication_mismatch",
        "allergy_medication_mismatch",
    ]