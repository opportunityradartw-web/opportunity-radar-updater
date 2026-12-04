from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review_snapshot_counts as diagnostic
from test_publication_guard import sample


class CountDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.counts = {"6574": 10, "7260": 10, "7261": 10}
        self.old = sample(self.counts, age=2)

    def candidate(self, counts=None, *, title=None, change_hash=True):
        obj = json.loads(sample(counts or self.counts))
        if change_hash:
            obj["observations"]["6574"]["sha256"] = "b" * 64
        if title is not None:
            obj["rows"][0]["title"] = title
        return json.dumps(obj).encode()

    def test_single_drop_with_equal_total(self):
        report = diagnostic.compare(self.candidate({"6574": 9, "7260": 11, "7261": 10}), self.old)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertEqual(report["sources"]["6574"]["removed_exact_rows"], 1)
        self.assertEqual(report["sources"]["7260"]["added_exact_rows"], 1)
        self.assertTrue(report["sources"]["6574"]["review_required"])

    def test_unchanged_sources(self):
        report = diagnostic.compare(self.candidate(change_hash=False), self.old)
        self.assertEqual(report["status"], "NO_COUNT_DROP_OBSERVED")
        self.assertTrue(report["sources"]["6574"]["same_source_hash"])
        self.assertFalse(report["sources"]["6574"]["same_hash_projection_changed"])

    def test_changed_projection_same_hash_and_count(self):
        report = diagnostic.compare(self.candidate(title="not-for-log", change_hash=False), self.old)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertTrue(report["sources"]["6574"]["same_hash_projection_changed"])
        self.assertNotIn("not-for-log", json.dumps(report))

    def test_changed_hash_and_equal_count(self):
        report = diagnostic.compare(self.candidate(title="not-for-log"), self.old)
        self.assertEqual(report["status"], "NO_COUNT_DROP_OBSERVED")
        self.assertEqual(report["sources"]["6574"]["removed_exact_rows"], 1)
        self.assertEqual(report["sources"]["6574"]["added_exact_rows"], 1)
        self.assertNotIn("not-for-log", json.dumps(report))

    def test_time_order(self):
        report = diagnostic.compare(self.old, self.candidate())
        self.assertFalse(report["time_order_valid"])
        self.assertEqual(report["status"], "REVIEW_REQUIRED")

    def test_missing_source_rejected(self):
        with self.assertRaises(ValueError):
            diagnostic.compare(self.candidate({"6574": 0, "7260": 10, "7261": 10}), self.old)

    def test_duplicate_rows_counted(self):
        obj = json.loads(self.candidate())
        obj["rows"].append(obj["rows"][0].copy())
        report = diagnostic.compare(json.dumps(obj).encode(), self.old)
        self.assertEqual(report["sources"]["6574"]["added_exact_rows"], 1)

    def test_local_cli_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, baseline = Path(tmp) / "new.json", Path(tmp) / "old.json"
            candidate.write_bytes(self.candidate())
            baseline.write_bytes(self.old)
            out = StringIO()
            with patch("sys.argv", ["review", str(candidate), "--baseline", str(baseline)]), \
                 patch.object(diagnostic, "read_public_baseline") as reader, redirect_stdout(out):
                self.assertEqual(diagnostic.main(), 0)
            reader.assert_not_called()
            self.assertTrue(json.loads(out.getvalue())["diagnostic_only"])

    def test_unavailable_baseline_fails_without_raw_error(self):
        out = StringIO()
        with patch("sys.argv", ["review", "candidate.json"]), \
             patch.object(diagnostic, "read_public_baseline", side_effect=OSError("not-for-log")), redirect_stderr(out):
            self.assertEqual(diagnostic.main(), 1)
        self.assertNotIn("not-for-log", out.getvalue())
