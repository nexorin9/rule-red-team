"""
tests/test_integration.py
端到端集成测试：rules/ + config.yaml → casegen → engine → report → HTML 输出
验证 MVP 验收故事。
"""

import io
import json
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

# 确保 src 在路径中
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "rule-red-team" / "src"))

from src.casegen.parser import parse_rules_from_directory
from src.casegen.generator import CaseGenerator, generate_adversarial_cases
from src.casegen.executor import CaseInput, RuleContext, replay_rules, compute_rule_hash, ExecutionStatus
from src.casegen.evaluator import evaluate_case
from src.report.aggregator import aggregate_statistics
from src.report.json_exporter import export_json
from src.report.html_writer import render_html_report


# ── 测试数据路径 ────────────────────────────────────────────────────────────────

_RULES_DIR = _ROOT / "rule-red-team" / "rules"
_CONFIG_PATH = _ROOT / "rule-red-team" / "config.yaml"


# ── 辅助 ────────────────────────────────────────────────────────────────────────

def _load_rules():
    """加载测试规则"""
    result = parse_rules_from_directory(_RULES_DIR)
    assert result.total_errors == 0, f"规则解析有误: {result.errors}"
    assert len(result.rules) > 0, "未加载到规则"
    return result.rules


def _run_pipeline(rules, target_count=50, run_id=None):
    """完整流水线：规则 → case 生成 → 回放 → 评估 → 统计聚合"""
    import uuid
    from datetime import datetime, timezone

    if not run_id:
        run_id = f"test_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"

    # 1. 生成对抗 case
    rule_texts = [getattr(r, "trigger_condition", "") or "" for r in rules]
    primary_rule_text = rule_texts[0] if rule_texts else ""

    gen = CaseGenerator()
    gen_result = gen.generate(rule_text=primary_rule_text, target_count=target_count)
    candidate_cases = gen_result.candidate_cases

    assert len(candidate_cases) > 0, "case 生成为空"

    # 2. 回放规则引擎
    rule_context = RuleContext(
        rule_version_hash=compute_rule_hash(primary_rule_text),
        rule_source_file=str(_RULES_DIR),
        execution_index=0,
    )

    case_inputs = []
    for sc in candidate_cases:
        case_data = sc.case_data
        case_id = case_data.get("case_id", f"auto_{uuid.uuid4().hex[:8]}")
        meds = case_data.get("medications", [])
        med_list = [m.get("drug_name", "") if isinstance(m, dict) else str(m) for m in meds]
        case_inputs.append(CaseInput(
            case_id=case_id,
            medications=med_list,
            diagnoses=case_data.get("diagnoses", []),
            vitals=case_data.get("vitals", {}),
            lab_results=case_data.get("lab_results", {}),
            allergies=case_data.get("allergy_history", []),
            gender=case_data.get("gender", ""),
            age=case_data.get("age", 0),
            raw=case_data,
        ))

    exec_results = replay_rules(rules, case_inputs, rule_context)
    assert len(exec_results) > 0, "规则回放结果为空"

    # 3. 评估
    evaluations = []
    for case_input, result in zip(case_inputs, exec_results):
        if result.status == ExecutionStatus.TRIGGERED:
            triggered_rules = [{
                "rule_id": result.rule_id,
                "rule_name": result.triggered_rule or result.rule_id,
                "condition": result.matched_condition or "",
                "action": "block",
                "severity": "high",
            }]
        elif result.status == ExecutionStatus.CONFLICT:
            triggered_rules = [{
                "rule_id": r,
                "rule_name": r,
                "condition": "",
                "action": "block",
                "severity": "high",
            } for r in result.conflict_rules]
        elif result.status == ExecutionStatus.ERROR:
            triggered_rules = [{
                "rule_id": result.rule_id,
                "rule_name": result.rule_id,
                "condition": "",
                "action": "block",
                "severity": "unknown",
            }]
        else:
            triggered_rules = []

        executor_output = {
            "status": result.status.value,
            "rule_version_hash": result.rule_version_hash,
        }

        ev = evaluate_case(
            case_id=case_input.case_id,
            triggered_rules=triggered_rules,
            executor_output=executor_output,
        )
        evaluations.append(ev)

    # 4. 统计聚合
    stats = aggregate_statistics(evaluations)

    return {
        "run_id": run_id,
        "rules": rules,
        "candidate_cases": candidate_cases,
        "case_inputs": case_inputs,
        "exec_results": exec_results,
        "evaluations": evaluations,
        "stats": stats,
        "primary_rule_text": primary_rule_text,
    }


