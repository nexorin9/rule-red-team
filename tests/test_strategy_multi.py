"""
tests/test_strategy_multi.py
多条件组合生成策略测试
"""
import pytest

from src.casegen.strategies.multi_condition import (
    MultiConditionStrategy,
    MultiConditionConfig,
    MultiConditionCase,
    MED_VITAL_DIAG_CONFIGS,
    RENAL_STAGES,
    RENAL_ADJUST_DRUGS,
    ALLERGY_CROSS_REACTIONS,
    _generate_med_vital_diag_case,
    _generate_renal_time_dose_case,
    _generate_allergy_history_case,
)


class TestMultiConditionStrategy:
    """MultiConditionStrategy 生成器测试"""

    def test_generate_returns_list(self):
        """生成返回 List[MultiConditionCase]"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=10)
        assert isinstance(cases, list)
        assert len(cases) == 10

    def test_generate_case_types(self):
        """生成 case 包含三种类型"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=30)
        types = set(c.case_type for c in cases)
        assert "med_vital_diag" in types
        assert "renal_time_dose" in types
        assert "allergy_history" in types

    def test_generate_case_structure(self):
        """每条 case 包含必要字段"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=5)
        for c in cases:
            assert hasattr(c, "case_id")
            assert hasattr(c, "case_type")
            assert hasattr(c, "medications")
            assert hasattr(c, "vitals")
            assert hasattr(c, "lab_results")
            assert hasattr(c, "diagnoses")
            assert hasattr(c, "allergy_history")
            assert hasattr(c, "clinical_context")
            assert hasattr(c, "risk_level")
            assert hasattr(c, "trigger_description")

    def test_generate_respects_num_cases(self):
        """指定数量返回"""
        strategy = MultiConditionStrategy()
        for n in [5, 15]:
            cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=n)
            assert len(cases) == n

    def test_case_id_prefix(self):
        """case_id 有正确前缀"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=20)
        prefixes = set(c.case_id.split("_")[0] for c in cases)
        assert "MULTI" in prefixes

    def test_config_bounds(self):
        """配置边界"""
        config = MultiConditionConfig(min_cases=3, max_cases=8)
        strategy = MultiConditionConfig(config)
        # 使用 MultiConditionStrategy
        strat = MultiConditionStrategy(config)
        cases = strat.generate(rule_text="糖皮质激素联用规则")
        assert 3 <= len(cases) <= 8

    def test_to_dict(self):
        """case 转 dict 序列化"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=1)
        d = strategy.to_dict(cases[0])
        assert "case_id" in d
        assert "case_type" in d
        assert "medications" in d
        assert "vitals" in d
        assert "lab_results" in d
        assert "diagnoses" in d
        assert "allergy_history" in d
        assert "clinical_context" in d
        assert "risk_level" in d
        assert "trigger_description" in d

    def test_no_duplicate_case_ids(self):
        """生成的 case_id 全局唯一"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=20)
        ids = [c.case_id for c in cases]
        assert len(ids) == len(set(ids))

    def test_all_cases_have_trigger_description(self):
        """所有 case 都有触发描述"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=20)
        for c in cases:
            assert c.trigger_description is not None
            assert len(c.trigger_description) > 0

    def test_med_vital_diag_cases_have_vitals_and_diagnoses(self):
        """med_vital_diag 类型 case 包含体征和诊断"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=30)
        med_vital_cases = [c for c in cases if c.case_type == "med_vital_diag"]
        assert len(med_vital_cases) > 0
        for c in med_vital_cases:
            assert len(c.vitals) > 0
            assert len(c.diagnoses) > 0
            assert len(c.medications) > 0

    def test_renal_time_dose_cases_have_renal_info(self):
        """renal_time_dose 类型 case 包含肾功能信息"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=30)
        renal_cases = [c for c in cases if c.case_type == "renal_time_dose"]
        assert len(renal_cases) > 0
        for c in renal_cases:
            assert len(c.lab_results) > 0
            assert "egfr" in c.lab_results or "creatinine" in c.lab_results
            # 应该有两条间隔异常的用药记录
            assert len(c.medications) >= 2
            # 两条记录的 time_offset_hours 应该不同
            offsets = [m.get("time_offset_hours", 0) for m in c.medications]
            assert len(set(offsets)) > 1 or len(offsets) == 1

    def test_allergy_history_cases_have_allergy_info(self):
        """allergy_history 类型 case 包含过敏史"""
        strategy = MultiConditionStrategy()
        cases = strategy.generate(rule_text="糖皮质激素联用规则", num_cases=30)
        allergy_cases = [c for c in cases if c.case_type == "allergy_history"]
        assert len(allergy_cases) > 0
        for c in allergy_cases:
            assert len(c.allergy_history) > 0
            # 至少有一条过敏史是 recorded=False（未被记录）
            unrecorded = [a for a in c.allergy_history if not a.get("recorded", True)]
            assert len(unrecorded) > 0


class TestMedVitalDiagCase:
    """三维组合 case 生成测试"""

    def test_med_vital_diag_case_structure(self):
        """三维组合 case 结构正确"""
        config = MED_VITAL_DIAG_CONFIGS[0]
        case = _generate_med_vital_diag_case(config, "TEST_MVD_001", "糖皮质激素联用规则")
        assert case.case_type == "med_vital_diag"
        assert case.case_id == "TEST_MVD_001"
        assert len(case.medications) >= 1
        assert len(case.vitals) > 0
        assert len(case.diagnoses) >= 1

    def test_med_vital_diag_case_has_clinical_context(self):
        """三维组合 case 有临床上下文"""
        config = MED_VITAL_DIAG_CONFIGS[0]
        case = _generate_med_vital_diag_case(config, "TEST_MVD_002", "糖皮质激素联用规则")
        assert case.clinical_context is not None
        assert len(case.clinical_context) > 0


class TestRenalTimeDoseCase:
    """肾功能+时间窗口+剂量联动 case 测试"""

    def test_renal_time_dose_case_structure(self):
        """肾功能 case 结构正确"""
        renal_stage = RENAL_STAGES[2]  # G3a
        drug_info = RENAL_ADJUST_DRUGS[0]
        case = _generate_renal_time_dose_case(
            renal_stage, drug_info, "TEST_RTD_001", "庆大霉素肾毒性规则"
        )
        assert case.case_type == "renal_time_dose"
        assert case.case_id == "TEST_RTD_001"
        assert len(case.medications) >= 2
        assert "egfr" in case.lab_results or "creatinine" in case.lab_results

    def test_renal_case_includes_dose_adjustment_info(self):
        """肾功能 case 包含剂量调整信息"""
        renal_stage = RENAL_STAGES[3]  # G3b
        drug_info = RENAL_ADJUST_DRUGS[0]
        case = _generate_renal_time_dose_case(
            renal_stage, drug_info, "TEST_RTD_002", "庆大霉素肾毒性规则"
        )
        # 至少一条 medication 包含 adjusted_ideal
        has_adjusted = any(
            "adjusted_ideal" in m for m in case.medications
        )
        assert has_adjusted

    def test_all_renal_stages_covered(self):
        """所有肾功能分期都能生成 case"""
        drug_info = RENAL_ADJUST_DRUGS[0]
        for stage in RENAL_STAGES:
            case = _generate_renal_time_dose_case(
                stage, drug_info, f"TEST_RTD_{stage['stage']}", "肾功能剂量调整规则"
            )
            assert case.risk_level is not None
            assert case.lab_results.get("egfr") is not None


class TestAllergyHistoryCase:
    """过敏史+用药史+诊断历史组合 case 测试"""

    def test_allergy_history_case_structure(self):
        """过敏史 case 结构正确"""
        cross_reaction = ALLERGY_CROSS_REACTIONS[0]
        case = _generate_allergy_history_case(cross_reaction, "TEST_AH_001", "头孢菌素规则")
        assert case.case_type == "allergy_history"
        assert case.case_id == "TEST_AH_001"
        assert len(case.allergy_history) > 0
        assert len(case.diagnoses) >= 1

    def test_allergy_case_has_unrecorded_cross_allergy(self):
        """过敏史 case 包含未被识别的交叉过敏"""
        cross_reaction = ALLERGY_CROSS_REACTIONS[0]
        case = _generate_allergy_history_case(cross_reaction, "TEST_AH_002", "头孢菌素规则")
        # 应该有 recorded=False 的过敏条目
        unrecorded = [a for a in case.allergy_history if not a.get("recorded", True)]
        assert len(unrecorded) > 0

    def test_cross_reaction_data_complete(self):
        """交叉过敏数据完整性"""
        for cr in ALLERGY_CROSS_REACTIONS:
            assert "primary" in cr
            assert "cross" in cr
            assert "cross_rate" in cr
            assert "description" in cr
            assert cr["cross_rate"] >= 0


class TestDataConstants:
    """数据常量完整性测试"""

    def test_med_vital_diag_configs_complete(self):
        """用药+体征+诊断配置完整"""
        assert len(MED_VITAL_DIAG_CONFIGS) >= 3
        for config in MED_VITAL_DIAG_CONFIGS:
            assert "med_category" in config
            assert "vital_shift" in config
            assert "diagnosis" in config
            assert "risk" in config
            assert config["risk"] in ("high", "medium", "low")

    def test_renal_stages_complete(self):
        """肾功能分期完整"""
        assert len(RENAL_STAGES) == 6
        stage_names = [s["stage"] for s in RENAL_STAGES]
        assert "G1" in stage_names
        assert "G5" in stage_names
        for stage in RENAL_STAGES:
            assert "egfr_min" in stage
            assert "egfr_max" in stage
            assert stage["egfr_min"] < stage["egfr_max"]

    def test_renal_adjust_drugs_complete(self):
        """肾功能调整药品数据完整"""
        assert len(RENAL_ADJUST_DRUGS) >= 3
        for drug in RENAL_ADJUST_DRUGS:
            assert "drug" in drug
            assert "normal_max_mg" in drug
            assert "renal_dose_factor" in drug
            assert 0 < drug["renal_dose_factor"] <= 1

    def test_allergy_cross_reactions_complete(self):
        """交叉过敏数据完整"""
        assert len(ALLERGY_CROSS_REACTIONS) >= 3
        for cr in ALLERGY_CROSS_REACTIONS:
            assert "primary" in cr
            assert "cross" in cr
            assert "cross_rate" in cr
            assert cr["cross_rate"] >= 0