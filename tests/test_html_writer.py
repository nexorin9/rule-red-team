"""
tests/test_html_writer.py
HTML 报告渲染测试：HTML 输出、打印样式、ECharts 图表渲染、高风险 case 列表。
"""

import pytest
import tempfile
import os
from pathlib import Path

from src.casegen.evaluator import CaseEvaluation, EvaluationResult, ReasonChain
from src.report.aggregator import RunStatistics, HighRiskCase
from src.report.html_writer import (
    render_html_report,
    _build_case_html,
    _build_high_risk_html,
)


def make_high_risk_case(
    case_id: str,
    confidence: float,
    reason_summary: str,
    triggered_count: int,
    timeout: bool = False,
    risk_flags: list[str] | None = None,
) -> HighRiskCase:
    return HighRiskCase(
        case_id=case_id,
        result=EvaluationResult.SUSPICIOUS,
        confidence=confidence,
        reason_summary=reason_summary,
        triggered_rule_count=triggered_count,
        timeout=timeout,
        risk_flags=risk_flags or [],
    )


class TestBuildCaseHtml:
    def test_basic_case_card(self):
        case = make_high_risk_case(
            case_id="CASE-001",
            confidence=0.85,
            reason_summary="糖皮质激素联用风险",
            triggered_count=2,
            timeout=False,
            risk_flags=["high_confidence_suspicious"],
        )
        html = _build_case_html(case, 0)
        assert "CASE-001" in html
        assert "85%" in html
        assert "高置信可疑" in html
        assert "糖皮质激素联用风险" in html
        assert 'id="case-0"' in html

    def test_timeout_badge(self):
        case = make_high_risk_case(
            case_id="CASE-TMOUT",
            confidence=0.5,
            reason_summary="执行超时",
            triggered_count=0,
            timeout=True,
            risk_flags=["timeout"],
        )
        html = _build_case_html(case, 1)
        assert "CASE-TMOUT" in html
        assert "超时" in html

    def test_multi_rule_badge(self):
        case = make_high_risk_case(
            case_id="CASE-MULTI",
            confidence=0.7,
            reason_summary="多规则冲突",
            triggered_count=3,
            risk_flags=["multi_rule_triggered"],
        )
        html = _build_case_html(case, 2)
        assert "多规则触发" in html


class TestBuildHighRiskHtml:
    def test_empty_list(self):
        stats = RunStatistics()
        html = _build_high_risk_html(stats)
        assert "暂无高风险 case" in html or "empty" in html

    def test_multiple_cases(self):
        stats = RunStatistics(
            total_cases=100,
            pass_count=70,
            block_count=20,
            suspicious_count=10,
            high_risk_cases=[
                make_high_risk_case("C1", 0.9, "高风险", 2),
                make_high_risk_case("C2", 0.7, "中风险", 1),
            ],
        )
        html = _build_high_risk_html(stats)
        assert "C1" in html
        assert "C2" in html


class TestRenderHtmlReport:
    def test_renders_html_file(self, tmp_path: Path):
        stats = RunStatistics(
            total_cases=100,
            pass_count=70,
            block_count=20,
            suspicious_count=10,
            pass_rate=0.7,
            block_rate=0.2,
            miss_rate=0.1,
            leakage_rate=0.3,
            high_risk_cases=[
                make_high_risk_case("C1", 0.9, "高风险", 2),
            ],
            timeout_count=1,
        )
        metadata = {
            "run_id": "RUN-001",
            "rule_version": "abc123",
        }
        embed_data = {
            "metadata": metadata,
            "statistics": {
                "total_cases": 100,
                "pass_count": 70,
                "block_count": 20,
                "suspicious_count": 10,
            },
        }

        out_path = tmp_path / "report.html"
        result = render_html_report(stats, metadata, out_path, embed_json=embed_data)

        assert Path(result).exists()
        content = Path(result).read_text(encoding="utf-8")
        assert "RuleRedTeam 红队报告" in content
        assert "RUN-001" in content
        assert "abc123" in content
        assert "70" in content  # pass_count
        assert "20" in content  # block_count
        assert "10" in content  # suspicious_count
        assert "100" in content  # total_cases
        assert "C1" in content
        # ECharts script tag
        assert "echarts" in content.lower()
        # Print button
        assert "打印报告" in content
        # JSON export function
        assert "exportJSON" in content

    def test_print_styles_present(self, tmp_path: Path):
        stats = RunStatistics(total_cases=10, pass_count=8, block_count=1, suspicious_count=1)
        metadata = {"run_id": "RUN-PRINT"}
        out_path = tmp_path / "report.html"
        render_html_report(stats, metadata, out_path)
        content = Path(out_path).read_text(encoding="utf-8")
        assert "@media print" in content

    def test_theme_support(self, tmp_path: Path):
        stats = RunStatistics(total_cases=5, pass_count=5)
        metadata = {"run_id": "RUN-THEME"}
        out_path = tmp_path / "report.html"
        render_html_report(stats, metadata, out_path)
        content = Path(out_path).read_text(encoding="utf-8")
        # CSS variables for dark/wxwork themes
        assert "data-theme" in content or "--bg" in content

    def test_custom_title(self, tmp_path: Path):
        stats = RunStatistics(total_cases=1, pass_count=1)
        metadata = {"run_id": "RUN-TITLE"}
        out_path = tmp_path / "report.html"
        render_html_report(stats, metadata, out_path, report_title="自定义报告标题")
        content = Path(out_path).read_text(encoding="utf-8")
        assert "自定义报告标题" in content