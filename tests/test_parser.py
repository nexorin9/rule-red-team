"""casegen/parser.py 测试：多格式解析、字段提取、错误收集."""

import tempfile
import textwrap
from pathlib import Path

import pytest

from src.casegen.parser import (
    ParseResult,
    RuleFormat,
    _build_parsed_rule,
    detect_format,
    parse_rule_file,
    parse_rules_from_directory,
    parse_sql,
    parse_txt,
    parse_yaml,
)


class TestDetectFormat:
    def test_yaml(self):
        assert detect_format("rules/main.yaml") == RuleFormat.YAML
        assert detect_format("rules/main.yml") == RuleFormat.YAML

    def test_sql(self):
        assert detect_format("rules/main.sql") == RuleFormat.SQL

    def test_txt(self):
        assert detect_format("rules/main.txt") == RuleFormat.TXT

    def test_unknown(self):
        assert detect_format("rules/main.json") == RuleFormat.UNKNOWN


class TestParseTxt:
    def test_basic_rule(self):
        content = textwrap.dedent(
            """
            TRIGGER: age > 70 AND medications CONTAINS 'aspirin'
            ACTION: WARN
            SEVERITY: medium
            DESCRIPTION: 老年患者联用阿司匹林需警惕
            ---
            TRIGGER: medications CONTAINS 'glucocorticoid'
            ACTION: BLOCK
            SEVERITY: high
            DESCRIPTION: 糖皮质激素联用规则
            """
        )
        rules, errors = parse_txt(content, "test.txt")
        assert len(rules) == 2
        assert errors == []
        assert rules[0].trigger_condition == "age > 70 AND medications CONTAINS 'aspirin'"
        assert rules[0].action == "WARN"
        assert rules[0].severity == "medium"
        assert rules[0].format == RuleFormat.TXT

    def test_multiline_description(self):
        content = "TRIGGER: condition\nDESCRIPTION: Line one\nLine two"
        rules, _ = parse_txt(content)
        assert rules[0].description == "Line one\nLine two"

    def test_comment_lines_skipped(self):
        content = "# 这是注释\nTRIGGER: cond\nACTION: BLOCK\n---"
        rules, errors = parse_txt(content)
        assert len(rules) == 1
        assert errors == []


class TestParseYaml:
    def test_yaml_list(self):
        content = textwrap.dedent(
            """
            - trigger_condition: "glucocorticoid_usage > 0"
              action: "BLOCK"
              severity: "high"
              description: "糖皮质激素联用规则"
            - trigger_condition: "aspirin_usage > 0"
              action: "WARN"
              severity: "medium"
            """
        )
        rules, errors = parse_yaml(content)
        assert len(rules) == 2
        assert errors == []
        assert rules[0].trigger_condition == "glucocorticoid_usage > 0"
        assert rules[0].action == "BLOCK"
        assert rules[0].severity == "high"
        assert rules[1].trigger_condition == "aspirin_usage > 0"
        assert rules[1].format == RuleFormat.YAML

    def test_yaml_invalid_entry(self):
        content = "- just a string\n- [not, a, dict]"
        rules, errors = parse_yaml(content)
        assert len(errors) == 2
        assert len(rules) == 0


class TestParseSql:
    def test_basic_where(self):
        content = "SELECT 'BLOCK' AS action FROM drug_rules WHERE glucocorticoid_usage > 0;"
        rules, errors = parse_sql(content)
        assert len(rules) == 1
        assert errors == []
        assert "glucocorticoid_usage > 0" in rules[0].trigger_condition
        assert "BLOCK" in rules[0].action

    def test_sql_comment_skipped(self):
        content = "-- 这是注释\nSELECT 'WARN' FROM rules WHERE age > 70;"
        rules, errors = parse_sql(content)
        assert len(rules) == 1

    def test_bare_where_error(self):
        content = "WHERE condition = value"
        _, errors = parse_sql(content)
        assert len(errors) == 1


class TestParseRuleFile:
    def test_file_not_found(self):
        result = parse_rule_file("/not/exist/file.yaml")
        assert result.total_errors == 1
        assert len(result.rules) == 0

    def test_sql_file(self, tmp_path: Path):
        f = tmp_path / "test.sql"
        f.write_text("SELECT 'BLOCK' FROM rules WHERE dosage > 100;", encoding="utf-8")
        result = parse_rule_file(f)
        assert result.total_parsed == 1
        assert result.total_errors == 0

    def test_txt_file(self, tmp_path: Path):
        f = tmp_path / "test.txt"
        f.write_text("TRIGGER: cond\nACTION: WARN\n---", encoding="utf-8")
        result = parse_rule_file(f)
        assert result.total_parsed == 1
        assert result.total_errors == 0
        assert result.rules[0].format == RuleFormat.TXT


class TestParseRulesFromDirectory:
    def test_directory_not_found(self):
        result = parse_rules_from_directory("/not/a/dir")
        assert result.total_errors == 1

    def test_multi_file(self, tmp_path: Path):
        rules_dir = tmp_path / "rules"
        rules_dir.mkdir()
        (rules_dir / "a.yaml").write_text(
            "- trigger_condition: 'c1'\n  action: 'WARN'\n  severity: 'low'\n",
            encoding="utf-8",
        )
        (rules_dir / "b.sql").write_text(
            "SELECT 'BLOCK' FROM rules WHERE c2 > 0;", encoding="utf-8"
        )
        result = parse_rules_from_directory(rules_dir)
        assert result.total_parsed == 2
        assert result.total_errors == 0
        formats = {r.format for r in result.rules}
        assert RuleFormat.YAML in formats
        assert RuleFormat.SQL in formats


class TestBuildParsedRule:
    def test_fields(self):
        fields = {
            "trigger_condition": "cond",
            "action": "WARN",
            "severity": "high",
            "description": "desc",
        }
        rule = _build_parsed_rule(fields, "raw", "f.txt", RuleFormat.TXT)
        assert rule.trigger_condition == "cond"
        assert rule.action == "WARN"
        assert rule.severity == "high"
        assert rule.description == "desc"
        assert len(rule.parsed_fields) == 4


class TestParseResult:
    def test_add_error(self):
        result = ParseResult(rules=[], errors=[])
        result.add_error("test error", "f.txt", line=5)
        assert result.total_errors == 1
        assert result.errors[0]["message"] == "test error"
        assert result.errors[0]["line"] == 5
        assert result.errors[0]["source_file"] == "f.txt"