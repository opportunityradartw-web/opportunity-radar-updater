"""Synthetic guard acceptance; no credentials, network or real write."""
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import Mock

from publication_guard import GuardRejected, blob_sha, publish_guarded, review_receipt
from test_publication_guard import sample


class ReceiptSafetyTests(unittest.TestCase):
    def setUp(self):
        self.policy = {"6574": 0, "7260": 0, "7261": 0}
        self.old = sample({"6574": 10, "7260": 10, "7261": 10}, 2)
        self.candidate = sample({"6574": 9, "7260": 11, "7261": 10})
        self.client = Mock()
        self.client.baseline_commit = "c" * 40
        self.client.existing.return_value = (blob_sha(self.old), self.old)
        self.client.put.return_value = "a" * 40
        self.reader, self.sleep = Mock(), Mock()
        self.receipt = review_receipt(self.candidate, self.old, self.client.baseline_commit)["count_review_receipt"]

    def guarded(self, approval="", payload=None):
        with redirect_stdout(StringIO()):
            return publish_guarded(self.client, self.candidate if payload is None else payload,
                                   policy=self.policy, reader=self.reader, sleep=self.sleep,
                                   approval=approval)

    def test_exact_review_receipt_permits_single_mock_write(self):
        self.assertEqual(self.guarded(self.receipt), "a" * 40)
        self.client.put.assert_called_once_with(self.candidate, blob_sha(self.old))
        self.assertEqual([call.args[0] for call in self.reader.call_args_list], ["a" * 40, "data"])

    def test_rollback_to_same_bytes_new_commit_rejects_old_approval(self):
        self.client.baseline_commit = "d" * 40
        with self.assertRaisesRegex(GuardRejected, "COUNT_REVIEW_RECEIPT_MISMATCH"):
            self.guarded(self.receipt)
        self.client.put.assert_not_called()
        self.reader.assert_not_called()

    def test_missing_baseline_commit_fails_closed(self):
        self.client.baseline_commit = None
        with self.assertRaisesRegex(GuardRejected, "BASELINE_COMMIT_INVALID"):
            self.guarded(self.receipt)
        self.client.put.assert_not_called()

    def test_modified_projection_invalidates_receipt(self):
        changed = json.loads(self.candidate)
        changed["rows"][0]["title"] = "different synthetic"
        with self.assertRaisesRegex(GuardRejected, "COUNT_REVIEW_RECEIPT_MISMATCH"):
            self.guarded(self.receipt, json.dumps(changed).encode())
        self.client.put.assert_not_called()

    def test_same_source_hash_projection_change_cannot_be_approved(self):
        changed = json.loads(self.candidate)
        changed["observations"]["6574"]["sha256"] = json.loads(self.old)["observations"]["6574"]["sha256"]
        payload = json.dumps(changed).encode()
        receipt = review_receipt(payload, self.old, self.client.baseline_commit)["count_review_receipt"]
        with self.assertRaisesRegex(GuardRejected, "SAME_HASH_PROJECTION_CHANGED"):
            self.guarded(receipt, payload)
        self.client.put.assert_not_called()

    def test_receipt_not_needed_cannot_bypass_normal_policy(self):
        normal = sample({"6574": 10, "7260": 10, "7261": 10})
        receipt = review_receipt(normal, self.old, self.client.baseline_commit)["count_review_receipt"]
        with self.assertRaisesRegex(GuardRejected, "COUNT_REVIEW_RECEIPT_MISMATCH"):
            self.guarded(receipt, normal)
        self.client.put.assert_not_called()
