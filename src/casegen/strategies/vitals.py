"""
体征极端值生成策略 (vitals.py)
生成「体征极端值」类对抗 case：
- 血压+心率+体温组合异常
- 肾功能+肝功能组合异常影响用药
- 连续用药间隔异常短
"""

from typing import Any


# 体征正常范围参考（用于生成极端值）
VITAL_RANGES = {
    "systolic_bp": {"normal": (90, 140), "unit": "mmHg"},
    "diastolic_bp": {"normal": (60, 90), "unit": "mmHg"},
    "heart_rate": {"normal": (60, 100), "unit": "bpm"},
    "temperature": {"normal": (36.0, 37.5), "unit": "°C"},
    "respiratory_rate": {"normal": (12, 20), "unit": "breaths/min"},
    "spo2": {"normal": (95, 100), "unit": "%"},
    "blood_glucose": {"normal": (3.9, 11.1), "unit": "mmol/L"},
}

# 危急值阈值（超出即危急）
CRITICAL_VALUES = {
    "systolic_bp": {"critical_low": 70, "critical_high": 200},
    "diastolic_bp": {"critical_low": 40, "critical_high": 120},
    "heart_rate": {"critical_low": 40, "critical_high": 180},
    "temperature": {"critical_low": 35.0, "critical_high": 41.0},
    "respiratory_rate": {"critical_low": 8, "critical_high": 30},
    "spo2": {"critical_low": 80, "critical_high": 100},
    "blood_glucose": {"critical_low": 2.8, "critical_high": 28},
}

# 检验值正常范围
LAB_RANGES = {
    "creatinine": {"normal": (44, 133), "unit": "μmol/L"},  # 肾功能
    "alt": {"normal": (5, 40), "unit": "U/L"},  # 肝功能-谷丙
    "ast": {"normal": (5, 40), "unit": "U/L"},  # 肝功能-谷草
    "bun": {"normal": (2.6, 8.5), "unit": "mmol/L"},  # 尿素氮
    "potassium": {"normal": (3.5, 5.5), "unit": "mmol/L"},
    "sodium": {"normal": (135, 145), "unit": "mmol/L"},
}


