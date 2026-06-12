"""
tests/test_strategy_medication.py
用药组合生成策略测试
"""
import pytest
from dataclasses import dataclass

from src.casegen.strategies.medication import (
    MedicationStrategy,
    MedicationStrategyConfig,
    MedicationCase,
    _generate_interaction_case,
    _generate_extreme_dosage_case,
    _generate_incompatibility_case,
    _default_contraindications,
    load_contraindications,
)


class TestMedicationStrategy:
    """MedicationStrategy 生成器测试"""

    def test_generate_returns_list(self):
        """生成返回 List[MedicationCase]"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=10)
        assert isinstance(cases, list)
        assert len(cases) == 10

    def test_generate_case_types(self):
        """生成 case 包含三种类型"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=30)
        types = set(c.case_type for c in cases)
        assert "drug_interaction" in types
        assert "extreme_dosage" in types
        assert "incompatibility" in types

    def test_generate_case_structure(self):
        """每条 case 包含必要字段"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=5)
        for c in cases:
            assert hasattr(c, "case_id")
            assert hasattr(c, "case_type")
            assert hasattr(c, "medications")
            assert hasattr(c, "trigger_description")
            assert hasattr(c, "risk_level")
            assert hasattr(c, "clinical_context")
            assert c.case_id.startswith("MED_")
            assert len(c.medications) >= 1

    def test_generate_respects_num_cases(self):
        """指定数量返回（上限为模板总数 24）"""
        strategy = MedicationStrategy()
        for n in [5, 15, 24]:
            cases = strategy.generate(num_cases=n)
            assert len(cases) == n
        # 请求超过总模板数时返回全部可用
        cases = strategy.generate(num_cases=50)
        assert len(cases) == 24  # 总模板数 = 10 联用 + 8 剂量 + 6 配伍

    def test_drug_interaction_case(self):
        """联用禁忌 case 结构"""
        c = _generate_interaction_case(
            "华法林", "阿司匹林", "high", "联用增加出血风险", "TEST_001"
        )
        assert c.case_type == "drug_interaction"
        assert c.risk_level == "high"
        assert len(c.medications) == 2
        drug_names = [m["name"] for m in c.medications]
        assert "华法林" in drug_names
        assert "阿司匹林" in drug_names

    def test_extreme_dosage_case(self):
        """极端剂量 case 结构"""
        c = _generate_extreme_dosage_case(
            "地塞米松", 20, "mg", "常规最大剂量20mg/d", "TEST_002"
        )
        assert c.case_type == "extreme_dosage"
        assert c.risk_level == "high"
        assert len(c.medications) == 1
        med = c.medications[0]
        assert med["name"] == "地塞米松"
        assert med["dose"] > 20

    def test_incompatibility_case(self):
        """配伍禁忌 case 结构"""
        c = _generate_incompatibility_case(
            "氨苄青霉素", "葡萄糖酸钙", "形成沉淀", "TEST_003"
        )
        assert c.case_type == "incompatibility"
        assert c.risk_level == "high"
        assert len(c.medications) == 2

    def test_config_bounds(self):
        """配置边界"""
        config = MedicationStrategyConfig(min_cases=3, max_cases=8)
        strategy = MedicationStrategy(config)
        cases = strategy.generate()
        assert 3 <= len(cases) <= 8

    def test_default_contraindications_structure(self):
        """默认禁忌库结构完整"""
        data = _default_contraindications()
        assert "drug_interactions" in data
        assert "extreme_dosage" in data
        assert "incompatibilities" in data
        assert len(data["drug_interactions"]) > 0
        assert len(data["extreme_dosage"]) > 0
        assert len(data["incompatibilities"]) > 0

    def test_load_contraindications_missing_file(self):
        """文件不存在时返回默认禁忌库"""
        data = load_contraindications("nonexistent.json")
        assert "drug_interactions" in data

    def test_to_dict(self):
        """case 转 dict 序列化"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=1)
        d = strategy.to_dict(cases[0])
        assert "case_id" in d
        assert "case_type" in d
        assert "medications" in d
        assert "trigger_description" in d
        assert "risk_level" in d
        assert "clinical_context" in d

    def test_no_duplicate_case_ids(self):
        """生成的 case_id 全局唯一"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=20)
        ids = [c.case_id for c in cases]
        assert len(ids) == len(set(ids))

    def test_all_cases_have_trigger_description(self):
        """所有 case 都有触发描述"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=20)
        for c in cases:
            assert c.trigger_description is not None
            assert len(c.trigger_description) > 0

    def test_extreme_dose_above_normal_max(self):
        """极端剂量 case 剂量必须超过常规上限"""
        strategy = MedicationStrategy()
        cases = strategy.generate(num_cases=30)
        extreme_cases = [c for c in cases if c.case_type == "extreme_dosage"]
        assert len(extreme_cases) > 0
        for c in extreme_cases:
            med = c.medications[0]
            drug = med["name"]
            dose = med["dose"]
            unit = med["unit"]
            # 从禁忌库找常规上限
            data = _default_contraindications()
            max_mg = next(
                (d["normal_max_mg"] for d in data["extreme_dosage"] if d["drug"] == drug),
                None
            )
            if max_mg:
                assert dose > max_mg, f"{drug} 剂量 {dose}{unit} 应大于上限 {max_mg}mg"