"""Synthetic health signals. No credentials, network, or publication."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review_snapshot_counts as diagnostic
from test_publication_guard import sample


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.counts = {"6574": 10, "7260": 10, "7261": 10}
        self.old = sample(self.counts, 2)
        self.new = sample(self.counts)

    def invoke(self, new, old, strict=True):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, baseline = Path(tmp) / "candidate.json", Path(tmp) / "baseline.json"
            candidate.write_bytes(new)
            baseline.write_bytes(old)
            out, err = StringIO(), StringIO()
            argv = ["review", str(candidate), "--baseline", str(baseline)]
            if strict:
                argv.append("--require-healthy")
            with patch("sys.argv", argv), patch.object(diagnostic, "read_public_baseline") as reader, redirect_stdout(out), redirect_stderr(err):
                code = diagnostic.main()
            reader.assert_not_called()
            return code, json.loads(out.getvalue() or err.getvalue())

    def test_healthy_is_not_authorization(self):
        code, result = self.invoke(self.new, self.old)
        self.assertEqual(code, 0)
        self.assertEqual(result["candidate_readiness"], "CANDIDATE_VALID")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["public_snapshot_stale"])

    def test_count_drop_alert_and_development_mode(self):
        new = sample({"6574": 9, "7260": 11, "7261": 10})
        code, result = self.invoke(new, self.old)
        self.assertEqual(code, 3)
        self.assertEqual(result["reasons"], ["SOURCE_COUNT_DROP"])
        self.assertEqual(result["candidate_readiness"], "REVIEW_REQUIRED")
        self.assertEqual(self.invoke(new, self.old, strict=False)[0], 0)

    def test_stale_public_baseline_alert(self):
        code, result = self.invoke(self.new, sample(self.counts, 48 * 60 + 1))
        self.assertEqual(code, 4)
        self.assertTrue(result["public_snapshot_stale"])
        self.assertEqual(result["candidate_readiness"], "CANDIDATE_VALID")

    def test_changed_projection_same_hash_hard_block(self):
        new = json.loads(self.new)
        new["rows"][0]["title"] = "not-for-log"
        code, result = self.invoke(json.dumps(new).encode(), self.old)
        self.assertEqual(code, 5)
        self.assertEqual(result["candidate_readiness"], "BLOCKED")
        self.assertIn("SAME_HASH_PROJECTION_CHANGED", result["reasons"])
        self.assertNotIn("not-for-log", json.dumps(result))

    def test_time_order_hard_block(self):
        code, result = self.invoke(self.old, self.new)
        self.assertEqual(code, 5)
        self.assertIn("TIME_ORDER_INVALID", result["reasons"])

    def test_unavailable_is_not_zero(self):
        code, result = self.invoke(b"{}", self.old)
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "COUNT_DIAGNOSTIC_UNAVAILABLE")
