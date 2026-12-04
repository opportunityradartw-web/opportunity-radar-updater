from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import unittest
from unittest.mock import Mock

from publication_guard import GuardRejected, blob_sha, count_review, publish_guarded
from publish_github_snapshot import DATASETS, TAIPEI


def sample(counts, age=0):
    now = datetime.now(timezone.utc) - timedelta(minutes=age)
    observed = now.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    return json.dumps({"schema": 1, "generatedAt": now.isoformat(),
                       "observations": {k: {"observedAt": observed, "sha256": f"{counts[k]:064x}"} for k in DATASETS},
                       "rows": [{"dataset": k, "title": "synthetic", "agency": "synthetic", "caseId": str(i), "period": "synthetic"}
                                for k in sorted(DATASETS) for i in range(counts[k])]}).encode()


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.counts = {k: 10 for k in DATASETS}
        self.policy = {k: 20 for k in DATASETS}  # synthetic test values, not a production policy
        self.old = sample(self.counts, 2)
        self.candidate = sample(self.counts)
        self.client = Mock()
        self.client.baseline_commit = "c" * 40
        self.client.existing.return_value = (blob_sha(self.old), self.old)
        self.client.put.return_value = "a" * 40
        self.reader, self.sleep = Mock(), Mock()

    def run_guard(self, payload=None, policy=None):
        with redirect_stdout(StringIO()):
            return publish_guarded(self.client, self.candidate if payload is None else payload,
                                   policy=self.policy if policy is None else policy,
                                   reader=self.reader, sleep=self.sleep)

    def test_normal_write(self):
        self.assertEqual(self.run_guard(), "a" * 40)
        self.client.existing.assert_called_once()
        self.client.put.assert_called_once_with(self.candidate, blob_sha(self.old))
        self.assertEqual([call.args[0] for call in self.reader.call_args_list], ["a" * 40, "data"])

    def test_missing_baseline(self):
        self.client.existing.return_value = None
        with self.assertRaisesRegex(GuardRejected, "BASELINE_MISSING"):
            self.run_guard()
        self.client.put.assert_not_called()

    def test_bad_policy_before_read(self):
        for policy in ({}, {**self.policy, "6574": True}, {**self.policy, "6574": 100},
                       {**self.policy, "6574": -1}, {**self.policy, "6574": 0.5}):
            with self.subTest(policy=policy), self.assertRaises(GuardRejected):
                self.run_guard(policy=policy)
        self.client.existing.assert_not_called()
        self.client.put.assert_not_called()

    def test_invalid_candidate_before_read(self):
        with self.assertRaises(ValueError):
            self.run_guard(b"{}")
        self.client.existing.assert_not_called()
        self.client.put.assert_not_called()

    def test_bad_baseline_receipt(self):
        for previous in ([blob_sha(self.old), self.old], ("invalid", self.old)):
            self.client.existing.return_value = previous
            with self.subTest(previous_type=type(previous)), self.assertRaisesRegex(GuardRejected, "BASELINE_RECEIPT_INVALID"):
                self.run_guard()
        self.client.put.assert_not_called()

    def test_blob_mismatch(self):
        self.client.existing.return_value = ("b" * 40, self.old)
        with self.assertRaisesRegex(GuardRejected, "BASELINE_BLOB_MISMATCH"):
            self.run_guard()
        self.client.put.assert_not_called()

    def test_bad_old_schema(self):
        self.client.existing.return_value = (blob_sha(b"{}"), b"{}")
        with self.assertRaises(ValueError):
            self.run_guard()
        self.client.put.assert_not_called()

    def test_source_drop_even_when_total_grows(self):
        candidate = sample({"6574": 7, "7260": 100, "7261": 10})
        review = count_review(candidate, self.old, policy=self.policy)
        self.assertTrue(review["6574"]["review_required"])
        self.assertFalse(review["7260"]["review_required"])
        with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
            self.run_guard(candidate)
        self.client.put.assert_not_called()
        self.reader.assert_not_called()

    def test_boundary_exact_allowed(self):
        candidate = sample({**self.counts, "6574": 8})
        self.assertFalse(count_review(candidate, self.old, policy=self.policy)["6574"]["review_required"])
        self.run_guard(candidate)
        self.client.put.assert_called_once()

    def test_older_candidate(self):
        with self.assertRaisesRegex(ValueError, "stale or out-of-order"):
            self.run_guard(sample(self.counts, 3))
        self.client.put.assert_not_called()

    def test_write_conflict_no_retry(self):
        self.client.put.side_effect = OSError("synthetic conflict")
        with self.assertRaises(OSError):
            self.run_guard()
        self.client.put.assert_called_once()
        self.reader.assert_not_called()

    def test_readback_failure_no_rewrite(self):
        self.reader.side_effect = ValueError("synthetic readback")
        with self.assertRaises(ValueError):
            self.run_guard()
        self.client.put.assert_called_once()


if __name__ == "__main__":
    unittest.main()
