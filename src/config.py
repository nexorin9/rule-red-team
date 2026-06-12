"""
配置加载模块
支持 config.yaml 默认配置 + .env 环境变量覆盖 + 环境区分（dev/test/prod）
"""
import os
from pathlib import Path
from typing import Any

import yaml


class Config:
    _instance = None
    _config: dict[str, Any] = {}

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, config_path: str | None = None, env: str | None = None):
        if hasattr(self, "_initialized") and self._initialized:
            return
        self._initialized = True
        self._env = env if env is not None else os.getenv("RULEREDTEAM_ENV")
        self._config_path = config_path or os.getenv(
            "RULEREDTEAM_CONFIG", "config.yaml"
        )
        self._load()

    def _load(self) -> None:
        base_dir = Path(__file__).parent.parent
        config_file = (base_dir / self._config_path).resolve()
        # config_path 为绝对路径时，base_dir 改为 config_file 所在目录
        if config_file.is_absolute():
            base_dir = config_file.parent

        # 1. 加载 config.yaml
        if config_file.exists():
            with open(config_file, encoding="utf-8") as f:
                self._config = yaml.safe_load(f) or {}
        else:
            self._config = {}

        # 2. 加载环境专属配置（dev/test/prod），env=None 时跳过
        if self._env:
            env_file = base_dir / f"config.{self._env}.yaml"
            if env_file.exists():
                with open(env_file, encoding="utf-8") as f:
                    env_config = yaml.safe_load(f) or {}
                    self._config = self._deep_merge(self._config, env_config)

        # 3. .env 环境变量覆盖
        self._apply_env_overrides()

    def _deep_merge(self, base: dict, overlay: dict) -> dict:
        result = base.copy()
        for key, value in overlay.items():
            if (
                key in result
                and isinstance(result[key], dict)
                and isinstance(value, dict)
            ):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    def _apply_env_overrides(self) -> None:
        """环境变量覆盖 config.yaml"""
        mappings = {
            "RULEREDTEAM_MODEL_NAME": ("llm", "model_name"),
            "RULEREDTEAM_TEMPERATURE": ("llm", "temperature"),
            "RULEREDTEAM_MAX_TOKENS": ("llm", "max_tokens"),
            "RULEREDTEAM_API_BASE": ("llm", "api_base"),
            "RULEREDTEAM_OPENAI_API_KEY": ("llm", "api_key"),
            "RULEREDTEAM_MIN_CASES": ("casegen", "min_cases"),
            "RULEREDTEAM_MAX_CASES": ("casegen", "max_cases"),
            "RULEREDTEAM_OUTPUT_DIR": ("report", "output_dir"),
            "RULEREDTEAM_API_HOST": ("api", "host"),
            "RULEREDTEAM_API_PORT": ("api", "port"),
            "RULEREDTEAM_API_KEY_REQUIRED": ("api", "api_key_required"),
            "RULEREDTEAM_CONTRAINDICATIONS_PATH": ("filter", "contraindications_path"),
            "RULEREDTEAM_FILTER_STRICTNESS": ("filter", "strictness"),
            "RULEREDTEAM_CACHE_ENABLED": ("cache", "enabled"),
            "RULEREDTEAM_CACHE_DB_PATH": ("cache", "db_path"),
        }

        for env_key, (section, key) in mappings.items():
            value = os.getenv(env_key)
            if value is None:
                continue
            if section not in self._config:
                self._config[section] = {}
            # 类型转换
            if key in ("temperature",):
                value = float(value)
            elif key in (
                "min_cases",
                "max_cases",
                "max_tokens",
                "api_port",
                "port",
                "max_execution_time",
                "memory_limit_mb",
                "max_loop_count",
            ):
                value = int(value)
            elif key in ("enabled", "api_key_required"):
                value = value.lower() in ("true", "1", "yes")
            self._config[section][key] = value

    def get(self, *path: str, default: Any = None) -> Any:
        """按路径获取配置值，如 get('llm', 'model_name')"""
        current = self._config
        for key in path:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return default
        return current

    def reload(self) -> None:
        """重新加载配置"""
        # 清除缓存，强制重新解析路径
        self._config = {}
        self._load()

    @property
    def env(self) -> str:
        return self._env

    @property
    def llm_model_name(self) -> str:
        return self.get("llm", "model_name", default="gpt-4o")

    @property
    def llm_temperature(self) -> float:
        return self.get("llm", "temperature", default=0.8)

    @property
    def llm_max_tokens(self) -> int:
        return self.get("llm", "max_tokens", default=2048)

    @property
    def llm_api_base(self) -> str:
        return self.get("llm", "api_base", default="https://api.openai.com/v1")

    @property
    def llm_api_key(self) -> str:
        return self.get("llm", "api_key", default="")

    @property
    def casegen_min_cases(self) -> int:
        return self.get("casegen", "min_cases", default=30)

    @property
    def casegen_max_cases(self) -> int:
        return self.get("casegen", "max_cases", default=100)

    @property
    def casegen_strategies(self) -> dict:
        return self.get(
            "casegen",
            "strategies",
            default={
                "medication": 0.35,
                "vitals": 0.20,
                "diagnostic": 0.20,
                "multi_condition": 0.25,
            },
        )

    @property
    def sandbox_max_execution_time(self) -> int:
        return self.get("casegen", "sandbox", "max_execution_time", default=30)

    @property
    def sandbox_memory_limit_mb(self) -> int:
        return self.get("casegen", "sandbox", "memory_limit_mb", default=512)

    @property
    def sandbox_max_loop_count(self) -> int:
        return self.get("casegen", "sandbox", "max_loop_count", default=1000)

    @property
    def filter_contraindications_path(self) -> str:
        return self.get(
            "filter", "contraindications_path", default="src/casegen/contraindications.json"
        )

    @property
    def filter_strictness(self) -> str:
        return self.get("filter", "strictness", default="medium")

    @property
    def report_output_dir(self) -> str:
        return self.get("report", "output_dir", default="reports")

    @property
    def cache_enabled(self) -> bool:
        return self.get("cache", "enabled", default=True)

    @property
    def cache_db_path(self) -> str:
        return self.get("cache", "db_path", default="case_cache.db")

    @property
    def api_host(self) -> str:
        return self.get("api", "host", default="0.0.0.0")

    @property
    def api_port(self) -> int:
        return self.get("api", "port", default=8000)

    @property
    def api_key_required(self) -> bool:
        return self.get("api", "api_key_required", default=False)


# 便捷单例访问器
_config_instance: Config | None = None


def get_config(env: str | None = None) -> Config:
    global _config_instance
    if _config_instance is None:
        _config_instance = Config(env=env)
    return _config_instance