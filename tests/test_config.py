"""
配置加载测试
"""
import os
import tempfile
from pathlib import Path

import pytest
import yaml

from src.config import Config, get_config


@pytest.fixture
def temp_config_dir(tmp_path):
    """创建临时配置目录"""
    return tmp_path


@pytest.fixture
def sample_config(temp_config_dir):
    """创建示例 config.yaml"""
    config = {
        "llm": {
            "model_name": "gpt-4o",
            "temperature": 0.8,
            "max_tokens": 2048,
        },
        "casegen": {
            "min_cases": 30,
            "max_cases": 100,
            "strategies": {
                "medication": 0.35,
                "vitals": 0.20,
            },
            "sandbox": {
                "max_execution_time": 30,
                "memory_limit_mb": 512,
            },
        },
        "filter": {
            "contraindications_path": "src/casegen/contraindications.json",
            "strictness": "medium",
        },
        "report": {"output_dir": "reports"},
        "cache": {"enabled": True, "db_path": "case_cache.db"},
        "api": {"host": "0.0.0.0", "port": 8000, "api_key_required": False},
    }
    config_file = temp_config_dir / "config.yaml"
    with open(config_file, "w", encoding="utf-8") as f:
        yaml.dump(config, f)
    return config_file


class TestConfigBasic:
    """基础配置加载测试"""

    def test_load_config_yaml(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        # 重置单例
        Config._instance = None
        cfg = Config(config_path=str(sample_config), env=None)
        assert cfg.llm_model_name == "gpt-4o"
        assert cfg.llm_temperature == 0.8
        assert cfg.casegen_min_cases == 30
        assert cfg.casegen_max_cases == 100

    def test_deep_merge(self, temp_config_dir, monkeypatch):
        """测试深度合并"""
        monkeypatch.chdir(temp_config_dir)
        Config._instance = None

        base_cfg = temp_config_dir / "config.yaml"
        with open(base_cfg, "w", encoding="utf-8") as f:
            yaml.dump(
                {
                    "llm": {"model_name": "gpt-4o", "temperature": 0.8},
                    "api": {"host": "0.0.0.0", "port": 8000},
                },
                f,
            )

        env_cfg = temp_config_dir / "config.test.yaml"
        with open(env_cfg, "w", encoding="utf-8") as f:
            yaml.dump(
                {
                    "llm": {"temperature": 0.5},
                    "api": {"port": 9000},
                },
                f,
            )

        cfg = Config(config_path=str(base_cfg), env="test")
        assert cfg.llm_model_name == "gpt-4o"
        assert cfg.llm_temperature == 0.5
        assert cfg.api_port == 9000


class TestEnvOverrides:
    """环境变量覆盖测试"""

    def test_env_override_string(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        monkeypatch.setenv("RULEREDTEAM_MODEL_NAME", "gpt-4o-mini")
        monkeypatch.setenv("RULEREDTEAM_TEMPERATURE", "0.3")
        Config._instance = None
        cfg = Config(config_path=str(sample_config.name))
        assert cfg.llm_model_name == "gpt-4o-mini"
        assert cfg.llm_temperature == 0.3

    def test_env_override_int(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        monkeypatch.setenv("RULEREDTEAM_MIN_CASES", "50")
        monkeypatch.setenv("RULEREDTEAM_API_PORT", "9000")
        Config._instance = None
        cfg = Config(config_path=str(sample_config), env=None)
        assert cfg.casegen_min_cases == 50
        assert cfg.api_port == 9000

    def test_env_override_bool(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        monkeypatch.setenv("RULEREDTEAM_CACHE_ENABLED", "false")
        monkeypatch.setenv("RULEREDTEAM_API_KEY_REQUIRED", "true")
        Config._instance = None
        cfg = Config(config_path=str(sample_config.name))
        assert cfg.cache_enabled is False
        assert cfg.api_key_required is True


class TestPropertyAccessors:
    """属性访问器测试"""

    def test_all_property_accessors(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        Config._instance = None
        cfg = Config(config_path=str(sample_config), env=None)

        assert cfg.llm_model_name == "gpt-4o"
        assert cfg.llm_temperature == 0.8
        assert cfg.llm_max_tokens == 2048
        assert cfg.llm_api_base == "https://api.openai.com/v1"
        assert cfg.casegen_min_cases == 30
        assert cfg.casegen_max_cases == 100
        assert cfg.sandbox_max_execution_time == 30
        assert cfg.sandbox_memory_limit_mb == 512
        assert cfg.filter_contraindications_path == "src/casegen/contraindications.json"
        assert cfg.filter_strictness == "medium"
        assert cfg.report_output_dir == "reports"
        assert cfg.cache_enabled is True
        assert cfg.cache_db_path == "case_cache.db"
        assert cfg.api_host == "0.0.0.0"
        assert cfg.api_port == 8000
        assert cfg.api_key_required is False


class TestGetMethod:
    """get() 方法测试"""

    def test_get_nested_path(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        Config._instance = None
        cfg = Config(config_path=str(sample_config.name))

        assert cfg.get("llm", "model_name") == "gpt-4o"
        assert cfg.get("casegen", "strategies", "medication") == 0.35
        assert cfg.get("nonexistent", "key", default="fallback") == "fallback"


class TestSingleton:
    """单例测试"""

    def test_singleton_same_instance(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        Config._instance = None
        cfg1 = get_config(env=None)
        cfg2 = get_config(env=None)
        assert cfg1 is cfg2

    def test_reload(self, sample_config, temp_config_dir, monkeypatch):
        monkeypatch.chdir(temp_config_dir)
        Config._instance = None
        cfg = Config(config_path=str(sample_config), env=None)
        assert cfg.llm_temperature == 0.8

        # 修改文件
        with open(sample_config, "w", encoding="utf-8") as f:
            yaml.dump({"llm": {"temperature": 0.2}}, f)

        cfg.reload()
        assert cfg.llm_temperature == 0.2