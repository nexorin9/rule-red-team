"""
tests/test_json_exporter.py
JSON 结构化导出测试：JSON 结构验证、索引更新、时间戳格式。
"""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.report.aggregator import RunStatistics, HighRiskCase, aggregate_statistics
from src.report.json_exporter import (
    build_report_metadata,
    build_statistics_node,
    build_suspicious_chain,
    export_json,
    update_report_index,
    REPORT_JSON_VERSION,
)
from src.casegen.evaluator import CaseEvaluation, EvaluationResult


class TestBuildReportMetadata:
    def test_metadata_contains_required_fields(self):
        meta = build_report_metadata(
            run_id="test-run-001",
            rules_dir="/rules",
            output_dir="/reports",
        )
        assert meta["report_version"] == REPORT_JSON_VERSION
        assert meta["run_id"] == "test-run-001"
        assert "generated_at" in meta
        assert "rule_version" in meta
        assert "rule_version_hash" in meta

    def test_generated_at_is_iso8601(self):
        meta = build_report_metadata(
            run_id="test-run-002",
            rules_dir="/rules",
            output_dir="/reports",
        )
        # 验证可以解析为 datetime
        dt = datetime.fromisoformat(meta["generated_at"].replace("Z", "+00:00"))
        assert dt.tzinfo is not None

    def test_include_version_false_skips_version(self):
        meta = build_report_metadata(
            run_id="test-run-003",
            rules_dir="/rules",
            output_dir="/reports",
            include_version=False,
        )
        assert "rule_version" not in meta
        assert "rule_version_hash" not in meta


class TestBuildStatisticsNode:
    def test_statistics_node_basic_fields(self):
        stats = RunStatistics(
            total_cases=100,
            pass_count=60,
            block_count=20,
            suspicious_count=20,
            pass_rate=0.6,
            block_rate=0.2,
            miss_rate=0.2,
            leakage_rate=0.4,
        )
        node = build_statistics_node(stats)
        assert node["total_cases"] == 100
        assert node["pass_count"] == 60
        assert node["block_count"] == 20
        assert node["suspicious_count"] == 20
        assert node["pass_rate"] == 0.6
        assert node["block_rate"] == 0.2
        assert node["miss_rate"] == 0.2
        assert node["leakage_rate"] == 0.4
        assert node["high_risk_count"] == 0

    def test_statistics_node_high_risk_cases(self):
        high_risk = HighRiskCase(
            case_id="case-001",
            result=EvaluationResult.SUSPICIOUS,
            confidence=0.85,
            reason_summary="规则A(拦截)",
            triggered_rule_count=1,
            timeout=False,
            risk_flags=["high_confidence_suspicious"],
        )
        stats = RunStatistics(
            total_cases=10,
            pass_count=5,
            block_count=2,
            suspicious_count=3,
            high_risk_cases=[high_risk],
        )
        node = build_statistics_node(stats)
        assert node["high_risk_count"] == 1
        hr = node["high_risk_cases"][0]
        assert hr["case_id"] == "case-001"
        assert hr["confidence"] == 0.85
        assert "high_confidence_suspicious" in hr["risk_flags"]


class TestBuildSuspiciousChain:
    def test_empty_evaluations_returns_empty(self):
        chains = build_suspicious_chain([])
        assert chains == []

    def test_suspicious_case_has_chain(self):
        # 构造一个 suspicious CaseEvaluation
        class MockRuleTrigger:
            rule_name = "糖皮质激素联用规则"
            action = "拦截"
            condition = "阿司匹林+地塞米松联用"
            severity = "高"

        ev = CaseEvaluation(
            case_id="case-042",
            result=EvaluationResult.SUSPICIOUS,
            confidence=0.75,
            reason_chain=[MockRuleTrigger()],
            timeout=False,
        )
        chains = build_suspicious_chain([ev])
        assert len(chains) == 1
        assert chains[0]["case_id"] == "case-042"
        assert chains[0]["rule_count"] == 1
        assert chains[0]["rule_triggers"][0]["rule_name"] == "糖皮质激素联用规则"

    def test_pass_case_not_in_chain(self):
        ev = CaseEvaluation(
            case_id="case-001",
            result=EvaluationResult.PASS,
            confidence=0.1,
            reason_chain=[],
            timeout=False,
        )
        chains = build_suspicious_chain([ev])
        assert len(chains) == 0


