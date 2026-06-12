"""tests/test_cli.py - CLI 参数解析与完整流程测试"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent.parent
CLI_MODULE = ROOT / "src" / "cli.py"


class TestArgParser:
    """测试 CLI 参数解析"""

    def test_run_parser_required_args(self):
        """--rules 和 --output 为必需参数"""
        from src.cli import build_parser

        parser = build_parser()
        # 缺少 --rules 和 --output 应报错
        with pytest.raises(SystemExit):
            parser.parse_args(["run"])

    def test_run_parser_defaults(self):
        """测试 run 子命令默认参数"""
        from src.cli import build_parser

        parser = build_parser()
        args = parser.parse_args([
            "run",
            "--rules", "./rules",
            "--output", "./reports",
        ])
        assert args.rules == "./rules"
        assert args.output == "./reports"
        assert args.strategy == "balanced"
        assert args.target_count == 50
        assert args.format == "both"
        assert args.baseline is False

    def test_run_parser_all_args(self):
        """测试 run 子命令所有参数"""
        from src.cli import build_parser

        parser = build_parser()
        args = parser.parse_args([
            "run",
            "--rules", "/tmp/rules",
            "--output", "/tmp/reports",
            "--config", "/tmp/config.yaml",
            "--strategy", "medication",
            "--target-count", "30",
            "--run-id", "test_run_001",
            "--baseline",
            "--format", "html",
            "--contraindications", "/tmp/contra.json",
        ])
        assert args.rules == "/tmp/rules"
        assert args.output == "/tmp/reports"
        assert args.config == "/tmp/config.yaml"
        assert args.strategy == "medication"
        assert args.target_count == 30
        assert args.run_id == "test_run_001"
        assert args.baseline is True
        assert args.format == "html"
        assert args.contraindications == "/tmp/contra.json"


class TestLoadConfig:
    """测试配置加载"""

    def test_load_config_missing_file(self):
        """配置文件不存在时返回空字典"""
        from src.cli import load_config

        result = load_config("/tmp/nonexistent_config.yaml")
        assert result == {}


class TestExitCodes:
    """测试退出码定义"""

    def test_exit_code_values(self):
        """验证退出码常量值"""
        from src.cli import EXIT_SUCCESS, EXIT_GENERAL_ERROR, EXIT_RULE_PARSE_ERROR

        assert EXIT_SUCCESS == 0
        assert EXIT_GENERAL_ERROR == 1
        assert EXIT_RULE_PARSE_ERROR == 2


class TestRuleParseError:
    """测试规则解析失败时退出码为 2"""

    def test_run_rule_parse_error_exits_with_code_2(self):
        """规则目录不存在时应返回 EXIT_RULE_PARSE_ERROR"""
        from src.cli import EXIT_RULE_PARSE_ERROR, run_red_team

        code = run_red_team(
            rules_dir="/tmp/nonexistent_rules_dir",
            output_dir="/tmp/reports",
            config_path="config.yaml",
            strategy="balanced",
            target_count=10,
            run_id=None,
            baseline=False,
            report_format="json",
            contraindications_path=None,
        )
        assert code == EXIT_RULE_PARSE_ERROR


class TestFullFlowDryRun:
    """测试完整流程 dry-run（不调用 LLM）"""

    def test_full_flow_no_llm(self, tmp_path):
        """不依赖真实 LLM，验证全流程可执行到报告导出"""
        from src.cli import run_red_team

        # 在 tmp_path 创建最小规则文件
        rules_dir = tmp_path / "rules"
        rules_dir.mkdir()
        rule_file = rules_dir / "glucocorticoid.txt"
        rule_file.write_text(
            "TRIGGER: 地塞米松 and 阿司匹林\n"
            "ACTION: block\n"
            "SEVERITY: high\n"
            "DESCRIPTION: 糖皮质激素联用解热镇痛药风险\n"
            "---\n",
            encoding="utf-8",
        )

        output_dir = tmp_path / "reports"
        output_dir.mkdir()

        # 创建最小 config.yaml
        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  model: gpt-4o\n", encoding="utf-8")

        code = run_red_team(
            rules_dir=str(rules_dir),
            output_dir=str(output_dir),
            config_path=str(config_file),
            strategy="balanced",
            target_count=5,
            run_id="test_dry_run_001",
            baseline=False,
            report_format="json",
            contraindications_path=None,
        )

        # 规则解析应成功（EXIT_SUCCESS=0）
        # 即使 LLM 部分失败，流程应能走到报告导出
        assert code == 0

        # 验证 JSON 报告已写入
        report_path = output_dir / "test_dry_run_001" / "test_dry_run_001.json"
        assert report_path.exists(), f"报告文件未生成: {report_path}"

        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)

        assert "metadata" in report
        assert "statistics" in report
        assert report["metadata"]["run_id"] == "test_dry_run_001"