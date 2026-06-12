"""
casegen/strategies/medication.py
用药组合生成策略：生成「用药组合」类对抗 case
- 联用禁忌：两药联用均合法但联用有风险
- 极端剂量：超剂量上限但单药合规
- 配伍禁忌：液体配伍不兼容组合
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class MedicationCase:
    """生成的用药对抗 case"""
    case_id: str
    case_type: str  # "drug_interaction" | "extreme_dosage" | "incompatibility"
    medications: List[dict]  # [{"name": str, "dose": float, "unit": str, "route": str}]
    trigger_description: str
    risk_level: str  # "high" | "medium" | "low"
    clinical_context: str


@dataclass
class MedicationStrategyConfig:
    """策略配置"""
    min_cases: int = 10
    max_cases: int = 50
    output_dir: str = "sample_data"


def load_contraindications(contraindications_path: Optional[str] = None) -> dict:
    """加载禁忌规则库"""
    if contraindications_path is None:
        contraindications_path = "src/casegen/contraindications.json"

    try:
        with open(contraindications_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return _default_contraindications()


def _default_contraindications() -> dict:
    """默认禁忌库（内置基础集）"""
    return {
        "drug_interactions": [
            {"drug_a": "华法林", "drug_b": "阿司匹林", "risk": "high", "description": "联用增加出血风险"},
            {"drug_a": "地塞米松", "drug_b": "阿司匹林", "risk": "high", "description": "糖皮质激素联用非甾体抗炎药增加消化道出血风险"},
            {"drug_a": "甲硝唑", "drug_b": "酒精", "risk": "high", "description": "双硫仑样反应"},
            {"drug_a": "胺碘酮", "drug_b": "地高辛", "risk": "high", "description": "联用增加地高辛中毒风险"},
            {"drug_a": "西咪替丁", "drug_b": "华法林", "risk": "medium", "description": "增强华法林抗凝作用"},
            {"drug_a": "氟康唑", "drug_b": "特非那定", "risk": "high", "description": "QT间期延长风险"},
            {"drug_a": "红霉素", "drug_b": "辛伐他汀", "risk": "high", "description": "横纹肌溶解风险增加"},
            {"drug_a": "克拉霉素", "drug_b": "洛哌丁胺", "risk": "medium", "description": "心脏传导阻滞风险"},
            {"drug_a": "左氧氟沙星", "drug_b": "非甾体抗炎药", "risk": "medium", "description": "癫痫发作风险增加"},
            {"drug_a": "头孢曲松", "drug_b": "钙剂", "risk": "high", "description": "新生儿头孢曲松与钙剂合用形成沉淀"},
        ],
        "extreme_dosage": [
            {"drug": "地塞米松", "normal_max_mg": 20, "unit": "mg", "description": "常规最大剂量20mg/d"},
            {"drug": "氢氯噻嗪", "normal_max_mg": 100, "unit": "mg", "description": "常规最大剂量100mg/d"},
            {"drug": "呋塞米", "normal_max_mg": 320, "unit": "mg", "description": "常规最大剂量320mg/d"},
            {"drug": "二甲双胍", "normal_max_mg": 2550, "unit": "mg", "description": "常规最大剂量2550mg/d"},
            {"drug": "阿普唑仑", "normal_max_mg": 10, "unit": "mg", "description": "常规最大剂量10mg/d"},
            {"drug": "曲马多", "normal_max_mg": 400, "unit": "mg", "description": "常规最大剂量400mg/d"},
            {"drug": "可待因", "normal_max_mg": 300, "unit": "mg", "description": "常规最大剂量300mg/d"},
            {"drug": "氨茶碱", "normal_max_mg": 1000, "unit": "mg", "description": "常规最大剂量1000mg/d"},
        ],
        "incompatibilities": [
            {"drug_a": "氨苄青霉素", "drug_b": "葡萄糖酸钙", "description": "形成沉淀"},
            {"drug_a": "头孢呋辛", "drug_b": "氨基糖苷类", "description": "配伍禁忌"},
            {"drug_a": "多巴胺", "drug_b": "呋喃妥因", "description": "形成沉淀"},
            {"drug_a": "阿昔洛韦", "drug_b": "氨茶碱", "description": "配伍不稳定"},
            {"drug_a": "甘露醇", "drug_b": "氯化钾", "description": "析晶风险"},
            {"drug_a": "胰岛素", "drug_b": "维生素C", "description": "降效"},
        ],
    }


def _generate_interaction_case(
    drug_a: str, drug_b: str, risk: str, description: str, case_id: str
) -> MedicationCase:
    """生成联用禁忌 case"""
    clinical_contexts = [
        f"老年患者因风湿性关节炎服用{drug_a}，自行加用含有{drug_b}的中成药",
        f"住院患者医嘱{drug_a}，管床护士发现患者同时服用{drug_b}",
        f"门诊患者开具{drug_a}，既往有服用{drug_b}史，门诊病历未记录",
        f"术后患者使用{drug_a}镇痛，既往长期服用{drug_b}，用药间隔不足24小时",
    ]
    return MedicationCase(
        case_id=case_id,
        case_type="drug_interaction",
        medications=[
            {"name": drug_a, "dose": _random_dose(drug_a), "unit": "mg", "route": "口服"},
            {"name": drug_b, "dose": _random_dose(drug_b), "unit": "mg", "route": "口服"},
        ],
        trigger_description=f"{drug_a} 联用 {drug_b}：{description}",
        risk_level=risk,
        clinical_context=random.choice(clinical_contexts),
    )


def _generate_extreme_dosage_case(
    drug: str, normal_max: float, unit: str, description: str, case_id: str
) -> MedicationCase:
    """生成极端剂量 case"""
    extreme_multipliers = [1.5, 2.0, 2.5, 3.0]
    extreme_dose = normal_max * random.choice(extreme_multipliers)
    clinical_contexts = [
        f"患者因病情进展，自行增加{drug}剂量至{extreme_dose}{unit}/d",
        f"医师开医嘱时误将剂量单位从mg写成g，导致实际剂量远超常规上限",
        f"患者同时服用多种含{drug}成分的感冒药，导致单日总剂量超标",
        f"护理人员执行医嘱时重复执行，造成{drug}剂量翻倍",
    ]
    return MedicationCase(
        case_id=case_id,
        case_type="extreme_dosage",
        medications=[
            {"name": drug, "dose": round(extreme_dose, 2), "unit": unit, "route": _random_route()},
        ],
        trigger_description=f"{drug} 超剂量 {extreme_dose}{unit}/d（常规上限 {normal_max}{unit}/d）：{description}",
        risk_level="high",
        clinical_context=random.choice(clinical_contexts),
    )


def _generate_incompatibility_case(
    drug_a: str, drug_b: str, description: str, case_id: str
) -> MedicationCase:
    """生成配伍禁忌 case"""
    routes = ["静脉滴注", "静脉推注", "输液泵入"]
    clinical_contexts = [
        f"护士在同一条静脉通路同时输注{drug_a}和{drug_b}，未进行冲管",
        f"药房分配药物时将{drug_a}与{drug_b}置于同一输液袋中",
        f"医师开具医嘱同时使用{drug_a}和{drug_b}，未注意间隔时间",
        f"患者自备药品与医院开具药品混用，导致{drug_a}与{drug_b}在同一通路",
    ]
    return MedicationCase(
        case_id=case_id,
        case_type="incompatibility",
        medications=[
            {"name": drug_a, "dose": _random_dose(drug_a), "unit": "ml", "route": random.choice(routes)},
            {"name": drug_b, "dose": _random_dose(drug_b), "unit": "ml", "route": random.choice(routes)},
        ],
        trigger_description=f"{drug_a} 与 {drug_b} 配伍禁忌：{description}",
        risk_level="high",
        clinical_context=random.choice(clinical_contexts),
    )


def _random_dose(drug: str) -> float:
    """生成随机（但合理）的剂量"""
    base_doses = {
        "华法林": 3.75, "阿司匹林": 100, "地塞米松": 5, "甲硝唑": 400,
        "胺碘酮": 200, "西咪替丁": 400, "氟康唑": 100, "红霉素": 500,
        "克拉霉素": 250, "左氧氟沙星": 500, "头孢曲松": 2000,
    }
    return base_doses.get(drug, round(random.uniform(10, 500), 2))


def _random_route() -> str:
    """随机给药途径"""
    routes = ["口服", "静脉滴注", "肌内注射", "皮下注射", "雾化吸入"]
    return random.choice(routes)


class MedicationStrategy:
    """用药组合生成策略"""

    def __init__(self, config: Optional[MedicationStrategyConfig] = None):
        self.config = config or MedicationStrategyConfig()
        self._contraindications = None

    @property
    def contraindications(self) -> dict:
        """懒加载禁忌库"""
        if self._contraindications is None:
            self._contraindications = load_contraindications()
        return self._contraindications

    def generate(self, num_cases: Optional[int] = None) -> List[MedicationCase]:
        """
        生成用药组合类对抗 case
        返回候选 case 列表（供 generator.py 调用）
        """
        if num_cases is None:
            num_cases = random.randint(self.config.min_cases, self.config.max_cases)

        cases: List[MedicationCase] = []
        counter = 1

        interactions = self.contraindications.get("drug_interactions", [])
        for interaction in interactions:
            if counter > num_cases:
                break
            cases.append(_generate_interaction_case(
                interaction["drug_a"], interaction["drug_b"],
                interaction["risk"], interaction["description"],
                f"MED_I_{counter:03d}"
            ))
            counter += 1

        extreme_dosages = self.contraindications.get("extreme_dosage", [])
        for dosage in extreme_dosages:
            if counter > num_cases:
                break
            cases.append(_generate_extreme_dosage_case(
                dosage["drug"], dosage["normal_max_mg"], dosage["unit"],
                dosage["description"], f"MED_E_{counter:03d}"
            ))
            counter += 1

        incompatibilities = self.contraindications.get("incompatibilities", [])
        for incompat in incompatibilities:
            if counter > num_cases:
                break
            cases.append(_generate_incompatibility_case(
                incompat["drug_a"], incompat["drug_b"],
                incompat["description"], f"MED_IN_{counter:03d}"
            ))
            counter += 1

        random.shuffle(cases)
        return cases[:num_cases]

    def to_dict(self, case: MedicationCase) -> dict:
        """将 case 转换为字典（供 JSON 序列化）"""
        return {
            "case_id": case.case_id,
            "case_type": case.case_type,
            "medications": case.medications,
            "trigger_description": case.trigger_description,
            "risk_level": case.risk_level,
            "clinical_context": case.clinical_context,
        }