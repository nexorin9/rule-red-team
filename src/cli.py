"""
CLI 入口模块：python -m rulredteam run --rules ./rules --output ./reports
支持本地单次运行，集成 casegen + engine + report 全流程。
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ── 全局退出码 ────────────────────────────────────────────────────────────────
EXIT_SUCCESS = 0
EXIT_GENERAL_ERROR = 1
EXIT_RULE_PARSE_ERROR = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rulredteam",
        description="RuleRedTeam · 临床规则对抗性红队工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ── run 子命令 ───────────────────────────────────────────────────────────
    run_parser = sub.add_parser("run", help="运行红队对抗性测试")
    run_parser.add_argument(
        "--rules", required=True, help="规则文件目录（rules/）"
    )
    run_parser.add_argument(
        "--output", required=True, help="报告输出目录（reports/）"
    )
    run_parser.add_argument(
        "--config", default="config.yaml", help="配置文件路径（默认 config.yaml）"
    )
    run_parser.add_argument(
        "--strategy",
        default="balanced",
        choices=["balanced", "medication", "vitals", "diagnostic", "multi"],
        help="生成策略（默认 balanced）"
    )
    run_parser.add_argument(
        "--target-count", type=int, default=50, help="目标生成 case 数量（默认 50）"
    )
    run_parser.add_argument(
        "--run-id", default=None, help="指定运行 ID（默认自动生成）"
    )
    run_parser.add_argument(
        "--baseline",
        action="store_true",
        help="同时运行 baseline 对比 benchmark"
    )
    run_parser.add_argument(
        "--format",
        default="both",
        choices=["json", "html", "both"],
        help="报告格式（默认 both）"
    )
    run_parser.add_argument(
        "--contraindications",
        default=None,
        help="禁忌规则库 JSON 文件路径（默认使用内置数据）"
    )
    return parser


def load_config(config_path: str) -> dict:
    """加载 config.yaml 配置"""
    import yaml

    config_file = Path(config_path)
    if not config_file.exists():
        return {}

    with open(config_file, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return raw or {}


def load_rules(rules_dir: str) -> tuple[list, list]:
    """
    加载规则目录，返回 (rules, errors)
    使用 casegen.parser 解析 .txt/.yaml/.sql 文件。
    """
    from .casegen.parser import parse_rule_file, parse_rules_from_directory

    rules_dir_path = Path(rules_dir)
    if not rules_dir_path.exists():
        return [], [f"规则目录不存在: {rules_dir}"]

    result = parse_rules_from_directory(rules_dir_path)
    rules = result.rules
    errors = result.errors
    return rules, errors


def run_red_team(
    rules_dir: str,
    output_dir: str,
    config_path: str,
    strategy: str,
    target_count: int,
    run_id: Optional[str],
    baseline: bool,
    report_format: str,
    contraindications_path: Optional[str],
) -> int:
    """
    核心运行函数：规则解析 → case 生成 → 回放 → 评估 → 报告导出
    返回退出码。
    """
    from .casegen.executor import CaseInput, RuleContext, replay_rules, compute_rule_hash, ExecutionStatus
    from .casegen.evaluator import CaseEvaluation, evaluate_case, EvaluationResult, ReasonChain
    from .casegen.generator import (
        CaseGenerator,
        BaselineGenerator,
        BenchmarkRunner,
        generate_adversarial_cases,
    )
    from .report.aggregator import aggregate_statistics
    from .report.json_exporter import export_json, update_report_index

    # 1. 加载配置
    config = load_config(config_path)

    # 2. 解析规则
    rules, parse_errors = load_rules(rules_dir)
    if parse_errors:
        print("[ERROR] 规则解析失败：", file=sys.stderr)
        for e in parse_errors:
            print(f"  - {e}", file=sys.stderr)
        return EXIT_RULE_PARSE_ERROR

    if not rules:
        print("[ERROR] 未找到有效规则", file=sys.stderr)
        return EXIT_RULE_PARSE_ERROR

    print(f"[INFO] 已加载 {len(rules)} 条规则")

    # 3. 生成 run_id
    if not run_id:
        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"

    # 4. 生成对抗 case
    rule_texts = []
    for rule in rules:
        txt = getattr(rule, "trigger_condition", "") or ""
        if txt:
            rule_texts.append(txt)

    strategy_weights_map = {
        "balanced": None,  # None → generator 默认
        "medication": {"medication": 0.6, "vitals": 0.1, "diagnostic": 0.1, "multi_condition": 0.2},
        "vitals": {"medication": 0.1, "vitals": 0.6, "diagnostic": 0.1, "multi_condition": 0.2},
        "diagnostic": {"medication": 0.1, "vitals": 0.1, "diagnostic": 0.6, "multi_condition": 0.2},
        "multi": {"medication": 0.2, "vitals": 0.2, "diagnostic": 0.2, "multi_condition": 0.4},
    }
    strategy_weights = strategy_weights_map.get(strategy)

    contra_path = contraindications_path or config.get("contraindications_path")

    print(f"[INFO] 开始生成 {target_count} 条对抗 case（策略: {strategy}）...")

    # 取第一条规则的 trigger_condition 作为主规则文本
    primary_rule_text = rule_texts[0] if rule_texts else ""

    generation_result = generate_adversarial_cases(
        rule_text=primary_rule_text,
        target_count=target_count,
        strategy_weights=strategy_weights,
        contraindications_path=contra_path,
    )

    candidate_cases = generation_result.get("candidate_cases", [])
    print(f"[INFO] 生成完成：{len(candidate_cases)} 条候选 case（含评分排序）")

    # 5. 回放规则引擎
    print("[INFO] 开始回放规则引擎...")
    rule_context = RuleContext(
        rule_version_hash=compute_rule_hash(primary_rule_text),
        rule_source_file=rules_dir,
        execution_index=0,
    )

    case_inputs: list[CaseInput] = []
    for sc in candidate_cases:
        case_data = sc.get("case_data", {})
        case_id = case_data.get("case_id", f"auto_{uuid.uuid4().hex[:8]}")
        meds = case_data.get("medications", [])
        # 标准化 medications 为字符串列表
        med_list = [m.get("drug_name", "") if isinstance(m, dict) else str(m) for m in meds]
        diag_list = case_data.get("diagnoses", [])
        vitals = case_data.get("vitals", {})
        lab_results = case_data.get("lab_results", {})
        allergies = case_data.get("allergy_history", [])

        case_input = CaseInput(
            case_id=case_id,
            medications=med_list,
            diagnoses=diag_list,
            vitals=vitals,
            lab_results=lab_results,
            allergies=allergies,
            gender=case_data.get("gender", ""),
            age=case_data.get("age", 0),
            raw=case_data,
        )
        case_inputs.append(case_input)

    exec_results = replay_rules(rules, case_inputs, rule_context)
    print(f"[INFO] 回放完成：{len(exec_results)} 条执行结果")

    # 6. 评估
    print("[INFO] 开始评估...")
    evaluations: list[CaseEvaluation] = []
    for case_input, result in zip(case_inputs, exec_results):
        # 转换 ExecutionResult → evaluate_case 所需格式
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

    # 7. 导出 JSON 报告
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    print(f"[INFO] 导出报告到 {output_dir}...")
    json_path = export_json(
        evaluations=evaluations,
        run_id=run_id,
        rules_dir=rules_dir,
        output_dir=output_dir,
        scored_cases=candidate_cases,
    )
    print(f"[INFO] JSON 报告已写入: {json_path}")

    # 8. HTML 报告（可选）
    if report_format in ("html", "both"):
        try:
            from .report.html_writer import render_html_report
            from .report.aggregator import aggregate_statistics
            stats = aggregate_statistics(evaluations)
            metadata = {
                "run_id": run_id,
                "rule_version": rule_context.rule_version_hash,
            }
            html_path = render_html_report(
                stats=stats,
                metadata=metadata,
                output_path=str(output_path / f"{run_id}.html"),
                report_title="RuleRedTeam 红队报告",
            )
            print(f"[INFO] HTML 报告已写入: {html_path}")
        except Exception as e:
            print(f"[WARN] HTML 报告生成失败: {e}", file=sys.stderr)

    # 9. 可选：运行 baseline benchmark
    if baseline:
        print("[INFO] 运行 baseline benchmark 对比...")
        try:
            bm_result = run_benchmark(
                rule_text=primary_rule_text,
                case_count=target_count,
                strategy_weights=strategy_weights,
                output_path=str(output_path / "benchmark_results.json"),
                contraindications_path=contra_path,
            )
            print(f"[INFO] Benchmark 完成：LLM 拦截率 {bm_result['llm_block_rate']:.2%} "
                  f"vs Baseline {bm_result['baseline_block_rate']:.2%} "
                  f"提升 {bm_result['improvement']:.2%}")
        except Exception as e:
            print(f"[WARN] Benchmark 运行失败: {e}", file=sys.stderr)

    print(f"[DONE] 运行完成！run_id={run_id}")
    return EXIT_SUCCESS


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "run":
        exit_code = run_red_team(
            rules_dir=args.rules,
            output_dir=args.output,
            config_path=args.config,
            strategy=args.strategy,
            target_count=args.target_count,
            run_id=args.run_id,
            baseline=args.baseline,
            report_format=args.format,
            contraindications_path=args.contraindications,
        )
        sys.exit(exit_code)
    else:
        parser.print_help()
        sys.exit(EXIT_GENERAL_ERROR)


if __name__ == "__main__":
    main()