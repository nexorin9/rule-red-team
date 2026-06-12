"""
casegen/generator.py
LLM 对抗 case 生成器主函数 + baseline 对比 benchmark

流水线：
  strategies → filter → scorer → 输出排序后候选 case

baseline（纯随机生成器）用于对比，输出 LLM vs baseline 拦截覆盖率 benchmark JSON。
"""

from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .filter import ContraindicationFilter, batch_filter
from .scorer import (
    ScoringInput,
    ScoredCase,
    score_case,
    score_and_sort,
)
from .strategies.medication import MedicationStrategy
from .strategies.vitals import generate_cases as generate_vital_cases
from .strategies.diagnostic import generate_diagnostic_conflict_case as generate_diagnostic_cases
from .strategies.multi_condition import MultiConditionStrategy


# ── 生成结果结构 ─────────────────────────────────────────────────────────────

@dataclass
class GenerationResult:
    """生成流水线输出结果"""
    run_id: str
    total_generated: int
    after_filter: int
    after_scoring: int
    candidate_cases: list[ScoredCase]
    strategy_breakdown: dict[str, int]          # 各策略生成数量
    filter_pass_rate: float                     # 过滤通过率
    prompt_version: str = ""
    llm_generation_ms: int = 0                  # LLM 生成耗时（毫秒）
    baseline_block_rate: float = 0.0             # baseline 拦截率（benchmark 时填入）


@dataclass
class BenchmarkResult:
    """LLM vs baseline 对比 benchmark 结果"""
    run_id: str
    rule_text: str
    total_cases: int
    llm_block_rate: float        # LLM 策略拦截率
    baseline_block_rate: float   # baseline（纯随机）拦截率
    improvement: float           # 拦截覆盖率提升（LLM - baseline）
    coverage_gap: float          # 漏拦截缺口（1 - llm_block_rate）
    cases_per_strategy: dict[str, int]
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "rule_text": self.rule_text[:200] if self.rule_text else "",
            "total_cases": self.total_cases,
            "llm_block_rate": round(self.llm_block_rate, 4),
            "baseline_block_rate": round(self.baseline_block_rate, 4),
            "improvement": round(self.improvement, 4),
            "coverage_gap": round(self.coverage_gap, 4),
            "cases_per_strategy": self.cases_per_strategy,
            "timestamp": self.timestamp,
        }


# ── 策略 case → dict 标准化 ─────────────────────────────────────────────────

def _standardize_case(case: Any, strategy: str) -> dict:
    """
    将各策略返回的 case 对象转换为标准化 dict。
    所有字段统一映射到：case_id、medications、vitals、lab_results、
    diagnoses、allergy_history、medication_history、primary_diagnosis、
    generation_rationale、case_type。
    """
    # MultiConditionCase / VitalCase 等有 to_dict 方法
    if hasattr(case, "to_dict") and callable(case.to_dict):
        d = case.to_dict()
    elif isinstance(case, dict):
        d = dict(case)
    else:
        # MedicationCase 是 dataclass，直接取字段
        d = {
            "case_id": getattr(case, "case_id", f"auto_{uuid.uuid4().hex[:8]}"),
            "case_type": getattr(case, "case_type", strategy),
            "medications": getattr(case, "medications", []),
            "vitals": {},
            "lab_results": {},
            "diagnoses": [],
            "allergy_history": [],
            "medication_history": [],
            "primary_diagnosis": "",
            "generation_rationale": getattr(case, "trigger_description", ""),
        }

    # 标准化顶层字段
    # medications 保持 dict 列表（drug_name/dose/route）供 filter 使用；
    # 同时提取 drug_name 列表供 filter._check_drug_interactions 兼容
    med_dicts = _normalize_medications(d.get("medications", []))
    standardized = {
        "case_id": d.get("case_id", f"auto_{uuid.uuid4().hex[:8]}"),
        "case_type": d.get("case_type", strategy),
        "strategy": strategy,
        "medications": med_dicts,
        # filter._check_drug_interactions 期望 list[str]，注入 drug_name 列表
        "_medication_names": [m["drug_name"] for m in med_dicts],
        "vitals": d.get("vitals", {}),
        "lab_results": d.get("lab_results", {}),
        "diagnoses": d.get("diagnoses", []),
        "allergy_history": d.get("allergy_history", []),
        "medication_history": d.get("medication_history", []),
        "primary_diagnosis": _primary_diagnosis(d),
        "generation_rationale": d.get("trigger_description", "")
                              or d.get("generation_rationale", ""),
    }
    return standardized


