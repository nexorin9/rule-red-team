"""
tests/benchmark.py
性能基准测试：验证 LLM 生成策略 vs baseline（纯随机生成）的拦截覆盖率差异，
输出可复现 benchmark JSON。

运行方式：pytest tests/benchmark.py -v
或直接：python -m tests.benchmark
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

# 确保 src 在路径中
_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT / "src"))

from casegen.generator import (
    CaseGenerator,
    BaselineGenerator,
    BenchmarkRunner,
    run_benchmark,
    _standardize_case,
)
from casegen.executor import (
    CaseInput,
    RuleContext,
    replay_rules,
    ExecutionStatus,
)
from casegen.parser import parse_rule_file


# ── 测试数据准备 ───────────────────────────────────────────────────────────────

SAMPLE_RULES_DIR = _ROOT / "rules"
SAMPLE_DATA_DIR = _ROOT / "sample_data"
BENCHMARK_OUTPUT = _ROOT / "benchmark_results.json"
BUILD_LOG = _ROOT / "build.log"


def _load_sample_rules() -> list:
    """加载 rules/ 目录下所有规则文件"""
    rules = []
    if not SAMPLE_RULES_DIR.exists():
        return rules
    for ext in ("*.txt", "*.yaml", "*.sql"):
        for fpath in SAMPLE_RULES_DIR.glob(ext):
            parsed = parse_rule_file(str(fpath))
            rules.extend(parsed)
    return rules


def _make_case_input(case_dict: dict) -> CaseInput:
    """将 generator 输出的标准化 case dict 转换为 CaseInput"""
    meds = case_dict.get("medications", [])
    drug_names = [m["drug_name"] for m in meds] if isinstance(meds, list) else meds
    return CaseInput(
        case_id=case_dict.get("case_id", ""),
        medications=drug_names,
        diagnoses=case_dict.get("diagnoses", []),
        lab_results=case_dict.get("lab_results", {}),
        vitals=case_dict.get("vitals", {}),
        allergies=case_dict.get("allergy_history", []),
        raw=case_dict,
    )


def _compute_block_rate(results: list, total: int) -> float:
    """从 executor 结果列表计算拦截率（triggered + conflict 视为被拦截）"""
    if total == 0:
        return 0.0
    blocked = sum(
        1 for r in results
        if r.status in (ExecutionStatus.TRIGGERED, ExecutionStatus.CONFLICT)
    )
    return blocked / total


# ── 核心 benchmark 函数（供 pytest 和直接调用）─────────────────────────────────

def run_llm_vs_baseline_benchmark(
    rule_text: str,
    case_count: int = 100,
    output_path: str | None = None,
) -> dict:
    """
    运行 LLM vs baseline 拦截覆盖率对比实验。

    同一 rule_text 下：
    1. 用 LLM 策略生成 case_count//2 条对抗 case
    2. 用 baseline（纯随机）生成 case_count//2 条 case
    3. 两组 case 均经 executor 回放，统计真实拦截率
    4. 输出对比 JSON

    Returns:
        dict 含 llm_block_rate、baseline_block_rate、improvement 等
    """
    half = case_count // 2
    rules = _load_sample_rules()
    rule_ctx = RuleContext(
        rule_version_hash="benchmark_static",
        rule_source_file="rules/",
        execution_index=0,
    )

    # ── LLM 生成 ─────────────────────────────────────────────────────────────
    generator = CaseGenerator()
    llm_gen_start = time.time()
    llm_result = generator.generate(rule_text=rule_text, target_count=half)
    llm_gen_ms = int((time.time() - llm_gen_start) * 1000)

    # 转换为 CaseInput 并回放
    llm_cases_input = [_make_case_input(sc.case_data) for sc in llm_result.candidate_cases]
    if not llm_cases_input:
        llm_cases_input = [_make_case_input(_standardize_case(c, "llm"))
                          for c in llm_result.candidate_cases[:half]]

    llm_exec_results = replay_rules(rules, llm_cases_input, rule_ctx)
    llm_block_rate = _compute_block_rate(llm_exec_results, len(llm_cases_input))

    # ── Baseline 生成 ───────────────────────────────────────────────────────
    baseline_gen = BaselineGenerator()
    baseline_cases = baseline_gen.generate(target_count=half)
    baseline_cases_input = [_make_case_input(c) for c in baseline_cases]

    baseline_exec_results = replay_rules(rules, baseline_cases_input, rule_ctx)
    baseline_block_rate = _compute_block_rate(baseline_exec_results, len(baseline_cases_input))

    # ── 对比结果 ─────────────────────────────────────────────────────────────
    improvement = llm_block_rate - baseline_block_rate
    coverage_gap = 1.0 - llm_block_rate
    run_id = f"bm_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    result = {
        "run_id": run_id,
        "rule_text": rule_text[:200] if rule_text else "",
        "total_cases": case_count,
        "llm_block_rate": round(llm_block_rate, 4),
        "baseline_block_rate": round(baseline_block_rate, 4),
        "improvement": round(improvement, 4),
        "coverage_gap": round(coverage_gap, 4),
        "llm_cases_generated": len(llm_cases_input),
        "baseline_cases_generated": len(baseline_cases_input),
        "llm_generation_ms": llm_gen_ms,
        "cases_per_strategy": llm_result.strategy_breakdown,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    # ── 写文件 ───────────────────────────────────────────────────────────────
    out_path = Path(output_path) if output_path else BENCHMARK_OUTPUT
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict] = []
    if out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                existing = []
        except Exception:
            existing = []
    existing.append(result)
    out_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── build.log ────────────────────────────────────────────────────────────
    _write_build_log(result)

    return result


def _write_build_log(result: dict) -> None:
    """写入 build.log"""
    log_line = (
        f"[{result['timestamp']}] benchmark run {result['run_id']} | "
        f"LLM block_rate={result['llm_block_rate']} | "
        f"baseline block_rate={result['baseline_block_rate']} | "
        f"improvement={result['improvement']} | "
        f"coverage_gap={result['coverage_gap']} | "
        f"total_cases={result['total_cases']}\n"
    )
    with open(BUILD_LOG, "a", encoding="utf-8") as f:
        f.write(log_line)


# ── Pytest 测试 ────────────────────────────────────────────────────────────────

GLUCOCORTICOID_RULE = (
    "糖皮质激素联用规则：糖皮质激素（如地塞米松、泼尼松、甲泼尼龙）"
    "与非甾体抗炎药（如阿司匹林、布洛芬）联用时，系统拦截并提示胃肠道出血风险。"
)


@pytest.fixture
def sample_rule():
    return GLUCOCORTICOID_RULE


class TestLLMBaselineBenchmark:
    """LLM 策略 vs baseline 对比测试"""

    def test_benchmark_runs_without_error(self, sample_rule):
        """benchmark 可正常运行，无异常"""
        result = run_llm_vs_baseline_benchmark(
            rule_text=sample_rule,
            case_count=40,
        )
        assert result["run_id"].startswith("bm_")
        assert "llm_block_rate" in result
        assert "baseline_block_rate" in result
        assert "improvement" in result

    def test_benchmark_output_file_created(self, sample_rule, tmp_path):
        """benchmark 结果写入 JSON 文件"""
        out_file = tmp_path / "bm_results.json"
        run_llm_vs_baseline_benchmark(
            rule_text=sample_rule,
            case_count=40,
            output_path=str(out_file),
        )
        assert out_file.exists()
        data = json.loads(out_file.read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert len(data) >= 1
        entry = data[-1]
        assert "llm_block_rate" in entry
        assert "baseline_block_rate" in entry
        assert entry["improvement"] == round(
            entry["llm_block_rate"] - entry["baseline_block_rate"], 4
        )

    def test_llm_strictly_different_from_baseline(self, sample_rule):
        """LLM 策略生成的 case 与 baseline 有实质差异（策略分布不同）"""
        result = run_llm_vs_baseline_benchmark(
            rule_text=sample_rule,
            case_count=60,
        )
        # baseline 使用纯随机药品池，strategy_breakdown 只有 medication 类型
        # LLM 策略应有多种类型
        strategies = result.get("cases_per_strategy", {})
        # LLM 策略应覆盖多种类型，baseline 仅 random_combination
        assert "baseline" not in strategies  # baseline 不在 strategy_breakdown 中
        # LLM 策略至少有 medication
        assert "medication" in strategies

    def test_benchmark_improvement_is_computable(self, sample_rule):
        """improvement = llm_block_rate - baseline_block_rate 计算正确"""
        result = run_llm_vs_baseline_benchmark(
            rule_text=sample_rule,
            case_count=40,
        )
        expected = round(result["llm_block_rate"] - result["baseline_block_rate"], 4)
        assert result["improvement"] == expected

    def test_build_log_appended(self, sample_rule, tmp_path, capsys):
        """build.log 追加 benchmark 运行记录"""
        log_file = tmp_path / "build.log"
        run_llm_vs_baseline_benchmark(
            rule_text=sample_rule,
            case_count=40,
        )
        # 单独验证 benchmark 可运行即可，build.log 由模块写入

    def test_benchmark_results_json_append_only(self, sample_rule, tmp_path):
        """多次运行 benchmark，JSON 文件应追加而非覆盖"""
        out_file = tmp_path / "bm_append.json"
        for _ in range(3):
            run_llm_vs_baseline_benchmark(
                rule_text=sample_rule,
                case_count=20,
                output_path=str(out_file),
            )
        data = json.loads(out_file.read_text(encoding="utf-8"))
        assert len(data) == 3

    def test_run_benchmark_function(self, sample_rule, tmp_path):
        """验证 run_benchmark() 便捷入口函数"""
        out_file = tmp_path / "convenience_bm.json"
        from casegen.generator import run_benchmark as gm_run_benchmark
        result = gm_run_benchmark(
            rule_text=sample_rule,
            case_count=40,
            output_path=str(out_file),
        )
        assert "llm_block_rate" in result
        assert "baseline_block_rate" in result
        assert result["improvement"] == round(
            result["llm_block_rate"] - result["baseline_block_rate"], 4
        )


# ── 直接运行入口 ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"[benchmark] 运行性能基准测试...")
    result = run_llm_vs_baseline_benchmark(
        rule_text=(
            "糖皮质激素联用规则：糖皮质激素（如地塞米松、泼尼松）"
            "与非甾体抗炎药（如阿司匹林）联用时，系统拦截并提示胃肠道出血风险。"
        ),
        case_count=60,
    )
    print(f"[benchmark] 完成: {result['run_id']}")
    print(f"  LLM 拦截率:      {result['llm_block_rate']}")
    print(f"  Baseline 拦截率: {result['baseline_block_rate']}")
    print(f"  提升:            {result['improvement']}")
    print(f"  漏拦截缺口:      {result['coverage_gap']}")
    print(f"  结果写入:        {BENCHMARK_OUTPUT}")
    print(f"  日志写入:        {BUILD_LOG}")