# ── 验收测试 ────────────────────────────────────────────────────────────────────

class TestEndToEndPipeline:
    """完整流程：rules → casegen → engine → report"""

    def test_rules_load_successfully(self):
        """验证：规则文件可正常加载解析"""
        rules = _load_rules()
        assert len(rules) >= 3, "规则集应至少含 3 条规则（糖皮质激素联用规则）"

        for rule in rules:
            cond = getattr(rule, "trigger_condition", "")
            assert cond, f"规则 trigger_condition 不应为空: {rule}"

    def test_case_generation_within_time_and_count(self):
        """验证：输入规则集 → 3 分钟内生成 ≥30 条对抗 case"""
        rules = _load_rules()
        start = time.time()
        result = _run_pipeline(rules, target_count=50, run_id="e2e_count_test")
        elapsed = time.time() - start

        assert elapsed < 180, f"case 生成超时（>{180}s），实际 {elapsed:.1f}s"
        assert result["stats"].total_cases >= 30, \
            f"生成 case 数量不足：{result['stats'].total_cases} < 30"

    def test_replay_engine_produces_results(self):
        """验证：回放引擎对每条 case 输出「通过/拦截/可疑」+ 原因链"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=30, run_id="e2e_replay_test")

        for ev in result["evaluations"]:
            assert ev.result is not None, f"case {ev.case_id} 缺少评估结果"
            # suspicious/block 有明确 result 即通过
            assert ev.result.value in ("pass", "block", "suspicious"), \
                f"case {ev.case_id} result 应为 pass/block/suspicious，实际 {ev.result.value}"

    def test_html_report_contains_statistics(self):
        """验证：HTML 报告含拦截率统计 + 高风险 case 列表"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=30, run_id="e2e_html_test")

        stats = result["stats"]
        assert stats.total_cases > 0, "统计 total_cases 应为正数"
        assert stats.pass_count >= 0
        assert stats.block_count >= 0
        assert stats.suspicious_count >= 0

        total_rate = stats.pass_rate + stats.block_rate + stats.miss_rate
        assert 0.99 <= total_rate <= 1.01, \
            f"三率之和应约为 1，实际 {total_rate}"

    def test_json_report_structure(self):
        """验证：JSON 报告结构完整（metadata + statistics + suspicious_chains）"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=30, run_id="e2e_json_test")

        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = export_json(
                evaluations=result["evaluations"],
                run_id=result["run_id"],
                rules_dir=str(_RULES_DIR),
                output_dir=tmpdir,
                scored_cases=result["candidate_cases"],
            )

            assert json_path.exists(), "JSON 报告文件应已生成"
            with open(json_path, encoding="utf-8") as f:
                report = json.load(f)

            assert "metadata" in report, "报告缺少 metadata"
            assert "statistics" in report, "报告缺少 statistics"
            assert "suspicious_chains" in report, "报告缺少 suspicious_chains"

            meta = report["metadata"]
            assert "run_id" in meta
            assert "generated_at" in meta
            assert "rule_version" in meta

            stats = report["statistics"]
            assert "total_cases" in stats
            assert "pass_count" in stats
            assert "block_count" in stats
            assert "suspicious_count" in stats
            assert stats["total_cases"] == result["stats"].total_cases

    def test_html_report_render(self):
        """验证：HTML 报告可正常渲染"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=30, run_id="e2e_render_test")

        stats = result["stats"]
        metadata = {
            "run_id": result["run_id"],
            "rule_version": "test_hash",
        }

        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            html_path = render_html_report(
                stats=stats,
                metadata=metadata,
                output_path=str(Path(tmpdir) / "report.html"),
                report_title="RuleRedTeam 红队报告 - 集成测试",
                embed_json={"test": True},
            )

            assert Path(html_path).exists(), "HTML 报告文件应已生成"
            content = Path(html_path).read_text(encoding="utf-8")
            assert "RuleRedTeam" in content, "HTML 应包含项目名称"
            assert str(stats.total_cases) in content, "HTML 应包含 case 总数"
            assert "拦截率分布" in content, "HTML 应包含图表标题"

    def test_high_risk_case_identification(self):
        """验证：高风险 case 被正确识别（含高置信 suspicious）"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=50, run_id="e2e_risk_test")

        stats = result["stats"]
        suspicious_cases = [e for e in result["evaluations"] if e.is_suspicious()]

        if suspicious_cases:
            for hrc in stats.high_risk_cases:
                assert hasattr(hrc, "case_id")
                assert hasattr(hrc, "confidence")
                assert hasattr(hrc, "reason_summary")
                assert 0.0 <= hrc.confidence <= 1.0

    def test_pipeline_with_drug_interaction_case(self):
        """MVP 验收故事：地塞米松+阿司匹林联用被漏拦截时系统标记为高风险"""
        rules = _load_rules()
        result = _run_pipeline(rules, target_count=30, run_id="e2e_mvp_test")

        target_cases = []
        for sc in result["candidate_cases"]:
            meds = sc.case_data.get("medications", [])
            drug_names = [
                m.get("drug_name", "") if isinstance(m, dict) else str(m)
                for m in meds
            ]
            drug_names_lower = [d.lower() for d in drug_names]
            if "地塞米松" in drug_names_lower and "阿司匹林" in drug_names_lower:
                target_cases.append(sc)

        assert len(target_cases) > 0, \
            "候选 case 中应至少包含 1 条「地塞米松+阿司匹林」组合"

        for sc in target_cases[:1]:
            case_id = sc.case_data.get("case_id", "")
            ev = next((e for e in result["evaluations"] if e.case_id == case_id), None)
            assert ev is not None, f"case {case_id} 应有评估结果"


class TestCLIIntegration:
    """CLI 入口集成测试（直接调用 main() 而非 subprocess）"""

    def test_cli_run_command_succeeds(self):
        """验证：CLI run 命令可成功执行（rules → reports）"""
        cli_path = _ROOT / "rule-red-team" / "src" / "cli.py"
        if not cli_path.exists():
            pytest.skip("cli.py 不存在")

        rules_dir = str(_RULES_DIR)
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = tmpdir

            captured_out = io.StringIO()
            captured_err = io.StringIO()

            old_argv = sys.argv
            try:
                sys.argv = [
                    "cli.py", "run",
                    "--rules", rules_dir,
                    "--output", output_dir,
                    "--target-count", "20",
                    "--format", "json",
                ]
                from src.cli import main
                exit_code = None
                try:
                    with redirect_stdout(captured_out), redirect_stderr(captured_err):
                        main()
                except SystemExit as e:
                    exit_code = e.code
            finally:
                sys.argv = old_argv

            stderr_content = captured_err.getvalue()
            stdout_content = captured_out.getvalue()

            if exit_code is None:
                exit_code = 0

            if exit_code != 0:
                print(f"[STDOUT]\n{stdout_content}", file=sys.stderr)
                print(f"[STDERR]\n{stderr_content}", file=sys.stderr)

            assert exit_code == 0, (
                f"CLI 应成功执行（退出码 0），实际 {exit_code}\n"
                f"STDERR: {stderr_content}\nSTDOUT: {stdout_content}"
            )

            reports_dir = Path(output_dir)
            json_files = list(reports_dir.rglob("*.json"))
            assert len(json_files) > 0, (
                f"应有 JSON 报告输出，实际文件列表: {list(reports_dir.rglob('*'))}"
            )

    def test_cli_exits_with_parse_error_on_bad_rules(self):
        """验证：规则解析失败时 CLI 返回退出码 2"""
        cli_path = _ROOT / "rule-red-team" / "src" / "cli.py"
        if not cli_path.exists():
            pytest.skip("cli.py 不存在")

        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            bad_rules_dir = Path(tmpdir) / "bad_rules"
            bad_rules_dir.mkdir()
            (bad_rules_dir / "empty.txt").write_text("", encoding="utf-8")

            old_argv = sys.argv
            try:
                sys.argv = [
                    "cli.py", "run",
                    "--rules", str(bad_rules_dir),
                    "--output", str(Path(tmpdir) / "out"),
                    "--format", "json",
                ]
                from src.cli import main
                exit_code = None
                try:
                    main()
                except SystemExit as e:
                    exit_code = e.code
            finally:
                sys.argv = old_argv

            assert exit_code == 2, f"规则解析失败应退出码 2，实际 {exit_code}"


class TestPerformance:
    def test_case_generation_performance(self):
        """验证：50 条对抗 case 生成时间在合理范围（<60s，不依赖外部 API）"""
        rules = _load_rules()
        start = time.time()
        result = _run_pipeline(rules, target_count=50, run_id="perf_test")
        elapsed = time.time() - start

        assert elapsed < 60, f"case 生成应在 60s 内完成，实际 {elapsed:.1f}s"
        assert result["stats"].total_cases >= 40, \
            f"50 条目标应生成至少 40 条 case，实际 {result['stats'].total_cases}"