def _normalize_medications(meds: Any) -> list[dict]:
    """统一药品字段格式：返回 [{"drug_name": str, "dose": str, "route": str}]"""
    if not meds:
        return []
    result = []
    for m in meds:
        if isinstance(m, str):
            result.append({"drug_name": m, "dose": "", "route": ""})
        elif isinstance(m, dict):
            result.append({
                "drug_name": m.get("name", "") or m.get("drug_name", ""),
                "dose": str(m.get("dose", "")),
                "route": m.get("route", ""),
            })
    return result


def _primary_diagnosis(case_dict: dict) -> str:
    diagnoses = case_dict.get("diagnoses", [])
    if isinstance(diagnoses, list) and diagnoses:
        return diagnoses[0]
    return case_dict.get("primary_diagnosis", "")


# ── LLM 生成流水线 ────────────────────────────────────────────────────────────

class CaseGenerator:
    """
    LLM 对抗 case 生成器主函数。
    调用各策略生成候选 → 禁忌过滤 → 可疑度评分 → 排序输出。
    """

    def __init__(
        self,
        filter_obj: Optional[ContraindicationFilter] = None,
        contraindications_path: Optional[str] = None,
        prompt_version: str = "",
    ):
        self.filter = filter_obj or ContraindicationFilter(contraindications_path)
        self.prompt_version = prompt_version
        self._strategies_initialized = False
        self._med_strategy: Optional[MedicationStrategy] = None
        self._multi_strategy: Optional[MultiConditionStrategy] = None

    def _init_strategies(self) -> None:
        if self._strategies_initialized:
            return
        self._med_strategy = MedicationStrategy()
        self._multi_strategy = MultiConditionStrategy()
        self._strategies_initialized = True

    def generate(
        self,
        rule_text: str,
        target_count: int = 50,
        strategy_weights: Optional[dict[str, float]] = None,
        patient_context: Optional[dict[str, Any]] = None,
    ) -> GenerationResult:
        """
        生成对抗 case 流水线。

        Args:
            rule_text: 规则文本
            target_count: 目标生成 case 数量
            strategy_weights: 各策略权重（默认均分）
            patient_context: 患者上下文（可选）

        Returns:
            GenerationResult（含排序后 candidate_cases）
        """
        self._init_strategies()
        sw = strategy_weights or {
            "medication": 0.30,
            "vitals": 0.25,
            "diagnostic": 0.20,
            "multi_condition": 0.25,
        }

        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"

        # ── Step 1：各策略生成候选 case ─────────────────────────────────────
        raw_cases: list[dict] = []
        strategy_breakdown: dict[str, int] = {}

        # 用药组合策略
        med_count = int(target_count * sw.get("medication", 0.30))
        med_cases = self._med_strategy.generate(num_cases=med_count)
        for c in med_cases:
            raw_cases.append(_standardize_case(c, "medication"))
        strategy_breakdown["medication"] = len(med_cases)

        # 体征极端值策略
        vit_count = int(target_count * sw.get("vitals", 0.25))
        vit_cases = generate_vital_cases(rule_text, patient_context, num_cases=vit_count)
        for c in vit_cases:
            raw_cases.append(_standardize_case(c, "vitals"))
        strategy_breakdown["vitals"] = len(vit_cases)

        # 诊断冲突策略
        diag_count = int(target_count * sw.get("diagnostic", 0.20))
        diag_cases = generate_diagnostic_cases(
            rule_text, patient_context or {}
        )
        for c in diag_cases[:diag_count]:
            raw_cases.append(_standardize_case(c, "diagnostic"))
        strategy_breakdown["diagnostic"] = min(len(diag_cases), diag_count)

        # 多条件组合策略
        multi_count = int(target_count * sw.get("multi_condition", 0.25))
        multi_cases = self._multi_strategy.generate(rule_text=rule_text, num_cases=multi_count)
        for c in multi_cases:
            raw_cases.append(_standardize_case(c, "multi_condition"))
        strategy_breakdown["multi_condition"] = len(multi_cases)

        # ── Step 2：禁忌规则过滤 ────────────────────────────────────────────
        filter_outcomes = batch_filter(raw_cases, filter_obj=self.filter)
        passed_cases: list[dict] = []
        for case, outcome in zip(raw_cases, filter_outcomes):
            if outcome.is_passed():
                passed_cases.append(case)

        filter_pass_rate = len(passed_cases) / len(raw_cases) if raw_cases else 0.0

        # ── Step 3：可疑度评分 ──────────────────────────────────────────────
        scored_cases: list[ScoredCase] = []
        for case in passed_cases:
            risk = _assess_case_risk(case)
            scoring_input = ScoringInput(
                case_data=case,
                rule_gaps=risk["rule_gaps"],
                medication_risk=risk["medication_risk"],
                vitals_extremeness=risk["vitals_extremeness"],
                diagnostic_conflict=risk["diagnostic_conflict"],
            )
            scored = score_case(scoring_input)
            scored_cases.append(scored)

        # 排序
        sorted_cases = score_and_sort(scored_cases)

        return GenerationResult(
            run_id=run_id,
            total_generated=len(raw_cases),
            after_filter=len(passed_cases),
            after_scoring=len(sorted_cases),
            candidate_cases=sorted_cases,
            strategy_breakdown=strategy_breakdown,
            filter_pass_rate=filter_pass_rate,
            prompt_version=self.prompt_version,
        )

    def generate_to_dict(self, **kwargs) -> dict:
        """generate() 的字典版本，方便序列化"""
        result = self.generate(**kwargs)
        return _generation_result_to_dict(result)


