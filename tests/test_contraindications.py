"""
禁忌规则库测试
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from casegen.contraindications_loader import (
    get_drug_pairs,
    get_injection_pairs,
    get_cross_allergies,
    get_vital_thresholds,
    is_drug_pair_contraindicated,
    is_injection_contraindicated,
    check_cross_allergy,
    check_vital_critical,
    load_contraindications,
    clear_cache,
)


def test_load_contraindications():
    data = load_contraindications()
    assert "contraindications" in data
    assert "vital_thresholds" in data
    assert data["version"] == "1.0.0"


def test_drug_pairs_not_empty():
    pairs = get_drug_pairs()
    assert len(pairs) > 0
    assert all("drug_a" in p and "drug_b" in p and "severity" in p for p in pairs)


def test_injection_pairs_not_empty():
    pairs = get_injection_pairs()
    assert len(pairs) > 0


def test_cross_allergies_not_empty():
    allergies = get_cross_allergies()
    assert len(allergies) > 0


def test_vital_thresholds_has_required_keys():
    thresholds = get_vital_thresholds()
    assert "heart_rate" in thresholds
    assert "blood_pressure" in thresholds
    assert "blood_glucose" in thresholds
    assert "body_temperature" in thresholds


def test_drug_pair_contraindicated_dexamethasone_aspirin():
    result = is_drug_pair_contraindicated("地塞米松", "阿司匹林")
    assert result is not None
    assert result["severity"] == "high"
    assert "drug_a" in result and "drug_b" in result


def test_drug_pair_not_contraindicated():
    result = is_drug_pair_contraindicated("地塞米松", "维生素B12")
    assert result is None


def test_injection_contraindicated_dopamine_bicarbonate():
    result = is_injection_contraindicated("多巴胺", "碳酸氢钠")
    assert result is not None


def test_cross_allergy_penicillin_cephalosporin():
    result = check_cross_allergy("阿莫西林", "头孢氨苄")
    assert result is not None
    assert result["category"] == "cross_allergy"


def test_vital_critical_glucose():
    result = check_vital_critical("blood_glucose", 2.5)
    assert result is not None
    assert result["level"] in ("critical", "critical_low")


def test_vital_normal_glucose():
    result = check_vital_critical("blood_glucose", 5.0)
    assert result is None


def test_vital_critical_heart_rate_low():
    result = check_vital_critical("heart_rate", 38)
    assert result is not None
    assert result["level"] in ("critical",)


def test_cache_and_reload():
    clear_cache()
    data1 = load_contraindications()
    data2 = load_contraindications()
    assert data1 is data2
    clear_cache()
    data3 = load_contraindications(force_reload=True)
    assert data3 is not data2