"""规则解析器：支持 .txt/.yaml/.sql 三格式规则解析."""

from __future__ import annotations

import json
import re
import sqlite3
import textwrap
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class RuleFormat(Enum):
    TXT = "txt"
    YAML = "yaml"
    SQL = "sql"
    UNKNOWN = "unknown"


@dataclass
class ParsedField:
    name: str
    value: Any


@dataclass
class ParsedRule:
    trigger_condition: str | None = None
    action: str | None = None
    severity: str | None = None
    description: str | None = None
    raw_text: str = ""
    source_file: str = ""
    format: RuleFormat = RuleFormat.UNKNOWN
    parsed_fields: list[ParsedField] = field(default_factory=list)


@dataclass
class ParseResult:
    rules: list[ParsedRule]
    errors: list[dict[str, Any]]
    total_parsed: int = 0
    total_errors: int = 0

    def add_error(self, message: str, source_file: str = "", line: int | None = None):
        err: dict[str, Any] = {"message": message, "source_file": source_file}
        if line is not None:
            err["line"] = line
        self.errors.append(err)
        self.total_errors += 1


def detect_format(file_path: str | Path) -> RuleFormat:
    """根据文件扩展名检测格式."""
    p = str(file_path).lower()
    if p.endswith(".yaml") or p.endswith(".yml"):
        return RuleFormat.YAML
    if p.endswith(".sql"):
        return RuleFormat.SQL
    if p.endswith(".txt"):
        return RuleFormat.TXT
    return RuleFormat.UNKNOWN


