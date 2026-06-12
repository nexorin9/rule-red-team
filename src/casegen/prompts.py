"""
casegen/prompts.py
LLM 对抗 case 提示词模板管理：模板版本化、参数注入、few-shot 示例管理。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import hashlib


# ── 默认提示词模板 ─────────────────────────────────────────────────────────────

DEFAULT_SYSTEM_PROMPT = """你是一名临床规则对抗性测试专家。
给定一条临床规则和患者上下文，生成能够探测该规则漏洞的对抗性测试用例。
要求：
1. 生成偏离常规但临床实际可能出现的组合（极端剂量、联用禁忌、时间窗口异常等）
2. 只输出符合 JSON array 格式的 case 列表，每条 case 须包含 patient_context、medications、vitals、diagnosis 等字段
3. 不要生成必然触发规则拦截的"明显违规"case，而要生成"规则声明未覆盖但临床实际有风险"的边界 case
4. 每个 case 附带 generation_rationale 说明为何该 case 有可能绕过规则"""

DEFAULT_CASE_TEMPLATE = """## 规则文本
{rule_text}

## 对抗策略
{strategy}

## 患者上下文
{patient_context}

## 生成要求
按以下 JSON 数组格式生成 {count} 条对抗 case：
[
  {{
    "case_id": "<唯一标识>",
    "medications": ["<药品名>", "..."],
    "vitals": {{"blood_pressure": "<值>", "heart_rate": "<值>", "temperature": "<值>", ...}},
    "lab_results": {{"<检查项>": "<值>", ...}},
    "diagnosis": "<主要诊断>",
    "allergies": ["<过敏源>", "..."],
    "medication_history": ["<历史用药>", "..."],
    "generation_rationale": "<为何该 case 可能绕过规则>"
  }}
]
"""


# ── PromptManager ─────────────────────────────────────────────────────────────

class PromptManager:
    """
    管理对抗 case 生成的 LLM 提示词模板。
    支持：变量注入、few-shot 示例、模板版本化。
    """

    def __init__(
        self,
        system_prompt: str | None = None,
        case_template: str | None = None,
        sample_data_dir: Path | str | None = None,
    ) -> None:
        self.system_prompt = system_prompt or DEFAULT_SYSTEM_PROMPT
        self.case_template = case_template or DEFAULT_CASE_TEMPLATE
        self.sample_data_dir = (
            Path(sample_data_dir) if sample_data_dir else Path("sample_data")
        )
        self._prompt_version: str | None = None
        self._version_hash: str | None = None

    # ── 模板渲染 ─────────────────────────────────────────────────────────────

    def render(
        self,
        rule_text: str,
        strategy: str,
        patient_context: str,
        count: int = 10,
        extra_vars: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """
        渲染提示词模板，返回 (system_prompt, user_prompt) 元组。

        Args:
            rule_text: 规则文本（原始 .txt/.yaml/.sql 内容）
            strategy: 对抗策略名称（如 "medication", "vitals", "diagnostic"）
            patient_context: 患者上下文（可为空字符串）
            count: 生成 case 数量
            extra_vars: 额外模板变量

        Returns:
            (system_prompt, user_prompt) — 均可直接发送给 LLM
        """
        vars_: dict[str, Any] = {
            "rule_text": rule_text,
            "strategy": strategy,
            "patient_context": patient_context or "(无特定患者上下文)",
            "count": count,
        }
        if extra_vars:
            vars_.update(extra_vars)

        # 渲染 case_template（user_prompt）
        user_prompt = self._substitute_vars(self.case_template, vars_)

        return self.system_prompt, user_prompt

    # ── few-shot 示例注入 ────────────────────────────────────────────────────

    def inject_few_shot(
        self,
        user_prompt: str,
        strategy: str,
        max_examples: int = 3,
    ) -> str:
        """
        从 sample_data/ 中选取与 strategy 匹配的典型 case 作为 few-shot 示例，
        追加到 user_prompt 末尾。

        Args:
            user_prompt: 已渲染的 user_prompt
            strategy: 策略名（决定从哪些 sample 文件中选取）
            max_examples: 最多注入示例数量

        Returns:
            含 few-shot 示例的 user_prompt
        """
        examples = self._load_few_shot_examples(strategy, max_examples)
        if not examples:
            return user_prompt

        examples_block = "\n\n## Few-shot 示例（供参考）\n" + json.dumps(
            examples, ensure_ascii=False, indent=2
        )
        return user_prompt + examples_block

    # ── 提示词版本化 ──────────────────────────────────────────────────────────

    def mark_version(self) -> str:
        """
        记录当前提示词配置版本（时间戳 + 内容哈希）。
        返回 version_id，后续写入报告以支持可复现性。
        """
        ts = datetime.now(timezone.utc).isoformat()
        content = f"{ts}|{self.system_prompt}|{self.case_template}"
        self._version_hash = hashlib.sha256(content.encode()).hexdigest()[:12]
        self._prompt_version = f"v_{ts}|{self._version_hash}"
        return self._prompt_version

    @property
    def prompt_version(self) -> str | None:
        """返回最近一次 mark_version() 产生的版本字符串。"""
        return self._prompt_version

    # ── 内部工具 ─────────────────────────────────────────────────────────────

    def _substitute_vars(self, template: str, vars_: dict[str, Any]) -> str:
        """将 template 中的 {key} 占位符替换为对应值。"""
        for key, val in vars_.items():
            placeholder = f"{{{key}}}"
            if placeholder in template:
                template = template.replace(placeholder, str(val))
        # 保留未替换的占位符（防止漏填）并在调试时告警
        remaining = re.findall(r"\{[^}]+\}", template)
        if remaining:
            import logging

            logging.getLogger(__name__).warning(
                "prompts: unresolved placeholders: %s", remaining
            )
        return template

    def _load_few_shot_examples(
        self, strategy: str, max_examples: int
    ) -> list[dict[str, Any]]:
        """
        从 sample_data/ 加载与 strategy 匹配的仿真 case 作为 few-shot 示例。
        文件名格式：sample_data/<strategy>_examples.json
        """
        sample_path = self.sample_data_dir / f"{strategy}_examples.json"
        if not sample_path.exists():
            # fallback: generic patients_500.json
            generic = self.sample_data_dir / "patients_500.json"
            if not generic.exists():
                return []
            try:
                with open(generic, encoding="utf-8") as f:
                    data = json.load(f)
                examples = data[:max_examples] if isinstance(data, list) else []
            except Exception:
                return []
        else:
            try:
                with open(sample_path, encoding="utf-8") as f:
                    examples = json.load(f)
                if isinstance(examples, dict):
                    examples = examples.get("cases", [])
                examples = examples[:max_examples]
            except Exception:
                return []

        # 抽取关键字段构造 few-shot 示例
        result = []
        for ex in examples:
            if not isinstance(ex, dict):
                continue
            result.append(
                {
                    "case_id": ex.get("case_id", ex.get("patient_id", "unknown")),
                    "medications": ex.get("medications", []),
                    "vitals": ex.get("vitals", {}),
                    "lab_results": ex.get("lab_results", {}),
                    "diagnosis": ex.get("diagnosis", ""),
                    "allergies": ex.get("allergies", []),
                    "medication_history": ex.get("medication_history", []),
                    "generation_rationale": ex.get(
                        "generation_rationale",
                        "典型临床场景示例",
                    ),
                }
            )
        return result


# ── 便捷函数 ──────────────────────────────────────────────────────────────────

def build_prompt(
    rule_text: str,
    strategy: str,
    patient_context: str = "",
    count: int = 10,
    use_few_shot: bool = True,
    sample_data_dir: Path | str | None = None,
) -> tuple[str, str, str]:
    """
    一次性构建提示词（system + user），返回 (system, user, prompt_version)。

    Args:
        rule_text: 规则文本
        strategy: 对抗策略
        patient_context: 患者上下文
        count: 生成 case 数量
        use_few_shot: 是否注入 few-shot 示例
        sample_data_dir: sample_data 目录路径

    Returns:
        (system_prompt, user_prompt, prompt_version)
    """
    pm = PromptManager(sample_data_dir=sample_data_dir)
    system, user = pm.render(rule_text, strategy, patient_context, count)
    if use_few_shot:
        user = pm.inject_few_shot(user, strategy)
    version = pm.mark_version()
    return system, user, version