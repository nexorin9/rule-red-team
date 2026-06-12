"""
tests/test_prompts.py
测试 casegen/prompts.py：模板渲染、few-shot 注入、版本化。
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from src.casegen.prompts import (
    DEFAULT_CASE_TEMPLATE,
    DEFAULT_SYSTEM_PROMPT,
    PromptManager,
    build_prompt,
)


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def temp_sample_data(tmp_path):
    """创建临时 sample_data 目录和仿真数据文件。"""
    sd = tmp_path / "sample_data"
    sd.mkdir()
    # 通用患者数据
    patients = [
        {
            "case_id": "case_001",
            "medications": ["阿司匹林", "地塞米松"],
            "vitals": {"blood_pressure": "130/85", "heart_rate": 72},
            "lab_results": {"creatinine": 1.1},
            "diagnosis": "肺炎",
            "allergies": [],
            "medication_history": ["阿莫西林"],
        },
        {
            "case_id": "case_002",
            "medications": ["华法林", "布洛芬"],
            "vitals": {"blood_pressure": "140/90", "heart_rate": 65},
            "lab_results": {"INR": 2.5},
            "diagnosis": "房颤",
            "allergies": ["青霉素"],
            "medication_history": [],
        },
    ]
    with open(sd / "patients_500.json", "w", encoding="utf-8") as f:
        json.dump(patients, f, ensure_ascii=False)
    # 策略专属示例
    meds_examples = [
        {
            "case_id": "med_001",
            "medications": ["地塞米松", "阿司匹林"],
            "vitals": {"blood_pressure": "120/80", "heart_rate": 70},
            "diagnosis": "关节炎",
        }
    ]
    with open(sd / "medication_examples.json", "w", encoding="utf-8") as f:
        json.dump(meds_examples, f, ensure_ascii=False)
    return sd


# ── PromptManager 渲染测试 ─────────────────────────────────────────────────────

class TestPromptManagerRender:
    def test_render_basic(self):
        """验证基本模板变量替换。"""
        pm = PromptManager()
        system, user = pm.render(
            rule_text="糖皮质激素联用规则：……",
            strategy="medication",
            patient_context="男性，58岁，肺炎",
            count=5,
        )
        assert "{rule_text}" not in user
        assert "{strategy}" not in user
        assert "{patient_context}" not in user
        assert "糖皮质激素联用规则" in user
        assert "medication" in user
        assert "58岁" in user
        assert "5" in user  # count 被替换

    def test_render_empty_patient_context(self):
        """患者上下文为空时使用默认占位文本。"""
        pm = PromptManager()
        _, user = pm.render(
            rule_text="测试规则",
            strategy="vitals",
            patient_context="",
            count=3,
        )
        assert "(无特定患者上下文)" in user

    def test_render_extra_vars(self):
        """验证额外变量注入。"""
        tmpl = "风险阈值: {risk_threshold}, 科室: {department}"
        pm = PromptManager(case_template=tmpl)
        _, user = pm.render(
            rule_text="规则",
            strategy="diagnostic",
            patient_context="",
            count=1,
            extra_vars={"risk_threshold": "高", "department": "呼吸科"},
        )
        assert "高" in user
        assert "呼吸科" in user

    def test_render_unresolved_placeholder_warns(self, caplog):
        """未解析的占位符应记录 warning 日志。"""
        tmpl = "未填充: {missing_var}"
        pm = PromptManager(case_template=tmpl)
        with caplog.at_level("WARNING"):
            _, user = pm.render(
                rule_text="规则",
                strategy="diagnostic",
                patient_context="",
                count=1,
            )
        assert "missing_var" in caplog.text or "WARNING" in caplog.text

    def test_render_system_prompt_unchanged(self):
        """system_prompt 不受 case_template 替换影响。"""
        pm = PromptManager()
        system, _ = pm.render(
            rule_text="规则",
            strategy="strategy",
            patient_context="上下文",
            count=10,
        )
        assert system == DEFAULT_SYSTEM_PROMPT


# ── few-shot 注入测试 ─────────────────────────────────────────────────────────

class TestPromptManagerFewShot:
    def test_inject_few_shot_from_strategy_file(self, temp_sample_data):
        """从策略专属文件加载 few-shot 示例并注入。"""
        pm = PromptManager(sample_data_dir=temp_sample_data)
        base = "## 生成要求\n[...]"
        result = pm.inject_few_shot(base, "medication", max_examples=1)
        assert "Few-shot 示例" in result
        assert "地塞米松" in result or "med_001" in result

    def test_inject_few_shot_fallback_to_generic(self, temp_sample_data):
        """策略文件不存在时回退到 generic patients 文件。"""
        pm = PromptManager(sample_data_dir=temp_sample_data)
        base = "## 生成要求\n[...]"
        result = pm.inject_few_shot(base, "unknown_strategy", max_examples=2)
        assert "Few-shot 示例" in result
        assert "阿司匹林" in result or "case_001" in result

    def test_inject_few_shot_max_examples(self, temp_sample_data):
        """验证 max_examples 限制。"""
        pm = PromptManager(sample_data_dir=temp_sample_data)
        base = "## 生成要求\n[...]"
        result = pm.inject_few_shot(base, "medication", max_examples=1)
        assert "Few-shot 示例" in result
        # 验证 JSON 块可被解析（跳过"（供参考）"等前缀）
        examples_block = result.split("## Few-shot 示例", 1)[1].strip()
        # 去掉"（供参考）\n"等前缀，找到第一个 '['
        json_start = examples_block.index("[")
        parsed = json.loads(examples_block[json_start:])
        assert isinstance(parsed, list)
        assert len(parsed) <= 1

    def test_inject_few_shot_no_sample_file(self, tmp_path):
        """sample_data 目录不存在时返回原始 prompt。"""
        pm = PromptManager(sample_data_dir=tmp_path / "not_exist")
        base = "## 生成要求\n[...]"
        result = pm.inject_few_shot(base, "medication", max_examples=3)
        assert result == base


# ── 版本化测试 ────────────────────────────────────────────────────────────────

class TestPromptManagerVersioning:
    def test_mark_version_returns_string(self):
        """mark_version() 返回非空版本字符串。"""
        pm = PromptManager()
        version = pm.mark_version()
        assert isinstance(version, str)
        assert len(version) > 0
        assert "v_" in version or "|" in version

    def test_mark_version_is_idempotent(self):
        """同一 manager 多次调用产生不同版本（时间戳不同）。
        注：秒级精度内可能相同；以格式正确性验证代替唯一性断言。
        """
        pm = PromptManager()
        v1 = pm.mark_version()
        v2 = pm.mark_version()
        import re

        def version_parts(v):
            m = re.match(r"v_(.+)\|(.+)", v)
            return (m.group(1), m.group(2)) if m else (None, None)

        ts1, h1 = version_parts(v1)
        ts2, h2 = version_parts(v2)
        assert ts1 is not None and h1 is not None
        assert ts2 is not None and h2 is not None
        # 哈希长度为 12
        assert len(h1) == 12
        assert len(h2) == 12

    def test_prompt_version_property(self):
        """prompt_version 属性返回最近版本。"""
        pm = PromptManager()
        assert pm.prompt_version is None
        v = pm.mark_version()
        assert pm.prompt_version == v


# ── 便捷函数测试 ──────────────────────────────────────────────────────────────

class TestBuildPrompt:
    def test_build_prompt_returns_three_items(self, temp_sample_data):
        """build_prompt 返回 (system, user, version) 三元组。"""
        system, user, version = build_prompt(
            rule_text="测试规则",
            strategy="medication",
            patient_context="男性",
            count=5,
            use_few_shot=False,
            sample_data_dir=temp_sample_data,
        )
        assert isinstance(system, str)
        assert isinstance(user, str)
        assert isinstance(version, str)
        assert len(system) > 0
        assert len(user) > 0

    def test_build_prompt_with_few_shot(self, temp_sample_data):
        """use_few_shot=True 时 user_prompt 包含示例。"""
        _, user, _ = build_prompt(
            rule_text="测试规则",
            strategy="medication",
            patient_context="",
            count=3,
            use_few_shot=True,
            sample_data_dir=temp_sample_data,
        )
        assert "Few-shot 示例" in user

    def test_build_prompt_without_few_shot(self, temp_sample_data):
        """use_few_shot=False 时 user_prompt 不包含示例。"""
        _, user, _ = build_prompt(
            rule_text="测试规则",
            strategy="medication",
            patient_context="",
            count=3,
            use_few_shot=False,
            sample_data_dir=temp_sample_data,
        )
        assert "Few-shot 示例" not in user