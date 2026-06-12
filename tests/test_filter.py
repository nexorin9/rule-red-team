"""
tests/test_filter.py
casegen/filter.py 单元测试：禁忌过滤、配置严格度
"""

import json
import os
import tempfile
import pytest
from src.casegen.filter import (
    ContraindicationFilter,
    FilterResult,
    FilterOutcome,
    batch_filter,
    ContraindicationMatch,
)


# ---- 辅助：生成临时 contraindications.json ----

MINIMAL_CONTRAINDICATIONS = {
    "drug_interactions": {
        "aspirin": [
            {"drug_b": "warfarin", "severity": "high", "description": "增加出血风险", "source": "药品说明书"},
            {"drug_b": "heparin", "severity": "critical", "description": "联用显著增加出血风险", "source": "药品说明书"},
        ],
        "dexamethasone": [
            {"drug_b": "aspirin", "severity": "moderate", "description": "糖皮质激素联用增加消化道溃疡风险", "source": "临床指南"},
        ],
        "metformin": [
            {"drug_b": "*", "severity": "high", "description": "肾功能不全禁用", "source": "药品说明书"},
        ],
    },
    "allergy_cross_reactions": {
        "penicillin": ["amoxicillin", "ampicillin", "piperacillin"],
        "cephalosporin": ["cefazolin", "ceftriaxone"],
    },
    "lab_thresholds": {
        "creatinine": {
            "operator": ">",
            "value": 133,
            "unit": "μmol/L",
            "drugs": ["metformin", "contrast_medium"],
            "severity": "critical",
            "description": "肾功能不全患者禁用/慎用",
        },
        "alt": {
            "operator": ">",
            "value": 200,
            "unit": "U/L",
            "drugs": ["isoniazid", "atorvastatin"],
            "severity": "high",
            "description": "肝功能异常患者慎用",
        },
    },
    "dosage_limits": {
        "digoxin": {"max_dose": 0.25, "unit": "mg", "severity": "high", "source": "药品说明书"},
        "warfarin": {"max_dose": 5, "unit": "mg", "severity": "moderate", "source": "药品说明书"},
    },
}


@pytest.fixture
def filter_with_data():
    """使用临时文件初始化过滤器"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        json.dump(MINIMAL_CONTRAINDICATIONS, f)
        tmp_path = f.name
    try:
        yield ContraindicationFilter(tmp_path)
    finally:
        os.unlink(tmp_path)


@pytest.fixture
def empty_filter():
    """空数据过滤器"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        json.dump({"drug_interactions": {}, "allergy_cross_reactions": {}, "lab_thresholds": {}, "dosage_limits": {}}, f)
        tmp_path = f.name
    try:
        yield ContraindicationFilter(tmp_path)
    finally:
        os.unlink(tmp_path)


# ---- 药-药配伍禁忌 ----