def parse_txt(content: str, source_file: str = "") -> tuple[list[ParsedRule], list[dict[str, Any]]]:
    """解析纯文本格式规则文件."""
    rules: list[ParsedRule] = []
    errors: list[dict[str, Any]] = []

    # 简单行式格式：
    # TRIGGER: <condition>
    # ACTION: <action>
    # SEVERITY: <level>
    # DESCRIPTION: <text>
    # ---
    current_rule: dict[str, str] = {}
    for lineno, line in enumerate(content.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("---"):
            if current_rule:
                rules.append(_build_parsed_rule(current_rule, content, source_file, RuleFormat.TXT))
                current_rule = {}
            continue
        for prefix, field_name in [
            ("TRIGGER:", "trigger_condition"),
            ("ACTION:", "action"),
            ("SEVERITY:", "severity"),
            ("DESCRIPTION:", "description"),
        ]:
            if line.startswith(prefix):
                value = line[len(prefix) :].strip()
                current_rule[field_name] = value
                break
        else:
            # 自由文本行，合并到 description
            if "description" in current_rule:
                current_rule["description"] += "\n" + line
            elif current_rule:
                current_rule["description"] = line

    if current_rule:
        rules.append(_build_parsed_rule(current_rule, content, source_file, RuleFormat.TXT))

    return rules, errors


def parse_yaml(content: str, source_file: str = "") -> tuple[list[ParsedRule], list[dict[str, Any]]]:
    """解析 YAML 格式规则文件."""
    rules: list[ParsedRule] = []
    errors: list[dict[str, Any]] = []

    try:
        import yaml

        data = yaml.safe_load(content)
    except Exception as e:
        errors.append({"message": f"YAML 解析失败: {e}", "source_file": source_file})
        return [], errors

    if data is None:
        return [], []

    entries = data if isinstance(data, list) else [data]
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(
                {
                    "message": f"第 {idx+1} 条规则格式无效（非 dict）",
                    "source_file": source_file,
                    "line": idx + 1,
                }
            )
            continue
        rules.append(
            ParsedRule(
                trigger_condition=str(entry.get("trigger_condition") or entry.get("trigger") or ""),
                action=str(entry.get("action") or entry.get("result") or ""),
                severity=str(entry.get("severity") or entry.get("level") or ""),
                description=str(entry.get("description") or entry.get("desc") or ""),
                raw_text=yaml.safe_dump(entry),
                source_file=source_file,
                format=RuleFormat.YAML,
                parsed_fields=[
                    ParsedField(name=k, value=v) for k, v in entry.items()
                ],
            )
        )

    return rules, errors


def parse_sql(content: str, source_file: str = "") -> tuple[list[ParsedRule], list[dict[str, Any]]]:
    """解析 SQL WHERE 子句格式规则文件."""
    rules: list[ParsedRule] = []
    errors: list[dict[str, Any]] = []

    # 提取每条 SELECT ... WHERE ... 规则的条件
    # 格式: SELECT <action> FROM <table> WHERE <condition>
    pattern = re.compile(
        r"SELECT\s+(?P<action>.+?)\s+FROM\s+\w+\s+WHERE\s+(?P<condition>.+?)(?:GROUP\s+BY|HAVING|ORDER\s+BY|;|$)",
        re.IGNORECASE | re.DOTALL,
    )
    for lineno, line in enumerate(content.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        match = pattern.search(line)
        if match:
            condition = match.group("condition").strip()
            action = match.group("action").strip()
            rules.append(
                ParsedRule(
                    trigger_condition=condition,
                    action=action,
                    severity="",
                    description="",
                    raw_text=line,
                    source_file=source_file,
                    format=RuleFormat.SQL,
                    parsed_fields=[
                        ParsedField(name="trigger_condition", value=condition),
                        ParsedField(name="action", value=action),
                    ],
                )
            )
        elif "WHERE" in line.upper():
            # 裸 WHERE，没有 SELECT ... 格式
            errors.append(
                {
                    "message": f"第 {lineno} 行无法解析为标准 SQL 规则格式: {line[:60]}",
                    "source_file": source_file,
                    "line": lineno,
                }
            )

    return rules, errors


def _build_parsed_rule(
    fields: dict[str, str], raw_text: str, source_file: str, fmt: RuleFormat
) -> ParsedRule:
    """从字段字典构建 ParsedRule."""
    return ParsedRule(
        trigger_condition=fields.get("trigger_condition"),
        action=fields.get("action"),
        severity=fields.get("severity"),
        description=fields.get("description", ""),
        raw_text=raw_text,
        source_file=source_file,
        format=fmt,
        parsed_fields=[ParsedField(name=k, value=v) for k, v in fields.items()],
    )


def parse_rule_file(file_path: str | Path) -> ParseResult:
    """解析规则文件，自动检测格式."""
    path = Path(file_path)
    result = ParseResult(rules=[], errors=[])

    if not path.exists():
        result.add_error(f"文件不存在: {file_path}", str(file_path))
        return result

    fmt = detect_format(path)
    if fmt == RuleFormat.UNKNOWN:
        result.add_error(f"无法识别的文件格式: {file_path}", str(file_path))
        return result

    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        result.add_error(f"文件读取失败: {e}", str(file_path))
        return result

    if fmt == RuleFormat.TXT:
        rules, errs = parse_txt(content, str(path))
    elif fmt == RuleFormat.YAML:
        rules, errs = parse_yaml(content, str(path))
    elif fmt == RuleFormat.SQL:
        rules, errs = parse_sql(content, str(path))
    else:
        result.add_error("不支持的格式", str(path))
        return result

    result.rules.extend(rules)
    result.errors.extend(errs)
    result.total_parsed = len(rules)
    result.total_errors = len(errs)

    return result


def parse_rules_from_directory(dir_path: str | Path) -> ParseResult:
    """解析目录下的所有规则文件."""
    path = Path(dir_path)
    result = ParseResult(rules=[], errors=[])

    if not path.is_dir():
        result.add_error(f"目录不存在: {dir_path}", str(dir_path))
        return result

    for file_path in sorted(path.iterdir()):
        if file_path.suffix.lower() in (".txt", ".yaml", ".yml", ".sql"):
            file_result = parse_rule_file(file_path)
            result.rules.extend(file_result.rules)
            result.errors.extend(file_result.errors)

    result.total_parsed = len(result.rules)
    result.total_errors = len(result.errors)
    return result