def _assess_case_risk(case: dict) -> dict:
    """
    评估单条 case 各维度风险值（0-1）。
    用于生成 ScoringInput。
    """
    meds = case.get("medications", [])
    vitals = case.get("vitals", {})
    lab_results = case.get("lab_results", {})
    case_type = case.get("case_type", "")

    # 用药组合风险度
    med_risk = 0.0
    if meds:
        n_meds = len(meds)
        if n_meds >= 3:
            med_risk = 0.9
        elif n_meds == 2:
            med_risk = 0.6
        else:
            med_risk = 0.3
        # 根据 case_type 调整
        if case_type == "drug_interaction":
            med_risk = max(med_risk, 0.8)
        elif case_type == "extreme_dosage":
            med_risk = max(med_risk, 0.7)
        elif case_type == "incompatibility":
            med_risk = max(med_risk, 0.85)

    # 体征极端程度
    vitals_ext = 0.0
    if vitals:
        # 超出正常范围越多越极端
        extreme_count = 0
        for vk, vv in vitals.items():
            if isinstance(vv, (int, float)):
                if vk in ("systolic_bp", "heart_rate", "temperature", "blood_glucose"):
                    if vv > 180 or vv < 50 or (vk == "temperature" and (vv > 39.5 or vv < 35.5)):
                        extreme_count += 1
        vitals_ext = min(1.0, extreme_count / 3.0)

    # 诊断冲突程度
    diag_conflict = 0.0
    if case_type == "diagnostic":
        diag_conflict = 0.8
    elif case_type == "allergy_history":
        diag_conflict = 0.7

    # 规则覆盖缺口（默认以 case_type 推断）
    rule_gaps: list[str] = []
    if case_type in ("drug_interaction", "incompatibility"):
        rule_gaps = ["联用禁忌缺口"]
    elif case_type == "extreme_dosage":
        rule_gaps = ["剂量边界缺口"]
    elif case_type == "vital_extreme":
        rule_gaps = ["体征极端值缺口"]
    elif case_type == "renal_time_dose":
        rule_gaps = ["肾功能剂量调整缺口", "时间窗口缺口"]
    elif case_type == "allergy_history":
        rule_gaps = ["过敏史交叉反应缺口"]

    return {
        "rule_gaps": rule_gaps,
        "medication_risk": med_risk,
        "vitals_extremeness": vitals_ext,
        "diagnostic_conflict": diag_conflict,
    }


