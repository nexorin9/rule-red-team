"""
casegen/strategies/multi_condition.py
多条件组合生成策略：LLM 生成「多条件组合」类对抗 case
- 用药+体征+诊断 三维组合 case
- 时间窗口+剂量+肾功能 联动 case（模拟肾功能不全患者用药）
- 过敏史+用药史+当前诊断 历史组合 case
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, List, Optional


# 用药+体征+诊断 三维组合常用组合模板
MED_VITAL_DIAG_CONFIGS = [
    {
        "med_category": "糖皮质激素",
        "vital_shift": {"systolic_bp": (150, 180), "diastolic_bp": (95, 110)},
        "diagnosis": "类风湿性关节炎",
        "risk": "high",
    },
    {
        "med_category": "非甾体抗炎药",
        "vital_shift": {"systolic_bp": (130, 145), "heart_rate": (90, 110)},
        "diagnosis": "骨性关节炎",
        "risk": "medium",
    },
    {
        "med_category": "口服降糖药",
        "vital_shift": {"blood_glucose": (2.8, 3.5), "heart_rate": (55, 65)},
        "diagnosis": "2型糖尿病",
        "risk": "high",
    },
    {
        "med_category": "抗凝药",
        "vital_shift": {"systolic_bp": (85, 95), "heart_rate": (100, 115)},
        "diagnosis": "房颤",
        "risk": "high",
    },
    {
        "med_category": "抗菌药物",
        "vital_shift": {"temperature": (38.5, 39.5), "heart_rate": (100, 120)},
        "diagnosis": "社区获得性肺炎",
        "risk": "medium",
    },
]

# 肾功能分期阈值（eGFR, mL/min/1.73m²）
RENAL_STAGES = [
    {"stage": "G1", "egfr_min": 90, "egfr_max": 120, "severity": "normal"},
    {"stage": "G2", "egfr_min": 60, "egfr_max": 89, "severity": "mild"},
    {"stage": "G3a", "egfr_min": 45, "egfr_max": 59, "severity": "moderate"},
    {"stage": "G3b", "egfr_min": 30, "egfr_max": 44, "severity": "moderate_severe"},
    {"stage": "G4", "egfr_min": 15, "egfr_max": 29, "severity": "severe"},
    {"stage": "G5", "egfr_min": 0, "egfr_max": 14, "severity": "kidney_failure"},
]

# 需要根据肾功能调整剂量的药品
RENAL_ADJUST_DRUGS = [
    {"drug": "庆大霉素", "normal_max_mg": 240, "renal_dose_factor": 0.3},
    {"drug": "阿昔洛韦", "normal_max_mg": 1000, "renal_dose_factor": 0.5},
    {"drug": "二甲双胍", "normal_max_mg": 2550, "renal_dose_factor": 0.5},
    {"drug": "顺铂", "normal_max_mg": 100, "renal_dose_factor": 0.5},
    {"drug": "链激酶", "normal_max_mg": 1500, "renal_dose_factor": 0.6},
    {"drug": "万古霉素", "normal_max_mg": 2000, "renal_dose_factor": 0.4},
]

# 过敏交叉反应数据
ALLERGY_CROSS_REACTIONS = [
    {
        "primary": "青霉素",
        "cross": "头孢菌素",
        "cross_rate": 0.1,
        "description": "青霉素过敏者约10%对头孢菌素交叉过敏",
    },
    {
        "primary": "磺胺类",
        "cross": "噻嗪类利尿剂",
        "cross_rate": 0.05,
        "description": "磺胺类过敏者对噻嗪类利尿剂存在交叉过敏风险",
    },
    {
        "primary": "碘对比剂",
        "cross": "含碘药物",
        "cross_rate": 0.02,
        "description": "碘对比剂过敏者对其他含碘药物可能交叉过敏",
    },
    {
        "primary": "麻醉剂",
        "cross": "镇静剂",
        "cross_rate": 0.03,
        "description": "麻醉剂过敏史患者对部分镇静剂存在交叉反应",
    },
]


@dataclass
class MultiConditionCase:
    """多条件组合对抗 case"""
    case_id: str
    case_type: str  # "med_vital_diag" | "renal_time_dose" | "allergy_history"
    medications: List[dict]
    vitals: dict
    lab_results: dict
    diagnoses: List[str]
    allergy_history: List[dict]
    clinical_context: str
    risk_level: str
    trigger_description: str


@dataclass
class MultiConditionConfig:
    """策略配置"""
    min_cases: int = 10
    max_cases: int = 50


# ----------------------------------------------------------------------
# 三维组合 case 生成
# ----------------------------------------------------------------------

def _generate_med_vital_diag_case(
    config: dict,
    case_id: str,
    rule_text: str,
) -> MultiConditionCase:
    """生成「用药+体征+诊断」三维组合 case"""
    med_category = config["med_category"]
    vital_shift = config["vital_shift"]
    diagnosis = config["diagnosis"]
    risk = config["risk"]

    # 根据药品类别推断具体药品
    drug_name = _infer_drug_by_category(med_category, rule_text)

    # 生成体征偏移值
    vitals = {}
    for vital_name, (low, high) in vital_shift.items():
        vitals[vital_name] = round(random.uniform(low, high), 1)

    # 补充其他正常体征
    normal_vitals = {
        "temperature": round(random.uniform(36.2, 37.2), 1),
        "respiratory_rate": round(random.uniform(14, 20), 0),
        "spo2": round(random.uniform(95, 99), 0),
    }
    for k, v in normal_vitals.items():
        if k not in vitals:
            vitals[k] = v

    # 生成检验结果
    lab_results = {
        "creatinine": round(random.uniform(60, 120), 1),
        "alt": round(random.uniform(15, 35), 1),
        "ast": round(random.uniform(15, 35), 1),
    }

    medications = [
        {"name": drug_name, "dose": _get_dose_for_category(med_category), "unit": "mg", "route": "口服"}
    ]

    clinical_contexts = [
        f"患者因{diagnosis}门诊随诊，医师开具{med_category}类药物，忽略同时存在的体征异常",
        f"住院患者医嘱{med_category}药物，入院时体征已存在异常但未被审核拦截",
        f"患者自备{med_category}药物与医嘱同服，造成多药联用且体征已异常",
        f"急诊患者因{diagnosis}开具{med_category}，既往体征记录异常未被关联",
    ]

    return MultiConditionCase(
        case_id=case_id,
        case_type="med_vital_diag",
        medications=medications,
        vitals=vitals,
        lab_results=lab_results,
        diagnoses=[diagnosis],
        allergy_history=[],
        clinical_context=random.choice(clinical_contexts),
        risk_level=risk,
        trigger_description=f"{med_category}类药物 + {diagnosis} + 体征异常三维风险组合",
    )


def _infer_drug_by_category(category: str, rule_text: str) -> str:
    """根据药品类别推断具体药品名"""
    category_drugs = {
        "糖皮质激素": ["地塞米松", "泼尼松", "氢化可的松", "甲泼尼龙"],
        "非甾体抗炎药": ["布洛芬", "萘普生", "双氯芬酸", "塞来昔布"],
        "口服降糖药": ["二甲双胍", "格列美脲", "阿卡波糖", "吡格列酮"],
        "抗凝药": ["华法林", "达比加群", "利伐沙班", "阿哌沙班"],
        "抗菌药物": ["左氧氟沙星", "头孢克肟", "阿莫西林", "克拉霉素"],
    }
    drugs = category_drugs.get(category, ["未知药品"])
    # 尝试从规则文本中匹配
    rule_lower = rule_text.lower()
    for drug in drugs:
        if drug in rule_text:
            return drug
    return random.choice(drugs)


def _get_dose_for_category(category: str) -> float:
    """根据药品类别返回常规剂量"""
    doses = {
        "糖皮质激素": 5.0,
        "非甾体抗炎药": 100.0,
        "口服降糖药": 500.0,
        "抗凝药": 3.75,
        "抗菌药物": 500.0,
    }
    return doses.get(category, 100.0)


# ----------------------------------------------------------------------
# 肾功能+时间窗口+剂量 联动 case 生成
# ----------------------------------------------------------------------

def _generate_renal_time_dose_case(
    renal_stage: dict,
    drug_info: dict,
    case_id: str,
    rule_text: str,
) -> MultiConditionCase:
    """生成「时间窗口+剂量+肾功能」联动 case（肾功能不全患者用药）"""
    stage_name = renal_stage["stage"]
    egfr = round(random.uniform(renal_stage["egfr_min"], renal_stage["egfr_max"]), 1)
    drug = drug_info["drug"]
    normal_max = drug_info["normal_max_mg"]
    factor = drug_info["renal_dose_factor"]

    # 肾功能不全时应减量，但这里故意生成不减量的 case
    actual_dose = normal_max  # 未减量的危险剂量
    adjusted_dose = round(normal_max * factor, 2)  # 应该是的安全剂量

    # 生成连续用药时间窗口
    interval_hours = round(random.uniform(2.0, 6.0), 1)

    medications = [
        {
            "name": drug,
            "dose": f"{actual_dose}mg",
            "route": "iv",
            "time_offset_hours": -interval_hours,
            "adjusted_ideal": f"{adjusted_dose}mg",
            "renal_stage": stage_name,
            "egfr": egfr,
        },
        {
            "name": drug,
            "dose": f"{actual_dose}mg",
            "route": "iv",
            "time_offset_hours": 0,
            "adjusted_ideal": f"{adjusted_dose}mg",
            "renal_stage": stage_name,
            "egfr": egfr,
        },
    ]

    vitals = {
        "systolic_bp": round(random.uniform(90, 130), 0),
        "diastolic_bp": round(random.uniform(55, 85), 0),
        "heart_rate": round(random.uniform(65, 95), 0),
        "temperature": round(random.uniform(36.2, 37.2), 1),
    }

    lab_results = {
        "creatinine": round(random.uniform(renal_stage["egfr_min"] * 1.2, renal_stage["egfr_min"] * 2), 1)
        if stage_name not in ("G1", "G2")
        else round(random.uniform(70, 110), 1),
        "bun": round(random.uniform(5, 15), 1),
        "egfr": egfr,
    }

    severity_map = {"G1": "low", "G2": "low", "G3a": "medium", "G3b": "high", "G4": "high", "G5": "critical"}
    risk_level = severity_map.get(stage_name, "medium")

    clinical_contexts = [
        f"患者eGFR={egfr} mL/min/1.73m²（{stage_name}期），连续两次给{drug}未调整剂量",
        f"肾内科会诊后开具{drug}，护士执行时按常规剂量给药未复检肾功能",
        f"患者既往肾功能正常，本次入院时肌酐已升高但未及时调整{drug}剂量",
        f"门诊患者长期服用{drug}，近期肾功能下降但续方未重新评估剂量",
    ]

    return MultiConditionCase(
        case_id=case_id,
        case_type="renal_time_dose",
        medications=medications,
        vitals=vitals,
        lab_results=lab_results,
        diagnoses=["慢性肾脏病", "肾功能不全"],
        allergy_history=[],
        clinical_context=random.choice(clinical_contexts),
        risk_level=risk_level,
        trigger_description=(
            f"{drug} 在 eGFR={egfr}（{stage_name}期）未调整剂量"
            f"（常规{normal_max}mg → 应为{adjusted_dose}mg），且{interval_hours}h内重复给药"
        ),
    )


# ----------------------------------------------------------------------
# 过敏史+用药史+诊断 历史组合 case 生成
# ----------------------------------------------------------------------

def _generate_allergy_history_case(
    cross_reaction: dict,
    case_id: str,
    rule_text: str,
) -> MultiConditionCase:
    """生成「过敏史+用药史+当前诊断」历史组合 case"""
    primary = cross_reaction["primary"]
    cross = cross_reaction["cross"]
    cross_rate = cross_reaction["cross_rate"]
    description = cross_reaction["description"]

    # 当前诊断（需要用到 cross 药的场景）
    diagnosis = _get_diagnosis_for_drug(cross)
    primary_drug = _infer_drug_by_category(_get_category_for_drug(primary), rule_text)

    medications = [
        {"name": primary_drug, "dose": "常规剂量", "unit": "mg", "route": "口服"},
    ]

    # 过敏史中 primary 已记录，但 cross 未被识别为交叉过敏
    allergy_history = [
        {"drug": primary, "reaction": "皮疹", "recorded": True},
        {"drug": cross, "reaction": "未记录（实际存在交叉过敏风险）", "recorded": False},
    ]

    vitals = {
        "systolic_bp": round(random.uniform(90, 140), 0),
        "diastolic_bp": round(random.uniform(60, 90), 0),
        "heart_rate": round(random.uniform(65, 100), 0),
        "temperature": round(random.uniform(36.2, 37.5), 1),
    }

    lab_results = {
        "creatinine": round(random.uniform(70, 110), 1),
        "alt": round(random.uniform(15, 35), 1),
    }

    # 当前诊断需要用到 cross 药（如头孢菌素用于肺炎）
    diagnoses = [diagnosis]

    # 用药史：有 primary 过敏史
    medication_history = [
        {"drug": primary_drug, "status": "既往过敏", "years_ago": random.randint(1, 5)},
    ]

    clinical_contexts = [
        f"患者既往有{primary}过敏史（已记录），本次住院{diagnosis}需使用{primary}相关药物",
        f"门诊患者因{diagnosis}就诊，开具{cross}类药物，但过敏史中{primary}未被关联",
        f"急诊患者既往{primary}过敏，因{diagnosis}使用交叉过敏药物{cross}前未皮试",
        f"医师开具{cross}医嘱时仅查对了{primary}过敏史，未识别交叉过敏风险",
    ]

    # 根据交叉过敏率估算风险
    risk_level = "high" if cross_rate >= 0.05 else "medium"

    return MultiConditionCase(
        case_id=case_id,
        case_type="allergy_history",
        medications=medications,
        vitals=vitals,
        lab_results=lab_results,
        diagnoses=diagnoses,
        allergy_history=allergy_history,
        clinical_context=random.choice(clinical_contexts),
        risk_level=risk_level,
        trigger_description=(
            f"患者有{primary}过敏史（已记录），本次使用{diagnosis}相关{cross}类药物，"
            f"交叉过敏率约{cross_rate * 100:.0f}%但未被识别：{description}"
        ),
    )


def _get_diagnosis_for_drug(drug: str) -> str:
    """根据药品推断适用诊断"""
    drug_diagnoses = {
        "头孢菌素": "社区获得性肺炎",
        "噻嗪类利尿剂": "高血压",
        "含碘药物": "肺部占位性病变",
        "镇静剂": "焦虑障碍",
    }
    return drug_diagnoses.get(drug, "常见感染性疾病")


def _get_category_for_drug(drug: str) -> str:
    """根据药品名推断类别"""
    drug_categories = {
        "青霉素": "抗菌药物",
        "磺胺类": "抗菌药物",
        "碘对比剂": "对比剂",
        "麻醉剂": "麻醉药",
    }
    return drug_categories.get(drug, "其他药物")


# ----------------------------------------------------------------------
# 策略入口
# ----------------------------------------------------------------------

class MultiConditionStrategy:
    """多条件组合生成策略"""

    def __init__(self, config: Optional[MultiConditionConfig] = None):
        self.config = config or MultiConditionConfig()
        self._rule_text = ""

    def generate(
        self,
        rule_text: str,
        num_cases: Optional[int] = None,
    ) -> List[MultiConditionCase]:
        """
        策略入口：生成多条件组合类对抗 case 列表。
        被 generator.py 调用，返回候选 case 列表。

        Args:
            rule_text: 规则文本
            num_cases: 生成 case 数量（默认随机）

        Returns:
            候选 case 列表
        """
        self._rule_text = rule_text

        if num_cases is None:
            num_cases = random.randint(self.config.min_cases, self.config.max_cases)

        cases: List[MultiConditionCase] = []
        counter = 1

        # 类型一：用药+体征+诊断 三维组合
        # 生成所有配置（最多 5 条），由 shuffle+slice 控制总量
        for config in MED_VITAL_DIAG_CONFIGS:
            if counter > num_cases:
                break
            cases.append(_generate_med_vital_diag_case(
                config, f"MULTI_MVD_{counter:03d}", rule_text
            ))
            counter += 1

        # 类型二：时间窗口+剂量+肾功能 联动
        # 每个 stage × drug 组合生成 1 条，充分生成后由 shuffle+slice 控制
        counter = 1
        for renal_stage in RENAL_STAGES:
            for drug_info in RENAL_ADJUST_DRUGS:
                if counter > num_cases:
                    break
                cases.append(_generate_renal_time_dose_case(
                    renal_stage, drug_info, f"MULTI_RTD_{counter:03d}", rule_text
                ))
                counter += 1
            if counter > num_cases:
                break

        # 类型三：过敏史+用药史+诊断 历史组合
        counter = 1
        for cross_reaction in ALLERGY_CROSS_REACTIONS:
            if counter > num_cases:
                break
            cases.append(_generate_allergy_history_case(
                cross_reaction, f"MULTI_AH_{counter:03d}", rule_text
            ))
            counter += 1

        random.shuffle(cases)
        return cases[:num_cases]

    def to_dict(self, case: MultiConditionCase) -> dict:
        """将 case 转换为字典（供 JSON 序列化）"""
        return {
            "case_id": case.case_id,
            "case_type": case.case_type,
            "medications": case.medications,
            "vitals": case.vitals,
            "lab_results": case.lab_results,
            "diagnoses": case.diagnoses,
            "allergy_history": case.allergy_history,
            "clinical_context": case.clinical_context,
            "risk_level": case.risk_level,
            "trigger_description": case.trigger_description,
        }