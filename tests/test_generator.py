"""
tests/test_generator.py
casegen/generator.py 测试：
流水线集成、baseline 对比、benchmark 结果结构。
"""

import json
import tempfile
import pytest
from pathlib import Path

from src.casegen.generator import (
    CaseGenerator,
    BaselineGenerator,
    BenchmarkRunner,
    GenerationResult,
    BenchmarkResult,
    generate_adversarial_cases,
    run_benchmark,
    _standardize_case,
    _assess_case_risk,
    _normalize_medications,
)


# ── 辅助 ─────────────────────────────────────────────────────────────────────────

RULE_TEXT = """
糖皮质激素联用规则：
当患者同时使用糖皮质激素（地塞米松、泼尼松等）
与非甾体抗炎药（阿司匹林、布洛芬等）时，系统应拦截并提示消化道出血风险。
触发条件：同时处方糖皮质激素 + 非甾体抗炎药 → 拦截
"""


# ── _normalize_medications ────────────────────────────────────────────────────

class TestNormalizeMeds:
    def test_str_medication(self):
        result = _normalize_medications(["地塞米松", "阿司匹林"])
        assert len(result) == 2
        assert result[0]["drug_name"] == "地塞米松"

    def test_dict_medication(self):
        result = _normalize_medications([{"name": "地塞米松", "dose": "5mg", "route": "iv"}])
        assert result[0]["drug_name"] == "地塞米松"
        assert result[0]["dose"] == "5mg"

    def test_mixed(self):
        result = _normalize_medications([
            "地塞米松",
            {"name": "阿司匹林", "dose": "100mg", "route": "口服"},
        ])
        assert len(result) == 2
        assert result[1]["drug_name"] == "阿司匹林"

    def test_empty(self):
        assert _normalize_medications([]) == []


# ── _assess_case_risk ─────────────────────────────────────────────────────────

class TestAssessRisk:
    def test_drug_interaction_high_risk(self):
        case = {
            "case_type": "drug_interaction",
            "medications": [{"drug_name": "地塞米松"}, {"drug_name": "阿司匹林"}],
            "vitals": {},
            "lab_results": {},
        }
        risk = _assess_case_risk(case)
        assert risk["medication_risk"] >= 0.8
        assert "联用禁忌缺口" in risk["rule_gaps"]

    def test_single_drug_low_risk(self):
        case = {
            "case_type": "normal",
            "medications": [{"drug_name": "阿莫西林"}],
            "vitals": {},
            "lab_results": {},
        }
        risk = _assess_case_risk(case)
        assert risk["medication_risk"] < 0.5

    def test_extreme_vitals(self):
        case = {
            "case_type": "vital_extreme",
            "medications": [],
            "vitals": {"systolic_bp": 210, "heart_rate": 190},
            "lab_results": {},
        }
        risk = _assess_case_risk(case)
        assert risk["vitals_extremeness"] > 0

    def test_renal_time_dose_gaps(self):
        case = {
            "case_type": "renal_time_dose",
            "medications": [],
            "vitals": {},
            "lab_results": {},
        }
        risk = _assess_case_risk(case)
        assert "肾功能剂量调整缺口" in risk["rule_gaps"]


# ── CaseGenerator 流水线 ───────────────────────────────────────────────────────

class TestCaseGenerator:
    def test_generate_returns_result(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=20)
        assert isinstance(result, GenerationResult)
        assert result.run_id.startswith("run_")
        assert result.total_generated > 0
        assert result.after_scoring > 0
        assert len(result.candidate_cases) > 0

    def test_filter_pass_rate_positive(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=20)
        assert 0.0 <= result.filter_pass_rate <= 1.0

    def test_candidates_sorted_by_score(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=30)
        scores = [c.score for c in result.candidate_cases]
        assert scores == sorted(scores, reverse=True)

    def test_strategy_breakdown_all_positive(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=40)
        for k, v in result.strategy_breakdown.items():
            assert v > 0, f"策略 {k} 生成数量应为正数"

    def test_generate_to_dict_serializable(self):
        gen = CaseGenerator()
        d = gen.generate_to_dict(rule_text=RULE_TEXT, target_count=10)
        assert isinstance(d, dict)
        assert "candidate_cases" in d
        assert json.dumps(d, ensure_ascii=False)  # 验证 JSON 可序列化


