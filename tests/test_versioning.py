"""
tests/test_versioning.py
"""

import json
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from casegen.versioning import (
    diff_snapshots,
    hash_bytes,
    hash_file,
    hash_string,
    load_snapshot,
    snapshot_rules,
    write_snapshot,
)


class TestHashFunctions:
    def test_hash_string_deterministic(self):
        h1 = hash_string("test")
        h2 = hash_string("test")
        assert h1 == h2

    def test_hash_string_differs(self):
        assert hash_string("a") != hash_string("b")

    def test_hash_bytes(self):
        h = hash_bytes(b"hello")
        assert len(h) == 64


class TestSnapshotRules:
    def test_snapshot_empty_dir(self, tmp_path):
        run_id = "run_001"
        snap = snapshot_rules(tmp_path, run_id)
        assert snap["run_id"] == run_id
        assert snap["overall_hash"]  # empty dir still has a hash
        assert snap["files"] == {}

    def test_snapshot_single_file(self, tmp_path):
        (tmp_path / "rule1.txt").write_text("trigger: foo\naction: bar\n")
        run_id = "run_002"
        snap = snapshot_rules(tmp_path, run_id)
        assert "rule1.txt" in snap["files"]
        assert len(snap["files"]["rule1.txt"]["hash"]) == 64

    def test_snapshot_multiple_files(self, tmp_path):
        (tmp_path / "a.txt").write_text("aaa")
        (tmp_path / "b.yaml").write_text("b: 1")
        snap = snapshot_rules(tmp_path, "run_003")
        assert "a.txt" in snap["files"]
        assert "b.yaml" in snap["files"]
        # overall_hash must combine all
        assert len(snap["overall_hash"]) == 64

    def test_snapshot_ignores_hidden_files(self, tmp_path):
        (tmp_path / ".hidden").write_text("secret")
        (tmp_path / "visible.txt").write_text("ok")
        snap = snapshot_rules(tmp_path, "run_004")
        assert ".hidden" not in snap["files"]
        assert "visible.txt" in snap["files"]


class TestWriteAndLoadSnapshot:
    def test_write_then_load(self, tmp_path):
        snap = {
            "run_id": "run_005",
            "snapshot_time": "2026-01-01T00:00:00+00:00",
            "files": {},
            "overall_hash": hash_string(""),
        }
        out_path = write_snapshot(snap, tmp_path)
        assert out_path.exists()
        loaded = load_snapshot(out_path)
        assert loaded["run_id"] == "run_005"


class TestDiffSnapshots:
    def test_no_changes(self):
        snap = {
            "run_id": "run_a",
            "files": {"a.txt": {"hash": "h1", "size": 1, "mtime": 1.0}},
            "overall_hash": "oh1",
        }
        diff = diff_snapshots(snap, snap)
        assert diff["added_files"] == []
        assert diff["removed_files"] == []
        assert diff["changed_files"] == []
        assert diff["overall_hash_changed"] is False

    def test_added_file(self):
        old = {"run_id": "r1", "files": {}, "overall_hash": "oh0"}
        new = {
            "run_id": "r2",
            "files": {"new.txt": {"hash": "hnew", "size": 1, "mtime": 1.0}},
            "overall_hash": "oh1",
        }
        diff = diff_snapshots(old, new)
        assert diff["added_files"] == ["new.txt"]
        assert diff["removed_files"] == []
        assert diff["overall_hash_changed"] is True

    def test_removed_file(self):
        old = {
            "run_id": "r1",
            "files": {"gone.txt": {"hash": "hg", "size": 1, "mtime": 1.0}},
            "overall_hash": "oh0",
        }
        new = {"run_id": "r2", "files": {}, "overall_hash": "oh1"}
        diff = diff_snapshots(old, new)
        assert diff["removed_files"] == ["gone.txt"]

    def test_changed_file(self):
        old = {
            "run_id": "r1",
            "files": {"a.txt": {"hash": "h1", "size": 1, "mtime": 1.0}},
            "overall_hash": "oh0",
        }
        new = {
            "run_id": "r2",
            "files": {"a.txt": {"hash": "h2", "size": 2, "mtime": 2.0}},
            "overall_hash": "oh1",
        }
        diff = diff_snapshots(old, new)
        assert diff["changed_files"] == ["a.txt"]
        assert diff["overall_hash_changed"] is True