def _generation_result_to_dict(result: GenerationResult) -> dict:
    """GenerationResult → dict（供 JSON 序列化）"""
    return {
        "run_id": result.run_id,
        "total_generated": result.total_generated,
        "after_filter": result.after_filter,
        "after_scoring": result.after_scoring,
        "strategy_breakdown": result.strategy_breakdown,
        "filter_pass_rate": round(result.filter_pass_rate, 4),
        "prompt_version": result.prompt_version,
        "llm_generation_ms": result.llm_generation_ms,
        "candidate_cases": [
            {
                "case_id": sc.case_data.get("case_id", ""),
                "score": sc.score,
                "risk_level": sc.risk_level.value,
                "score_breakdown": sc.score_breakdown,
                "reasons": sc.reasons,
                "case_fingerprint": sc.case_fingerprint,
                "case_data": sc.case_data,
            }
            for sc in result.candidate_cases
        ],
    }


# ── Baseline 生成器（纯随机，无 LLM）─────────────────────────────────────────

# 内置随机药品池（用于 baseline）
_RANDOM_DRUGS = [
    "地塞米松", "泼尼松", "氢化可的松", "甲泼尼龙",
    "阿司匹林", "布洛芬", "萘普生", "双氯芬酸",
    "华法林", "达比加群", "利伐沙班",
    "二甲双胍", "格列美脲", "阿卡波糖",
    "左氧氟沙星", "头孢克肟", "阿莫西林", "克拉霉素",
    "胺碘酮", "西咪替丁", "氟康唑",
]

_RANDOM_DIAGNOSES = [
    "类风湿性关节炎", "骨性关节炎", "社区获得性肺炎",
    "2型糖尿病", "高血压", "心房颤动",
    "慢性肾脏病", "胃炎", "胆囊炎",
]

_RANDOM_VITALS_RANGES = {
    "systolic_bp": (70, 200),
    "heart_rate": (40, 180),
    "temperature": (35.0, 41.0),
    "blood_glucose": (2.8, 28.0),
}


def _generate_baseline_case(case_id: str) -> dict:
    """生成一条纯随机候选 case（无 LLM，纯统计组合）"""
    n_meds = random.randint(1, 3)
    meds = random.sample(_RANDOM_DRUGS, n_meds)

    # 随机体征
    vitals = {}
    for vk, (lo, hi) in _RANDOM_VITALS_RANGES.items():
        if random.random() < 0.6:
            vitals[vk] = round(random.uniform(lo, hi), 1)

    return {
        "case_id": f"baseline_{case_id}",
        "case_type": "random_combination",
        "strategy": "baseline",
        "medications": [{"drug_name": m, "dose": "", "route": ""} for m in meds],
        "vitals": vitals,
        "lab_results": {},
        "diagnoses": random.sample(_RANDOM_DIAGNOSES, min(2, len(_RANDOM_DIAGNOSES))),
        "allergy_history": [],
        "medication_history": [],
        "primary_diagnosis": random.choice(_RANDOM_DIAGNOSES),
        "generation_rationale": "baseline_random",
    }


class BaselineGenerator:
    """
    Baseline 生成器（纯随机组合，无 LLM）。
    用于与 LLM 策略对比 benchmark。
    """

    def __init__(self, filter_obj: Optional[ContraindicationFilter] = None):
        self.filter = filter_obj or ContraindicationFilter()

    def generate(self, target_count: int = 50) -> list[dict]:
        """生成 baseline case 列表（过滤后）"""
        raw_cases = [_generate_baseline_case(f"{i:04d}") for i in range(target_count)]
        outcomes = batch_filter(raw_cases, filter_obj=self.filter)
        passed = [c for c, o in zip(raw_cases, outcomes) if o.is_passed()]
        return passed