class TestGenerateAdversarialCases:
    def test_convenience_function(self):
        out = generate_adversarial_cases(
            rule_text=RULE_TEXT,
            target_count=15,
        )
        assert "candidate_cases" in out
        assert out["total_generated"] > 0

    def test_with_temp_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "result.json"
            out = generate_adversarial_cases(
                rule_text=RULE_TEXT,
                target_count=10,
                output_path=str(out_path),
            )
            assert out_path.exists()
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            assert loaded["total_generated"] == out["total_generated"]


# ── BaselineGenerator ───────────────────────────────────────────────────────────

class TestBaselineGenerator:
    def test_baseline_generates_cases(self):
        baseline = BaselineGenerator()
        cases = baseline.generate(target_count=20)
        assert len(cases) > 0
        assert all(c["strategy"] == "baseline" for c in cases)

    def test_baseline_unique_ids(self):
        baseline = BaselineGenerator()
        cases = baseline.generate(target_count=50)
        ids = [c["case_id"] for c in cases]
        assert len(ids) == len(set(ids)), "case_id 应唯一"


# ── BenchmarkRunner ────────────────────────────────────────────────────────────

class TestBenchmarkRunner:
    def test_benchmark_produces_result(self):
        generator = CaseGenerator()
        baseline_gen = BaselineGenerator()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "bm.json"
            runner = BenchmarkRunner(
                generator, baseline_gen, output_path=str(out_path)
            )
            result = runner.run(rule_text=RULE_TEXT, case_count=20)
            assert isinstance(result, BenchmarkResult)
            assert result.run_id.startswith("bm_")
            assert 0.0 <= result.llm_block_rate <= 1.0
            assert 0.0 <= result.baseline_block_rate <= 1.0

    def test_benchmark_saves_to_file(self):
        generator = CaseGenerator()
        baseline_gen = BaselineGenerator()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "bm2.json"
            runner = BenchmarkRunner(
                generator, baseline_gen, output_path=str(out_path)
            )
            runner.run(rule_text=RULE_TEXT, case_count=20)
            assert out_path.exists()
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            assert isinstance(loaded, list)
            assert len(loaded) >= 1

    def test_run_benchmark_convenience(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "bm3.json"
            result = run_benchmark(
                rule_text=RULE_TEXT,
                case_count=20,
                output_path=str(out_path),
            )
            assert "llm_block_rate" in result
            assert "baseline_block_rate" in result
            assert "improvement" in result
            assert result["improvement"] == round(
                result["llm_block_rate"] - result["baseline_block_rate"], 4
            )

    def test_benchmark_result_to_dict(self):
        generator = CaseGenerator()
        baseline_gen = BaselineGenerator()
        runner = BenchmarkRunner(generator, baseline_gen)
        result = runner.run(rule_text=RULE_TEXT, case_count=20)
        d = result.to_dict()
        assert isinstance(d, dict)
        assert "llm_block_rate" in d
        assert "baseline_block_rate" in d
        assert json.dumps(d, ensure_ascii=False)


# ── 流水线端到端（策略 × 过滤 × 评分）──────────────────────────────

class TestPipelineIntegration:
    def test_no_crash_on_empty_rule(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text="", target_count=5)
        assert result.total_generated >= 0

    def test_target_count_respected(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=50)
        # total_generated 约等于 target_count（策略各自取整）
        assert result.total_generated >= 40

    def test_scored_cases_have_required_fields(self):
        gen = CaseGenerator()
        result = gen.generate(rule_text=RULE_TEXT, target_count=20)
        for sc in result.candidate_cases:
            assert hasattr(sc, "score")
            assert hasattr(sc, "risk_level")
            assert hasattr(sc, "case_fingerprint")
            assert hasattr(sc, "case_data")
            assert sc.score_breakdown is not None
            assert len(sc.reasons) > 0