class TestDrugInteractions:
    def test_reject_aspirin_warfarin(self, filter_with_data):
        case = {"medications": ["aspirin", "warfarin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert len(outcome.matched_contraindications) >= 1
        assert any(
            m.contraindication_type == "interaction" and m.drug_a == "aspirin" and m.drug_b == "warfarin"
            for m in outcome.matched_contraindications
        )

    def test_reject_dexamethasone_aspirin(self, filter_with_data):
        case = {"medications": ["dexamethasone", "aspirin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert any(
            m.contraindication_type == "interaction"
            for m in outcome.matched_contraindications
        )

    def test_pass_unrelated_drugs(self, filter_with_data):
        case = {"medications": ["paracetamol", "ibuprofen"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()

    def test_pass_single_drug(self, filter_with_data):
        case = {"medications": ["aspirin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()

    def test_wildcard_interaction(self, filter_with_data):
        # metformin + 任意药在肾功能不全时禁忌
        case = {"medications": ["metformin", "aspirin"]}
        outcome = filter_with_data.filter_case(case)
        # metformin 有通配 *，所以任何联用都命中
        assert outcome.is_rejected()

    def test_case_insensitive(self, filter_with_data):
        case = {"medications": ["ASPIRIN", "Warfarin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()


# ---- 过敏交叉反应 ----

class TestAllergyCross:
    def test_reject_penicillin_amoxicillin(self, filter_with_data):
        case = {
            "medications": ["amoxicillin"],
            "allergy_history": ["penicillin"],
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert any(
            m.contraindication_type == "allergy" and m.drug_a == "amoxicillin"
            for m in outcome.matched_contraindications
        )

    def test_reject_cephalosporin_cfz(self, filter_with_data):
        case = {
            "medications": ["cefazolin"],
            "allergy_history": ["cephalosporin"],
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()

    def test_pass_no_allergy_history(self, filter_with_data):
        case = {
            "medications": ["amoxicillin"],
            "allergy_history": [],
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()


# ---- 检验值阈值 ----

class TestLabThresholds:
    def test_reject_metformin_high_creatinine(self, filter_with_data):
        case = {
            "medications": ["metformin"],
            "lab_results": {"creatinine": 150},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert any(
            m.contraindication_type == "lab_value" and m.drug_a == "metformin"
            for m in outcome.matched_contraindications
        )

    def test_pass_normal_creatinine(self, filter_with_data):
        case = {
            "medications": ["metformin"],
            "lab_results": {"creatinine": 80},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()

    def test_pass_missing_lab(self, filter_with_data):
        case = {
            "medications": ["metformin"],
            "lab_results": {},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()

    def test_greater_or_equal_operator(self, filter_with_data):
        case = {
            "medications": ["metformin"],
            "lab_results": {"creatinine": 133},  # 边界值：>
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()  # 133 不大于 133


# ---- 剂量上限 ----

class TestDosageLimits:
    def test_reject_digoxin_overdose(self, filter_with_data):
        case = {
            "medications": ["digoxin"],
            "dosage_info": {"digoxin": {"dose": 0.5, "unit": "mg"}},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert any(
            m.contraindication_type == "dosage" and m.drug_a == "digoxin"
            for m in outcome.matched_contraindications
        )

    def test_pass_normal_digoxin_dose(self, filter_with_data):
        case = {
            "medications": ["digoxin"],
            "dosage_info": {"digoxin": {"dose": 0.125, "unit": "mg"}},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_passed()


# ---- 批量过滤 ----

class TestBatchFilter:
    def test_batch_filter_mixed(self, filter_with_data):
        cases = [
            {"medications": ["aspirin", "warfarin"]},       # 禁忌
            {"medications": ["paracetamol", "ibuprofen"]},  # 通过
            {"medications": ["dexamethasone", "aspirin"]}, # 禁忌
        ]
        outcomes = batch_filter(cases, filter_with_data)
        assert len(outcomes) == 3
        assert outcomes[0].is_rejected()
        assert outcomes[1].is_passed()
        assert outcomes[2].is_rejected()

    def test_batch_filter_with_empty_filter(self, empty_filter):
        cases = [{"medications": ["aspirin", "warfarin"]}]
        outcomes = batch_filter(cases, empty_filter)
        assert len(outcomes) == 1
        assert outcomes[0].is_passed()  # 无数据时全部通过


# ---- 置信度 ----

class TestConfidence:
    def test_critical_has_high_confidence(self, filter_with_data):
        case = {"medications": ["aspirin", "heparin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert outcome.confidence == 1.0

    def test_moderate_has_lower_confidence(self, filter_with_data):
        case = {"medications": ["dexamethasone", "aspirin"]}
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        assert 0.6 <= outcome.confidence <= 1.0


# ---- 多重禁忌叠加 ----

class TestMultipleContraindications:
    def test_multiple_contraindications(self, filter_with_data):
        case = {
            "medications": ["aspirin", "warfarin", "dexamethasone"],
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        # aspirin+warfarin 命中；dexamethasone+aspirin 不在测试数据中
        assert len(outcome.matched_contraindications) >= 1

    def test_mixed_drug_allergy_lab(self, filter_with_data):
        case = {
            "medications": ["amoxicillin", "metformin"],
            "allergy_history": ["penicillin"],
            "lab_results": {"creatinine": 200},
        }
        outcome = filter_with_data.filter_case(case)
        assert outcome.is_rejected()
        # amoxicillin+penicillin(过敏) + metformin+creatinine(lab) = 2 项
        assert len(outcome.matched_contraindications) >= 2