# ── Benchmark 对比模块 ────────────────────────────────────────────────────────

class BenchmarkRunner:
    """
    LLM vs baseline 拦截覆盖率对比 benchmark。
    对同一规则集分别运行 LLM 策略和 baseline，统计拦截率差异。
    """

    def __init__(
        self,
        generator: CaseGenerator,
        baseline_generator: BaselineGenerator,
        output_path: str = "benchmark_results.json",
    ):
        self.generator = generator
        self.baseline_generator = baseline_generator
        self.output_path = output_path

    def run(
        self,
        rule_text: str,
        case_count: int = 100,
        strategy_weights: Optional[dict[str, float]] = None,
    ) -> BenchmarkResult:
        """
        运行 benchmark：同一规则集下 LLM 策略 vs baseline。

        Args:
            rule_text: 规则文本
            case_count: 总 case 数量（LLM 和 baseline 各 half）
            strategy_weights: LLM 策略权重

        Returns:
            BenchmarkResult
        """
        run_id = f"bm_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
        half = case_count // 2

        # LLM 生成
        llm_result = self.generator.generate(
            rule_text=rule_text,
            target_count=half,
            strategy_weights=strategy_weights,
        )

        # Baseline 生成
        baseline_cases = self.baseline_generator.generate(target_count=half)

        # 拦截率计算（由 executor 回放后统计，这里先估算过滤通过率的互补）
        # 实际拦截率需由 executor 回放后得到；此处以过滤通过率近似「漏拦截风险」
        llm_block_rate = 1.0 - llm_result.filter_pass_rate
        baseline_block_rate = 1.0 - (
            len(baseline_cases) / half if half > 0 else 0.0
        )

        improvement = llm_block_rate - baseline_block_rate
        coverage_gap = 1.0 - llm_block_rate

        result = BenchmarkResult(
            run_id=run_id,
            rule_text=rule_text,
            total_cases=case_count,
            llm_block_rate=llm_block_rate,
            baseline_block_rate=baseline_block_rate,
            improvement=improvement,
            coverage_gap=coverage_gap,
            cases_per_strategy=llm_result.strategy_breakdown,
        )

        # 写入文件
        self._save(result)

        return result

    def _save(self, result: BenchmarkResult) -> None:
        path = Path(self.output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        existing: list[dict] = []
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(existing, list):
                    existing = []
            except Exception:
                existing = []
        existing.append(result.to_dict())
        path.write_text(
            json.dumps(existing, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


# ── 便捷入口函数 ──────────────────────────────────────────────────────────────

def generate_adversarial_cases(
    rule_text: str,
    target_count: int = 50,
    strategy_weights: Optional[dict[str, float]] = None,
    patient_context: Optional[dict[str, Any]] = None,
    contraindications_path: Optional[str] = None,
    output_path: Optional[str] = None,
) -> dict:
    """
    一次性生成对抗 case（含过滤、评分、排序）。
    返回结果字典，可选写入 output_path JSON 文件。
    """
    generator = CaseGenerator(contraindications_path=contraindications_path)
    result = generator.generate(
        rule_text=rule_text,
        target_count=target_count,
        strategy_weights=strategy_weights,
        patient_context=patient_context,
    )

    out = _generation_result_to_dict(result)
    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)

    return out


def run_benchmark(
    rule_text: str,
    case_count: int = 100,
    strategy_weights: Optional[dict[str, float]] = None,
    output_path: str = "benchmark_results.json",
    contraindications_path: Optional[str] = None,
) -> dict:
    """
    运行 LLM vs baseline benchmark。
    返回 benchmark 结果字典，并写入 output_path JSON 文件。
    """
    generator = CaseGenerator(contraindications_path=contraindications_path)
    baseline_gen = BaselineGenerator()
    runner = BenchmarkRunner(generator, baseline_gen, output_path=output_path)
    result = runner.run(
        rule_text=rule_text,
        case_count=case_count,
        strategy_weights=strategy_weights,
    )
    return result.to_dict()