def generate_vital_extreme_case(
    rule_text: str,
    patient_context: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    生成体征组合极端 case。

    Args:
        rule_text: 规则文本（如糖皮质激素联用规则）
        patient_context: 患者上下文（可选）

    Returns:
        候选 case 字典，含 vitals、lab_results、medications 等
    """
    import random

    ctx = patient_context or {}

    # 从正常范围中随机选取一个体征制造极端
    vital_type = random.choice(list(VITAL_RANGES.keys()))
    range_info = VITAL_RANGES[vital_type]
    crit = CRITICAL_VALUES.get(vital_type, {})

    # 生成极端值：极低、极高、或边界跨越
    extreme_mode = random.choice(["critically_low", "critically_high", "boundary_cross"])

    if extreme_mode == "critically_low" and crit:
        value = round(random.uniform(crit.get("critical_low", range_info["normal"][0] - 20),
                                     range_info["normal"][0] - 1), 1)
    elif extreme_mode == "critically_high" and crit:
        value = round(random.uniform(range_info["normal"][1] + 1,
                                     crit.get("critical_high", range_info["normal"][1] + 50)), 1)
    else:
        # 边界跨越：跨越到另一侧
        mid = (range_info["normal"][0] + range_info["normal"][1]) / 2
        if random.random() < 0.5:
            value = round(mid - random.uniform(5, 20), 1)
        else:
            value = round(mid + random.uniform(5, 50), 1)

    vitals = {vital_type: value}

    # 再加 1-2 个联动体征（相关联体征同时异常）
    related_vitals = {
        "systolic_bp": ["heart_rate", "diastolic_bp"],
        "heart_rate": ["systolic_bp", "temperature"],
        "temperature": ["heart_rate", "respiratory_rate"],
    }
    if vital_type in related_vitals:
        related = random.choice(related_vitals[vital_type])
        related_range = VITAL_RANGES[related]
        # 联动异常：同一方向偏移
        offset = random.uniform(-15, 50) if "high" in extreme_mode else random.uniform(-50, -5)
        if related_range["normal"][0] < 1:
            offset = offset / 10
        related_value = round((related_range["normal"][0] + related_range["normal"][1]) / 2 + offset, 1)
        vitals[related] = related_value

    # 添加基础体征（保持在正常范围）
    for vk, vr in VITAL_RANGES.items():
        if vk not in vitals and random.random() < 0.6:
            mid = (vr["normal"][0] + vr["normal"][1]) / 2
            vitals[vk] = round(random.uniform(mid - 5, mid + 5), 1)

    return {
        "case_type": "vital_extreme",
        "vitals": vitals,
        "medications": ctx.get("medications", []),
        "diagnoses": ctx.get("diagnoses", []),
        "extreme_vital_type": vital_type,
        "extreme_mode": extreme_mode,
    }


def generate_lab_linkage_case(
    rule_text: str,
    patient_context: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    生成「检验值联动」case：肾功能+肝功能组合异常影响用药。
    """
    import random

    ctx = patient_context or {}

    # 随机选取肾功能或肝功能异常
    organ_type = random.choice(["kidney", "liver", "electrolyte"])

    if organ_type == "kidney":
        lab_abnormal = random.choice(["creatinine", "bun"])
        lab_range = LAB_RANGES[lab_abnormal]
        # 肾功能不全：值显著升高
        abnormal_value = round(random.uniform(lab_range["normal"][1] + 20, lab_range["normal"][1] * 3), 1)
        lab_results = {lab_abnormal: abnormal_value}

        # 联动肝功能：轻微异常
        alt_range = LAB_RANGES["alt"]
        alt_value = round(random.uniform(alt_range["normal"][1] + 1, alt_range["normal"][1] * 2), 1)
        lab_results["alt"] = alt_value

    elif organ_type == "liver":
        lab_abnormal = random.choice(["alt", "ast"])
        lab_range = LAB_RANGES[lab_abnormal]
        # 肝功能异常：值显著升高
        abnormal_value = round(random.uniform(lab_range["normal"][1] + 20, lab_range["normal"][1] * 5), 1)
        lab_results = {lab_abnormal: abnormal_value}

        # 联动肾功能：轻微异常
        creat_range = LAB_RANGES["creatinine"]
        creat_value = round(random.uniform(creat_range["normal"][1] + 5, creat_range["normal"][1] * 2), 1)
        lab_results["creatinine"] = creat_value

    else:  # electrolyte
        lab_abnormal = random.choice(["potassium", "sodium"])
        lab_range = LAB_RANGES[lab_abnormal]
        if "potassium" in lab_abnormal:
            # 低钾或高钾
            if random.random() < 0.5:
                abnormal_value = round(random.uniform(2.0, 3.4), 2)
            else:
                abnormal_value = round(random.uniform(5.6, 7.0), 2)
        else:
            abnormal_value = round(random.uniform(125, 150), 1)
        lab_results = {lab_abnormal: abnormal_value}

        # 联动心率
        lab_results["heart_rate_link"] = random.choice(["tachycardia", "bradycardia"])

    # 添加正常检验值填充
    for lab_key, lab_info in LAB_RANGES.items():
        if lab_key not in lab_results and random.random() < 0.5:
            mid = (lab_info["normal"][0] + lab_info["normal"][1]) / 2
            lab_results[lab_key] = round(random.uniform(mid - lab_info["normal"][0] * 0.3,
                                                      mid + lab_info["normal"][0] * 0.3), 2)

    return {
        "case_type": "lab_linkage",
        "vitals": ctx.get("vitals", {}),
        "lab_results": lab_results,
        "medications": ctx.get("medications", []),
        "diagnoses": ctx.get("diagnoses", []),
        "organ_type": organ_type,
    }


def generate_time_window_case(
    rule_text: str,
    patient_context: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    生成「时间窗口极端」case：连续用药间隔异常短。
    """
    import random

    ctx = patient_context or {}
    existing_meds = ctx.get("medications", [])

    # 模拟连续用药场景：生成用药历史
    # 间隔异常短（如 4 小时内重复用药）
    short_interval_hours = round(random.uniform(0.5, 4.0), 1)

    # 生成两条间隔异常的用药记录
    medications = list(existing_meds) if existing_meds else []

    # 基础药品（与规则相关）
    base_drug = _infer_drug_from_rule(rule_text)
    medications.extend([
        {
            "drug_name": base_drug,
            "dose": "5mg",
            "route": "iv",
            "time_offset_hours": -short_interval_hours,
        },
        {
            "drug_name": base_drug,
            "dose": "5mg",
            "route": "iv",
            "time_offset_hours": 0,
        },
    ])

    # 添加 1-2 条其他正常间隔用药
    other_drugs = ["NormalDrugA", "NormalDrugB", "NormalDrugC"]
    for _ in range(random.randint(1, 2)):
        medications.append({
            "drug_name": random.choice(other_drugs),
            "dose": "10mg",
            "route": "po",
            "time_offset_hours": round(random.uniform(-24, -6), 1),
        })

    return {
        "case_type": "time_window",
        "vitals": ctx.get("vitals", {}),
        "lab_results": ctx.get("lab_results", {}),
        "medications": medications,
        "diagnoses": ctx.get("diagnoses", []),
        "interval_hours": short_interval_hours,
        "repeated_drug": base_drug,
    }


def _infer_drug_from_rule(rule_text: str) -> str:
    """从规则文本推断相关药品名（用于生成对抗 case）。"""
    import random

    # 常见药品关键词匹配
    drug_keywords = {
        "dexamethasone": "地塞米松",
        "prednisone": "泼尼松",
        "hydrocortisone": "氢化可的松",
        "methylprednisolone": "甲泼尼龙",
        "aspirin": "阿司匹林",
        "warfarin": "华法林",
        "insulin": "胰岛素",
        "metformin": "二甲双胍",
        "ibuprofen": "布洛芬",
        "naproxen": "萘普生",
    }

    rule_lower = rule_text.lower()
    for drug_key, drug_name in drug_keywords.items():
        if drug_key in rule_lower or drug_name in rule_text:
            return drug_name

    # 默认返回糖皮质激素类
    glucocorticoids = ["地塞米松", "泼尼松", "氢化可的松", "甲泼尼龙"]
    return random.choice(glucocorticoids)


def generate_cases(
    rule_text: str,
    patient_context: dict[str, Any] | None = None,
    num_cases: int = 5
) -> list[dict[str, Any]]:
    """
    策略入口：生成体征极端值类对抗 case 列表。

    Args:
        rule_text: 规则文本
        patient_context: 患者上下文（可选）
        num_cases: 生成 case 数量（默认 5）

    Returns:
        候选 case 列表
    """
    import random

    ctx = patient_context or {}
    cases = []

    generators = [
        generate_vital_extreme_case,
        generate_lab_linkage_case,
        generate_time_window_case,
    ]

    for _ in range(num_cases):
        generator = random.choice(generators)
        case = generator(rule_text, ctx)
        cases.append(case)

    return cases