"""
tests/test_cache.py - casegen/cache.py 测试
"""

import json
import tempfile
import os
import pytest
from pathlib import Path

from src.casegen.cache import CaseCache


@pytest.fixture
def temp_db(tmp_path):
    """临时数据库路径"""
    db_path = str(tmp_path / "test_cache.db")
    yield db_path
    # cleanup
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def cache(temp_db):
    return CaseCache(db_path=temp_db)


class TestCaseCache:
    def test_generate_fingerprint(self, cache):
        """测试指纹生成一致性"""
        case1 = {
            "medications": [
                {"code": "Dexamethasone", "name": "地塞米松"},
                {"code": "Aspirin", "name": "阿司匹林"},
            ],
            "vitals": {
                "heart_rate": 90,
                "blood_pressure": 140,
            },
            "diagnoses": [
                {"code": "J18", "name": "肺炎"},
            ],
        }
        case2 = {
            "vitals": {
                "heart_rate": 90,
                "blood_pressure": 140,
            },
            "medications": [
                {"code": "Aspirin", "name": "阿司匹林"},
                {"code": "Dexamethasone", "name": "地塞米松"},
            ],
            "diagnoses": [
                {"code": "J18", "name": "肺炎"},
            ],
        }
        # 排序后应相同
        fp1 = cache._generate_fingerprint(case1)
        fp2 = cache._generate_fingerprint(case2)
        assert fp1 == fp2, "Same medications in different order should produce same fingerprint"

    def test_generate_fingerprint_different_cases(self, cache):
        """测试不同 case 产生不同指纹"""
        case1 = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        case2 = {
            "medications": [{"code": "Aspirin", "name": "阿司匹林"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        fp1 = cache._generate_fingerprint(case1)
        fp2 = cache._generate_fingerprint(case2)
        assert fp1 != fp2, "Different cases should produce different fingerprints"

    def test_add_new_case(self, cache):
        """测试添加新 case 返回 True"""
        case = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        result = cache.add(case, rule_version="v1.0")
        assert result is True

    def test_add_duplicate_case(self, cache):
        """测试重复 case 返回 False"""
        case = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        cache.add(case)
        result = cache.add(case)
        assert result is False

    def test_is_duplicate(self, cache):
        """测试去重检测"""
        case = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        assert cache.is_duplicate(case) is False
        cache.add(case)
        assert cache.is_duplicate(case) is True

    def test_get_by_fingerprint(self, cache):
        """测试通过指纹查询 case"""
        case = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        cache.add(case)
        fp = cache._generate_fingerprint(case)
        retrieved = cache.get_by_fingerprint(fp)
        assert retrieved is not None
        assert retrieved["medications"][0]["code"] == "Dexamethasone"

    def test_get_stats(self, cache):
        """测试缓存统计"""
        case1 = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        case2 = {
            "medications": [{"code": "Aspirin", "name": "阿司匹林"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        cache.add(case1)
        cache.add(case2)
        cache.add(case1)  # 重复
        stats = cache.get_stats()
        assert stats["total_cases"] == 2
        assert stats["total_hits"] == 1

    def test_clear(self, cache):
        """测试清空缓存"""
        case = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        cache.add(case)
        cache.clear()
        stats = cache.get_stats()
        assert stats["total_cases"] == 0

    def test_get_all_fingerprints(self, cache):
        """测试获取所有指纹"""
        case1 = {
            "medications": [{"code": "Dexamethasone", "name": "地塞米松"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        case2 = {
            "medications": [{"code": "Aspirin", "name": "阿司匹林"}],
            "vitals": {"heart_rate": 90},
            "diagnoses": [],
        }
        cache.add(case1)
        cache.add(case2)
        fps = cache.get_all_fingerprints()
        assert len(fps) == 2

    def test_empty_case(self, cache):
        """测试空 case"""
        case = {}
        fp = cache._generate_fingerprint(case)
        assert len(fp) == 64  # SHA256 hex length
        cache.add(case)
        assert cache.is_duplicate(case) is True