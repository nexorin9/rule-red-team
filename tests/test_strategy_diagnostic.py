"""
tests/test_strategy_diagnostic.py
测试 casegen/strategies/diagnostic.py
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from casegen.strategies.diagnostic import (
    generate_diagnostic_conflict_case,
    get_conflict_types,
    _gen_diagnosis_lab_conflict,
    _gen_diagnosis_medication_conflict,
    _gen_allergy_medication_conflict,
)


class TestDiagnosticStrategy:
    def test_generate_returns_list(self):
        ctx = {"diagnosis": "肺炎", "medications": []}
        result = generate_diagnostic_conflict_case("糖皮质激素联用规则", ctx)
        assert isinstance(result, list)
        assert len(result) > 0

    def test_case_structure(self):
        ctx = {"diagnosis": "肺炎"}
        cases = generate_diagnostic_conflict_case("test rule", ctx)
        for case in cases:
            assert "case_type" in case
            assert case["case_type"] == "diagnostic_conflict"
            assert "conflict_type" in case
            assert "description" in case
            assert "diagnosis" in case
            assert "lab_results" in case
            assert "medication_history" in case
            assert "allergy_history" in case

    def test_conflict_types_covered(self):
        ctx = {}
        cases = generate_diagnostic_conflict_case("test rule", ctx)
        conflict_types = {c["conflict_type"] for c in cases}
        expected = {
            "diagnosis_lab_mismatch",
            "diagnosis_medication_mismatch",
            "allergy_medication_mismatch",
        }
        assert expected.issubset(conflict_types), f"Missing types: {expected - conflict_types}"

    def test_get_conflict_types(self):
        types = get_conflict_types()
        assert isinstance(types, list)
        assert "diagnosis_lab_mismatch" in types
        assert "diagnosis_medication_mismatch" in types
        assert "allergy_medication_mismatch" in types

    def test_diagnosis_lab_conflict_cases(self):
        ctx = {"diagnosis": "肺炎"}
        cases = _gen_diagnosis_lab_conflict(ctx)
        assert len(cases) >= 3
        for case in cases:
            assert case["conflict_type"] == "diagnosis_lab_mismatch"
            assert "lab_results" in case
            assert len(case["lab_results"]) > 0

    def test_diagnosis_medication_conflict_cases(self):
        ctx = {}
        cases = _gen_diagnosis_medication_conflict(ctx)
        assert len(cases) >= 3
        for case in cases:
            assert case["conflict_type"] == "diagnosis_medication_mismatch"
            assert "medication_history" in case

    def test_allergy_medication_conflict_cases(self):
        ctx = {}
        cases = _gen_allergy_medication_conflict(ctx)
        assert len(cases) >= 3
        for case in cases:
            assert case["conflict_type"] == "allergy_medication_mismatch"
            assert "allergy_history" in case
            assert len(case["allergy_history"]) > 0

    def test_allergy_recorded_flag(self):
        """验证 allergy_history 中 recorded=False 表示未记录但实际存在"""
        ctx = {}
        cases = _gen_allergy_medication_conflict(ctx)
        for case in cases:
            for allergy in case["allergy_history"]:
                assert "recorded" in allergy
                assert allergy["recorded"] is False
                assert "reaction" in allergy
                assert "drug" in allergy

    def test_empty_context_returns_cases(self):
        """空上下文也应返回有效 case"""
        cases = generate_diagnostic_conflict_case("test rule", {})
        assert len(cases) >= 9  # 3+3+3
        for case in cases:
            assert case["case_type"] == "diagnostic_conflict"

    def test_different_contexts_produce_cases(self):
        """不同患者上下文均能生成 case"""
        contexts = [
            {"diagnosis": "急性冠脉综合征"},
            {"diagnosis": "慢性肾脏病", "stage": "CKD 3期"},
            {},
        ]
        for ctx in contexts:
            cases = generate_diagnostic_conflict_case("test rule", ctx)
            assert len(cases) > 0