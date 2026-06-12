"""
casegen/versioning.py
规则版本快照与哈希，每次运行记录规则内容哈希，支持历史版本回溯对比。
"""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def hash_file(path: str | Path) -> str:
    """计算文件的 SHA256 哈希。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_bytes(data: bytes) -> str:
    """计算字节内容的 SHA256 哈希。"""
    return hashlib.sha256(data).hexdigest()


def hash_string(data: str) -> str:
    """计算字符串的 SHA256 哈希。"""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def snapshot_rules(rules_dir: str | Path, run_id: str) -> dict[str, Any]:
    """
    对 rules_dir 下的所有规则文件生成快照。

    返回结构:
    {
        "run_id": str,
        "snapshot_time": ISO8601,
        "files": {rel_path: {"hash": str, "size": int, "mtime": float}} ,
        "overall_hash": str
    }
    """
    rules_dir = Path(rules_dir)
    files_meta: dict[str, dict[str, Any]] = {}
    all_hashes: list[str] = []

    for abs_path in sorted(rules_dir.rglob("*")):
        if abs_path.is_file() and not abs_path.name.startswith("."):
            rel = abs_path.relative_to(rules_dir)
            file_hash = hash_file(abs_path)
            stat = abs_path.stat()
            files_meta[str(rel)] = {
                "hash": file_hash,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
            }
            all_hashes.append(file_hash)

    combined = "|".join(all_hashes).encode("utf-8")
    overall_hash = hashlib.sha256(combined).hexdigest()

    snapshot = {
        "run_id": run_id,
        "snapshot_time": datetime.now(timezone.utc).isoformat(),
        "rules_dir": str(rules_dir),
        "files": files_meta,
        "overall_hash": overall_hash,
    }
    return snapshot


def write_snapshot(snapshot: dict[str, Any], output_dir: str | Path) -> Path:
    """
    将快照写入 reports/<run_id>/rule_version.json。
    """
    output_dir = Path(output_dir)
    run_id = snapshot["run_id"]
    target_dir = output_dir / run_id
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "rule_version.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
    return out_path


def load_snapshot(path: str | Path) -> dict[str, Any]:
    """从 rule_version.json 加载快照。"""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def diff_snapshots(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """
    对比两个快照，返回变更摘要。

    返回结构:
    {
        "old_run_id": str,
        "new_run_id": str,
        "changed_files": [rel_path, ...],
        "added_files": [rel_path, ...],
        "removed_files": [rel_path, ...],
        "overall_hash_changed": bool,
    }
    """
    old_files = set(old.get("files", {}).keys())
    new_files = set(new.get("files", {}).keys())

    added = sorted(new_files - old_files)
    removed = sorted(old_files - new_files)
    common = sorted(old_files & new_files)

    changed = []
    for rel_path in common:
        old_meta = old["files"][rel_path]
        new_meta = new["files"][rel_path]
        if old_meta["hash"] != new_meta["hash"]:
            changed.append(rel_path)

    result = {
        "old_run_id": old.get("run_id", ""),
        "new_run_id": new.get("run_id", ""),
        "added_files": added,
        "removed_files": removed,
        "changed_files": changed,
        "overall_hash_changed": old.get("overall_hash") != new.get("overall_hash"),
    }
    return result