"""
casegen/cache.py - 对抗 case 缓存与去重模块

基于 case 语义指纹（用药组合+体征组合的归一化表示）去重，
避免重复生成相同 case。
"""

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Optional


class CaseCache:
    """对抗 case 缓存与去重管理器"""

    def __init__(self, db_path: str = "rule-red-team/case_cache.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """初始化 SQLite 缓存数据库"""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS case_cache (
                fingerprint TEXT PRIMARY KEY,
                case_data TEXT NOT NULL,
                rule_version TEXT,
                created_at TEXT NOT NULL,
                hit_count INTEGER DEFAULT 0
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_rule_version ON case_cache(rule_version)
        """)
        conn.commit()
        conn.close()

    def _generate_fingerprint(self, case: dict) -> str:
        """
        生成 case 语义指纹
        归一化表示：药品编码集合 + 体征值区间
        """
        # 提取药品编码（归一化排序）
        medications = case.get("medications", [])
        med_codes = sorted(set(m.get("code", m.get("name", "")) for m in medications))

        # 提取体征值区间（归一化）
        vitals = case.get("vitals", {})
        vitals_key = []
        for key in sorted(vitals.keys()):
            val = vitals[key]
            if isinstance(val, (int, float)):
                # 归一化为区间段（危急值边界）
                vitals_key.append(f"{key}:{val}")
            else:
                vitals_key.append(f"{key}:{val}")

        # 提取诊断
        diagnoses = case.get("diagnoses", [])
        diag_codes = sorted(set(d.get("code", d.get("name", "")) for d in diagnoses))

        # 组合指纹
        fingerprint_data = {
            "med_codes": med_codes,
            "vitals": vitals_key,
            "diag_codes": diag_codes,
        }
        fingerprint_str = json.dumps(fingerprint_data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(fingerprint_str.encode("utf-8")).hexdigest()

    def _case_to_json(self, case: dict) -> str:
        """序列化 case 为 JSON 字符串"""
        return json.dumps(case, sort_keys=True, ensure_ascii=False)

    def add(self, case: dict, rule_version: Optional[str] = None) -> bool:
        """
        添加 case 到缓存

        Returns:
            True 表示新添加（未命中），False 表示已存在（命中）
        """
        fingerprint = self._generate_fingerprint(case)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # 检查是否已存在
        cursor.execute(
            "SELECT hit_count FROM case_cache WHERE fingerprint = ?",
            (fingerprint,)
        )
        row = cursor.fetchone()

        if row is not None:
            # 已存在，增加命中计数
            cursor.execute(
                "UPDATE case_cache SET hit_count = hit_count + 1 WHERE fingerprint = ?",
                (fingerprint,)
            )
            conn.commit()
            conn.close()
            return False

        # 新增记录
        from datetime import datetime
        case_data = self._case_to_json(case)
        cursor.execute(
            """
            INSERT INTO case_cache (fingerprint, case_data, rule_version, created_at, hit_count)
            VALUES (?, ?, ?, ?, 0)
            """,
            (fingerprint, case_data, rule_version, datetime.utcnow().isoformat())
        )
        conn.commit()
        conn.close()
        return True

    def is_duplicate(self, case: dict) -> bool:
        """检查 case 是否已存在于缓存"""
        fingerprint = self._generate_fingerprint(case)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM case_cache WHERE fingerprint = ?",
            (fingerprint,)
        )
        exists = cursor.fetchone() is not None
        conn.close()
        return exists

    def get_by_fingerprint(self, fingerprint: str) -> Optional[dict]:
        """通过指纹查询 case"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT case_data FROM case_cache WHERE fingerprint = ?",
            (fingerprint,)
        )
        row = cursor.fetchone()
        conn.close()
        if row:
            return json.loads(row[0])
        return None

    def get_all_fingerprints(self) -> list[str]:
        """获取所有缓存的指纹"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT fingerprint FROM case_cache")
        rows = cursor.fetchall()
        conn.close()
        return [r[0] for r in rows]

    def get_stats(self) -> dict:
        """获取缓存统计信息"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*), SUM(hit_count) FROM case_cache")
        row = cursor.fetchone()
        conn.close()
        return {
            "total_cases": row[0] or 0,
            "total_hits": row[1] or 0,
        }

    def clear(self):
        """清空缓存"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM case_cache")
        conn.commit()
        conn.close()