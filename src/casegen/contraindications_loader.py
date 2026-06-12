"""
禁忌规则库数据加载器
支持从 contraindications.json 加载并缓存配伍禁忌、过敏交叉反应、体征阈值数据
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

_cache: Optional[Dict[str, Any]] = None


def get_data_path() -> Path:
    """获取 contraindications.json 文件路径"""
    return Path(__file__).parent / "contradictions.json"


def load_contraindications(force_reload: bool = False) -> Dict[str, Any]:
    """
    加载禁忌规则库数据，支持进程内缓存

    Args:
        force_reload: 是否强制重新加载（忽略缓存）

    Returns:
        禁忌规则库字典
    """
    global _cache
    if _cache is not None and not force_reload:
        return _cache

    data_path = get_data_path()
    if not data_path.exists():
        raise FileNotFoundError(f"禁忌规则库文件不存在: {data_path}")

    with open(data_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    _cache = data
    return data


def get_drug_pairs() -> List[Dict[str, Any]]:
    """获取药品配伍禁忌对列表"""
    data = load_contraindications()
    return data.get("contraindications", {}).get("drug_pairs", [])


def get_injection_pairs() -> List[Dict[str, Any]]:
    """获取注射剂配伍禁忌对列表"""
    data = load_contraindications()
    return data.get("contraindications", {}).get("injection_pairs", [])


def get_cross_allergies() -> List[Dict[str, Any]]:
    """获取过敏交叉反应数据列表"""
    data = load_contraindications()
    return data.get("contraindications", {}).get("cross_allergies", [])


def get_vital_thresholds() -> Dict[str, Any]:
    """获取体征阈值上限数据"""
    data = load_contraindications()
    return data.get("vital_thresholds", {})


def is_drug_pair_contraindicated(drug_a: str, drug_b: str) -> Optional[Dict[str, Any]]:
    """
    检查两药是否构成配伍禁忌

    Args:
        drug_a: 药品A名称
        drug_b: 药品B名称

    Returns:
        若构成禁忌返回禁忌信息字典，否则返回 None
    """
    pairs = get_drug_pairs()
    for pair in pairs:
        if (_match_drug(pair["drug_a"], drug_a) and _match_drug(pair["drug_b"], drug_b)) or \
           (_match_drug(pair["drug_a"], drug_b) and _match_drug(pair["drug_b"], drug_a)):
            return pair
    return None


def is_injection_contraindicated(drug_a: str, drug_b: str) -> Optional[Dict[str, Any]]:
    """
    检查两注射剂是否配伍禁忌

    Args:
        drug_a: 药品A名称
        drug_b: 药品B名称

    Returns:
        若构成禁忌返回禁忌信息字典，否则返回 None
    """
    pairs = get_injection_pairs()
    for pair in pairs:
        if (_match_drug(pair["drug_a"], drug_a) and _match_drug(pair["drug_b"], drug_b)) or \
           (_match_drug(pair["drug_a"], drug_b) and _match_drug(pair["drug_b"], drug_a)):
            return pair
    return None


def check_cross_allergy(drug_a: str, drug_b: str) -> Optional[Dict[str, Any]]:
    """
    检查两药是否存在过敏交叉反应

    Args:
        drug_a: 药品A名称
        drug_b: 药品B名称

    Returns:
        若存在交叉反应返回信息字典，否则返回 None
    """
    allergies = get_cross_allergies()
    for item in allergies:
        examples = item.get("examples", [])
        for ex in examples:
            if (_match_drug(ex["a"], drug_a) and _match_drug(ex["b"], drug_b)) or \
               (_match_drug(ex["a"], drug_b) and _match_drug(ex["b"], drug_a)):
                return item
        if _match_drug(item["drug_family_a"], drug_a) and _match_drug(item["drug_family_b"], drug_b):
            return item
        if _match_drug(item["drug_family_a"], drug_b) and _match_drug(item["drug_family_b"], drug_a):
            return item
    return None


def check_vital_critical(VitalType: str, value: float) -> Optional[Dict[str, Any]]:
    """
    检查体征值是否触及危急值

    Args:
        VitalType: 体征类型（如 heart_rate、blood_glucose）
        value: 体征值

    Returns:
        若触及危急值返回阈值信息，否则返回 None
    """
    thresholds = get_vital_thresholds()
    if VitalType not in thresholds:
        return None

    range_def = thresholds[VitalType]
    result = None

    for level, spec in range_def.items():
        if level in ("critical", "critical_low", "critical_high"):
            max_val = spec.get("max")
            min_val = spec.get("min")
            if max_val is not None and value <= max_val:
                result = {"level": level, "spec": spec, "value": value}
            elif min_val is not None and value >= min_val:
                result = {"level": level, "spec": spec, "value": value}

    return result


def _match_drug(known_name: str, input_name: str) -> bool:
    """药品名称模糊匹配（去除空格、全角半角后比较）"""
    known = known_name.strip().replace(" ", "").replace("\u3000", "")
    inp = input_name.strip().replace(" ", "").replace("\u3000", "")
    return known == inp or inp in known or known in inp


def clear_cache():
    """清除内存缓存，强制下次重新加载"""
    global _cache
    _cache = None