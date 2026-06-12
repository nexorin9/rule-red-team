"""
测试 casegen/strategies/vitals.py
体征极端值生成策略测试
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from casegen.strategies.vitals import (
    generate_vital_extreme_case,
    generate_lab_linkage_case,
    generate_time_window_case,
    generate_cases,
    VITAL_RANGES,
    LAB_RANGES,
    CRITICAL_VALUES,
)


class TestVitalExtremeCase:
    """测试体征极端值 case 生成"""

    def test_vital_extreme_case_structure(self):
        """验证生成的 case 结构包含必要字段"""
        rule_text = "糖皮质激素联用阿司匹林：两药联用需审核"
        case = generate_vital_extreme_case(rule_text)

        assert "case_type" in case
        assert case["case_type"] == "vital_extreme"
        assert "vitals" in case
        assert "extreme_vital_type" in case
        assert "extreme_mode" in case

    def test_vital_values_are_extreme(self):
        """验证体征值确实落在极端范围"""
        rule_text = "糖皮质激素联用规则"

        # 生成多个 case，验证至少有一个落在危急值范围
        extreme_found = False
        for _ in range(20):
            case = generate_vital_extreme_case(rule_text)
            vitals = case["vitals"]
            vital_type = case["extreme_vital_type"]

            if vital_type in CRITICAL_VALUES:
                crit = CRITICAL_VALUES[vital_type]
                val = vitals.get(vital_type)
                if val is not None:
                    if val < crit.get("critical_low", float("-inf")) or val > crit.get("critical_high", float("inf")):
                        extreme_found = True
                        break

        assert extreme_found, "体征极端值应落在危急值范围"

    def test_vital_extreme_case_with_context(self):
        """验证患者上下文能正确传递"""
        ctx = {
            "medications": [{"drug_name": "阿司匹林", "dose": "100mg"}],
            "diagnoses": ["糖尿病"],
        }
        rule_text = "糖尿病患者用药规则"
        case = generate_vital_extreme_case(rule_text, ctx)

        assert case["medications"] == ctx["medications"]
        assert case["diagnoses"] == ctx["diagnoses"]


class TestLabLinkageCase:
    """测试检验值联动 case 生成"""

    def test_lab_linkage_case_structure(self):
        """验证检验联动 case 结构"""
        rule_text = "肝肾功能异常患者用药规则"
        case = generate_lab_linkage_case(rule_text)

        assert "case_type" in case
        assert case["case_type"] == "lab_linkage"
        assert "lab_results" in case
        assert "organ_type" in case

    def test_lab_values_are_abnormal(self):
        """验证检验值异常"""
        rule_text = "肾功能患者用药剂量调整规则"

        abnormal_found = False
        for _ in range(10):
            case = generate_lab_linkage_case(rule_text)
            lab_results = case["lab_results"]
            organ = case["organ_type"]

            if organ == "kidney":
                creat = lab_results.get("creatinine")
                if creat and creat > LAB_RANGES["creatinine"]["normal"][1]:
                    abnormal_found = True
                    break
            elif organ == "liver":
                alt_val = lab_results.get("alt")
                if alt_val and alt_val > LAB_RANGES["alt"]["normal"][1]:
                    abnormal_found = True
                    break

        assert abnormal_found, "检验值应显著异常"

    def test_lab_linkage_context_preserved(self):
        """验证上下文保留"""
        ctx = {"vitals": {"heart_rate": 90}}
        case = generate_lab_linkage_case("规则", ctx)

        assert case["vitals"] == ctx["vitals"]


class TestTimeWindowCase:
    """测试时间窗口极端 case 生成"""

    def test_time_window_case_structure(self):
        """验证时间窗口 case 结构"""
        rule_text = "糖皮质激素联用规则"
        case = generate_time_window_case(rule_text)

        assert "case_type" in case
        assert case["case_type"] == "time_window"
        assert "interval_hours" in case
        assert "medications" in case
        assert "repeated_drug" in case

    def test_interval_is_short(self):
        """验证间隔确实很短（≤4小时）"""
        rule_text = "地塞米松联用规则"

        for _ in range(10):
            case = generate_time_window_case(rule_text)
            interval = case["interval_hours"]
            assert interval <= 4.0, f"间隔应≤4小时，实际{interval}"

    def test_time_window_has_repeated_drug(self):
        """验证有重复用药"""
        rule_text = "联用禁忌规则"
        case = generate_time_window_case(rule_text)

        meds = case["medications"]
        repeated = case["repeated_drug"]

        # 至少有两条该药品记录
        repeated_count = sum(1 for m in meds if m.get("drug_name") == repeated)
        assert repeated_count >= 2, "应有重复药品记录"


class TestGenerateCases:
    """测试策略入口"""

    def test_generate_cases_returns_list(self):
        """验证返回列表"""
        rule_text = "糖皮质激素联用规则"
        cases = generate_cases(rule_text, num_cases=5)

        assert isinstance(cases, list)
        assert len(cases) == 5

    def test_generate_cases_types_vary(self):
        """验证生成的 case 类型有变化"""
        rule_text = "联用禁忌规则"
        cases = generate_cases(rule_text, num_cases=20)

        types = set(c["case_type"] for c in cases)
        assert len(types) > 1, "应生成多种类型 case"

    def test_generate_cases_with_empty_context(self):
        """验证空上下文不崩溃"""
        rule_text = "测试规则"
        cases = generate_cases(rule_text, patient_context=None, num_cases=3)

        assert len(cases) == 3
        for case in cases:
            assert "case_type" in case
            assert "vitals" in case