class TestExportJson:
    def test_export_json_creates_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "reports"
            rules_dir = Path(tmpdir) / "rules"
            rules_dir.mkdir()
            # 写入一个空规则文件
            (rules_dir / "glucocorticoid.txt").write_text("糖皮质激素联用规则")

            ev = CaseEvaluation(
                case_id="case-001",
                result=EvaluationResult.SUSPICIOUS,
                confidence=0.8,
                reason_chain=[],
                timeout=False,
            )

            out_path = export_json(
                evaluations=[ev],
                run_id="run-001",
                rules_dir=rules_dir,
                output_dir=output_dir,
            )

            assert out_path.exists()
            with open(out_path, encoding="utf-8") as f:
                report = json.load(f)

            assert report["metadata"]["run_id"] == "run-001"
            assert report["metadata"]["report_version"] == REPORT_JSON_VERSION
            assert "generated_at" in report["metadata"]
            assert "rule_version_hash" in report["metadata"]
            assert "statistics" in report
            assert report["statistics"]["total_cases"] == 1
            assert report["statistics"]["suspicious_count"] == 1

    def test_export_json_suspicious_chain_present(self):
        class MockTrigger:
            rule_name = "联用禁忌规则"
            action = "拦截"
            condition = "x+y"
            severity = "高"

        ev = CaseEvaluation(
            case_id="case-007",
            result=EvaluationResult.SUSPICIOUS,
            confidence=0.9,
            reason_chain=[MockTrigger()],
            timeout=False,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "reports"
            rules_dir = Path(tmpdir) / "rules"
            rules_dir.mkdir()
            (rules_dir / "rule.txt").write_text("test")

            out_path = export_json(
                evaluations=[ev],
                run_id="run-002",
                rules_dir=rules_dir,
                output_dir=output_dir,
            )

            with open(out_path, encoding="utf-8") as f:
                report = json.load(f)

            assert "suspicious_chains" in report
            assert len(report["suspicious_chains"]) == 1
            assert report["suspicious_chains"][0]["case_id"] == "case-007"


class TestUpdateReportIndex:
    def test_index_created_if_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            metadata = {
                "run_id": "run-003",
                "generated_at": "2024-01-01T00:00:00Z",
                "rule_version_hash": "abc123",
            }

            update_report_index(output_dir, "run-003", metadata)

            index_path = output_dir / "index.json"
            assert index_path.exists()
            with open(index_path, encoding="utf-8") as f:
                index = json.load(f)
            assert len(index["runs"]) == 1
            assert index["runs"][0]["run_id"] == "run-003"

    def test_index_appends_new_run(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            # 先写入一条
            update_report_index(
                output_dir,
                "run-old",
                {"run_id": "run-old", "generated_at": "2023-01-01T00:00:00Z", "rule_version_hash": "old"},
            )
            # 再追加一条
            update_report_index(
                output_dir,
                "run-new",
                {"run_id": "run-new", "generated_at": "2024-01-01T00:00:00Z", "rule_version_hash": "new"},
            )

            index_path = output_dir / "index.json"
            with open(index_path, encoding="utf-8") as f:
                index = json.load(f)
            assert len(index["runs"]) == 2
            # 最新的应该在前面（降序）
            assert index["runs"][0]["run_id"] == "run-new"

    def test_index_invalid_json_handled_gracefully(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            index_path = output_dir / "index.json"
            index_path.write_text("not json{")

            update_report_index(
                output_dir,
                "run-005",
                {"run_id": "run-005", "generated_at": "2024-01-01T00:00:00Z", "rule_version_hash": "x"},
            )

            index_path = output_dir / "index.json"
            with open(index_path, encoding="utf-8") as f:
                index = json.load(f)
            assert len(index["runs"]) == 1
            assert index["runs"][0]["run_id"] == "run-005"